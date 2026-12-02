# SPDX-License-Identifier: Apache-2.0
"""Run on the host against a fresh named machine. Leave a PNG and event receipt."""
import argparse
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image

from agent.probe_client import Action, InputKind, ProbeClient


def run(name, out):
    port = int(subprocess.check_output(["scripts/target-up.sh", name], text=True).strip())
    try:
        def guest(command):
            return subprocess.check_output(["qvm", "ssh", name, command], text=True)

        guest("/tmp/tapwin >/tmp/tapwin.events 2>&1 </dev/null &")
        def wait_for(marker):
            for _ in range(100):
                lines = guest("cat /tmp/tapwin.events").splitlines()
                if marker in lines or any(line.startswith(marker + " ") for line in lines):
                    return lines
                time.sleep(0.05)
            raise AssertionError(f"Missing {marker}: {lines}")

        ready = next(line for line in wait_for("READY") if line.startswith("READY "))
        width, height = map(int, ready.split()[1:])
        with tempfile.TemporaryDirectory() as directory:
            reference = Path(directory) / "display.png"
            subprocess.run(["qvm", "shot", name, str(reference)], check=True)
            with Image.open(reference) as display:
                assert display.size == (width, height)
                expected = display.convert("RGB").getpixel((31, 47))
                assert expected == (32, 96, 160), ("test window color", expected)
        with ProbeClient("127.0.0.1", port) as client:
            client.hello()
            frame = client.get_frame()
            assert (frame.width, frame.height) == (width, height)
            tile, = frame.tiles
            assert (tile.x, tile.y, tile.width, tile.height) == (0, 0, width, height)
            image = Image.frombytes("RGBA", (width, height), tile.pixels)
            actual = image.getpixel((31, 47))[:3]
            assert actual == expected, ("probe pixel", actual, "display pixel", expected)
            out.mkdir(parents=True, exist_ok=True)
            image.save(out / "frame.png")
            for kind in (InputKind.DOWN, InputKind.UP):
                client.inject(Action(kind, 31, 47))
            events = wait_for("UP")
            observed = [line for line in events if line.startswith(("DOWN ", "UP "))]
            assert observed == ["DOWN 31 47", "UP 31 47"], events
            print(f"PASS frame {width} x {height}, {', '.join(observed)}")
    finally:
        subprocess.run(["qvm", "down", name], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--out", type=Path, default=Path("build/skeleton"))
    args = parser.parse_args()
    run(args.name, args.out)
