# SPDX-License-Identifier: Apache-2.0
import subprocess
import sys
import time

from agent.probe_client import ProbeClient, ProbeError
from pathlib import Path as _Path
QVM = str(_Path(__file__).resolve().parents[3] / "tools" / "qvm")


PEER_LINE = 'T4 peer "ready" \\ café'
CRASH_LINE = "T4 application crash marker"


def wait_for(description, read, matches):
    for _ in range(80):
        value = read()
        if matches(value):
            return value
        time.sleep(0.1)
    raise AssertionError(f"{description} did not appear")


def run(name, port):
    def guest(command):
        # The fixtures run as the ordinary guest user, like a real app; the probe reads them as user 89.
        return subprocess.check_output(
            [QVM, "ssh", name, command], text=True, timeout=15,
        )

    def ready(path):
        output = guest(f"cat {path} 2>/dev/null || true")
        return next((line for line in output.splitlines() if line.startswith("READY ")), "")

    with ProbeClient("127.0.0.1", port) as client:
        client.hello()
        baseline = client.facts()
        assert any(row["pid"] > 0 for row in baseline["processes"]), "Missing processes"
        print("PASS process list")
        cursor = baseline["cursor"]
        absent = client.facts(0xffffffff, cursor)
        assert absent == {
            "cursor": cursor, "processes": [], "threads": [], "crashes": [], "logs": [],
        }, "Unexpected facts for an absent process"
        print("PASS clean query")

        guest("/tmp/facts_peer </dev/null >/tmp/facts.peer.log 2>&1 &")
        peer = wait_for("peer readiness", lambda: ready("/tmp/facts.peer.log"), bool)
        peer_pid, channel = map(int, peer.split()[1:])
        guest(
            "ulimit -c unlimited; "
            f"/tmp/facts_app {peer_pid} {channel} </dev/null >/tmp/facts.app.log 2>&1 &"
        )
        app = wait_for("app readiness", lambda: ready("/tmp/facts.app.log"), bool)
        app_pid = int(app.split()[1])

        def blocked(state):
            return wait_for(
                state, lambda: client.facts(app_pid, cursor),
                lambda facts: any(
                    row == {"pid": app_pid, "tid": 1, "state": state,
                            "blocked_on_pid": peer_pid}
                    for row in facts["threads"]
                ),
            )

        sending = blocked("STATE_SEND")
        process, = sending["processes"]
        assert process["pid"] == app_pid and process["name"].endswith("facts_app"), process
        assert process["memory_bytes"] >= 8 * 1024 * 1024, process
        assert any(row["state"] == "STATE_SIGWAITINFO" and row["blocked_on_pid"] is None
                   for row in sending["threads"]), sending["threads"]
        assert not sending["crashes"] and not sending["logs"], sending
        print("PASS send, peer process ID, memory and null peer")

        guest(f"kill -USR1 {peer_pid}")
        blocked("STATE_REPLY")
        print("PASS reply and peer process ID")

        def peer_lines(facts):
            return [row for row in facts["logs"] if row["line"] == PEER_LINE]

        peer_facts = wait_for(
            "both peer log lines", lambda: client.facts(peer_pid, cursor),
            lambda facts: len(peer_lines(facts)) >= 2,
        )
        assert peer_lines(peer_facts) == [{"pid": peer_pid, "line": PEER_LINE}] * 2
        assert not peer_facts["crashes"]
        peer_cursor = peer_facts["cursor"]
        assert peer_cursor > cursor, "Log did not move the cursor"
        repeated = client.facts(peer_pid, peer_cursor)
        assert not repeated["logs"] and repeated["cursor"] == peer_cursor, repeated
        assert peer_lines(client.facts(peer_pid, cursor)) == peer_lines(peer_facts)
        print("PASS log text, repeated lines and cursor replay")

        guest(f"kill -USR2 {app_pid}")
        wait_for("app exit", lambda: guest(f"test -e /proc/{app_pid}/ctl || echo gone"),
                 lambda output: output.strip() == "gone")
        after_crash = wait_for(
            "crash notice and app log", lambda: client.facts(app_pid, peer_cursor),
            lambda facts: any(row["pid"] == app_pid for row in facts["crashes"])
            and {"pid": app_pid, "line": CRASH_LINE} in facts["logs"],
        )
        crash, = after_crash["crashes"]
        assert crash["pid"] == app_pid and crash["notice"].strip(), crash
        assert after_crash["cursor"] >= peer_cursor + 2, "Crash and log must share the cursor"
        assert peer_lines(after_crash) == [], after_crash
        repeated = client.facts(app_pid, after_crash["cursor"])
        assert not repeated["logs"] and not repeated["crashes"], repeated

        all_after = client.facts(0, peer_cursor)
        assert crash in all_after["crashes"] and {"pid": app_pid, "line": CRASH_LINE} in all_after["logs"]
        assert peer_lines(all_after) == [], all_after
        print("PASS crash process ID, app log after crash and shared cursor")


if __name__ == "__main__":
    try:
        run(sys.argv[1], int(sys.argv[2]))
    except (AssertionError, OSError, ProbeError, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL T4: {error}")
