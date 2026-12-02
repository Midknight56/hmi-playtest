# SPDX-License-Identifier: Apache-2.0
"""Check the eight planted effects on a fresh guest with the public probe."""
import argparse
import subprocess
import time

from agent.probe_client import ProbeClient
from tour import CLIMATE_READY, STREETS, TRACKS, TRUTH_PATH, TYRE_ALERT, crop, frame_image
from tour import reset, tap, truth, visible_ink


def wait_for(check, message):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(0.05)
    raise AssertionError(message)


def state(name, screen, status):
    def matches():
        seen = truth(name)
        if (seen.get("screen"), seen.get("status")) == (screen, status):
            return {control["text"]: control for control in seen["controls"]}

    return wait_for(matches, f"Expected {screen} with {status}")


def open_page(name, probe, tab, status, bug=None):
    options = ("--bugs", bug) if bug else ()
    pid = reset(name, "--truth", *options)
    home = state(name, "home", "Ready to drive")
    assert truth(name)["bugs"] == ([bug] if bug else [])
    tap(probe, home[tab])
    return pid, state(name, tab.lower(), status)


def absent(name, path):
    result = subprocess.run(["qvm", "ssh", name, f"test ! -e {path}"], check=False)
    assert result.returncode == 0, path


def stopped(probe, pid):
    wait_for(lambda: not probe.facts(pid)["processes"], f"Cockpit process {pid} still exists")


def check_crash(name, probe):
    pid, climate = open_page(name, probe, "Climate", CLIMATE_READY, "crash")
    tap(probe, climate["Fan"])
    stopped(probe, pid)
    print("PASS crash stops the cockpit when tapped on Fan")


def check_freeze(name, probe):
    pid, climate = open_page(name, probe, "Climate", CLIMATE_READY, "freeze")
    peer = int(subprocess.check_output(
        ["qvm", "ssh", name, "cat /tmp/cockpit/peer.pid"], text=True
    ))
    assert peer != pid and probe.facts(peer)["processes"][0]["name"] == "mediasvc"
    tap(probe, climate["Defrost"])
    wait_for(lambda: any(thread["tid"] == 1 and thread["state"] == "STATE_REPLY"
                         and thread["blocked_on_pid"] == peer
                         for thread in probe.facts(pid)["threads"]),
             "Defrost did not block the interface on mediasvc")
    before = frame_image(probe).tobytes()
    tap(probe, climate["Home"])
    time.sleep(0.4)
    assert frame_image(probe).tobytes() == before
    assert truth(name)["screen"] == "climate"
    reset(name)
    stopped(probe, pid)
    stopped(probe, peer)
    absent(name, TRUTH_PATH)
    print("PASS freeze blocks the interface on mediasvc and reset clears both processes")


def check_dead_button(name, probe):
    _, climate = open_page(name, probe, "Climate", CLIMATE_READY, "dead_button")
    before = frame_image(probe).tobytes()
    tap(probe, climate["Temp +"])
    time.sleep(0.4)
    assert frame_image(probe).tobytes() == before
    assert truth(name)["status"] == CLIMATE_READY
    tap(probe, climate["Temp -"])
    state(name, "climate", "21 C | Auto")
    print("PASS dead button leaves Temp + unchanged while Temp minus still responds")


def check_cut_text(name, probe):
    _, navigation = open_page(name, probe, "Navigation", STREETS[0])
    x, y, width, height = navigation[STREETS[0]]["box"]
    _, clipped = open_page(name, probe, "Navigation", STREETS[0], "cut_text")
    cut_width = clipped[STREETS[0]]["box"][2]
    assert cut_width < width
    clean_tail = (x + cut_width, y, x + width, y + height)
    clipped_frame = frame_image(probe)
    assert visible_ink(crop(clipped_frame, clipped[STREETS[0]]))
    assert not visible_ink(clipped_frame.crop(clean_tail))
    _, navigation = open_page(name, probe, "Navigation", STREETS[0])
    assert visible_ink(frame_image(probe).crop(clean_tail))
    print("PASS cut text hides the end of Greenwood Boulevard")


def check_alerts(name, probe):
    _, alerts = open_page(name, probe, "Alerts", TYRE_ALERT)
    assert visible_ink(crop(frame_image(probe), alerts[TYRE_ALERT]))
    _, overlapping = open_page(name, probe, "Alerts", TYRE_ALERT, "overlap")
    left, _, width, _ = overlapping["Acknowledge"]["box"]
    restore = overlapping["Restore alerts"]
    right = restore["box"][0]
    assert left + width // 2 < right < left + width
    covered_edge = {**restore, "box": [right + 4, restore["box"][1], 12, restore["box"][3]]}
    tap(probe, overlapping["Acknowledge"])
    state(name, "alerts", "Alerts cleared")
    tap(probe, covered_edge)
    state(name, "alerts", TYRE_ALERT)
    print("PASS overlap sends a tap at the covered edge of Acknowledge to Restore alerts")

    _, muted = open_page(name, probe, "Alerts", TYRE_ALERT, "low_contrast")
    region = crop(frame_image(probe), muted[TYRE_ALERT])
    assert not visible_ink(region)
    assert len(set(region.getdata())) > 1
    print("PASS low contrast dims the visible tyre pressure status")


def check_slow_response(name, probe):
    first, second, _ = (f"{track} | Paused" for track in TRACKS)
    _, media = open_page(name, probe, "Media", first, "slow_response")
    tap(probe, media["Next track"])
    time.sleep(0.7)
    assert truth(name)["status"] == first
    state(name, "media", second)
    print("PASS slow response delays the Next track update")


def check_memory_growth(name, probe):
    initial_status = f"{TRACKS[0]} | Paused"
    pid, media = open_page(name, probe, "Media", initial_status, "memory_growth")

    def mapped_bytes():
        return probe.facts(pid)["processes"][0]["memory_bytes"]

    previous = mapped_bytes()
    for count in range(1, 11):
        tap(probe, media["Load cover art"])
        state(name, "media", f"{initial_status} | Cover loaded {count}")
        current = mapped_bytes()
        if count <= 8:
            assert current - previous >= 8 * 1024 * 1024, (count, previous, current)
        else:
            assert abs(current - previous) < 8 * 1024 * 1024, (count, previous, current)
        previous = current
    print("PASS memory growth retains 8 MiB on each of the first eight cover loads")


def run(name, port):
    reset(name)
    absent(name, TRUTH_PATH)
    print("PASS default launch omits scoring data")
    with ProbeClient("127.0.0.1", port) as probe:
        probe.hello()
        check_crash(name, probe)
        check_freeze(name, probe)
        check_dead_button(name, probe)
        check_cut_text(name, probe)
        check_alerts(name, probe)
        check_slow_response(name, probe)
        check_memory_growth(name, probe)
    reset(name)
    absent(name, TRUTH_PATH)
    reset(name, "--truth")
    assert truth(name)["bugs"] == []
    print("PASS clean reset clears planted switches and scoring data by default")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("port", type=int)
    args = parser.parse_args()
    run(args.name, args.port)
