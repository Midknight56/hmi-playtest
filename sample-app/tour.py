# SPDX-License-Identifier: Apache-2.0
"""Score the clean cockpit tour and verify a fresh replay on the same guest."""
import argparse
import json
import subprocess
import time
from pathlib import Path

from PIL import Image

from agent.probe_client import Action, InputKind, ProbeClient
from pathlib import Path as _Path
QVM = str(_Path(__file__).resolve().parents[1] / "tools" / "qvm")


APP = Path(__file__).resolve().parent
TRUTH_PATH = "/tmp/cockpit/truth.json"
HOME = ("home", "Drive", "Ready to drive")
CLIMATE = ("climate", "Climate")
NAVIGATION = ("navigation", "Navigation")
MEDIA = ("media", "Media")
ALERTS = ("alerts", "Alerts")
CLIMATE_READY = "22 C | Auto"
STREETS = ("Greenwood Boulevard", "Cedar Avenue", "Harbor Street")
TRACKS = ("Daybreak", "City Lights", "Night Drive")
TYRE_ALERT = "Low tyre pressure"
TAB_LABELS = ("Home", "Climate", "Navigation", "Media", "Alerts")
STEPS = (
    ("Climate", *CLIMATE, CLIMATE_READY),
    ("Defrost", *CLIMATE, "22 C | Defrost"),
    ("Temp +", *CLIMATE, "23 C | Defrost"),
    ("Temp -", *CLIMATE, "22 C | Defrost"),
    ("Fan", *CLIMATE, "22 C | Fan"),
    ("Navigation", *NAVIGATION, STREETS[0]),
    ("Next turn", *NAVIGATION, STREETS[1]),
    ("Next turn", *NAVIGATION, STREETS[2]),
    ("Next turn", *NAVIGATION, STREETS[0]),
    ("Clear route", *NAVIGATION, "Route cleared"),
    ("Next turn", *NAVIGATION, STREETS[0]),
    ("Media", *MEDIA, f"{TRACKS[0]} | Paused"),
    ("Play or pause", *MEDIA, f"{TRACKS[0]} | Playing"),
    ("Next track", *MEDIA, f"{TRACKS[1]} | Playing"),
    ("Load cover art", *MEDIA, f"{TRACKS[1]} | Playing | Cover loaded 1"),
    ("Play or pause", *MEDIA, f"{TRACKS[1]} | Paused | Cover loaded 1"),
    ("Alerts", *ALERTS, TYRE_ALERT),
    ("Acknowledge", *ALERTS, "Alerts cleared"),
    ("Restore alerts", *ALERTS, TYRE_ALERT),
    ("Home", *HOME),
    ("Climate", *CLIMATE, "22 C | Fan"),
)


def reset(name, *options):
    return int(subprocess.check_output(
        ["bash", str(APP / "reset.sh"), name, *options], text=True
    ).strip())


def truth(name):
    result = subprocess.run(
        [QVM, "ssh", name, f"cat {TRUTH_PATH}"],
        capture_output=True, text=True, check=False,
    )
    return json.loads(result.stdout) if result.returncode == 0 else {}


def frame_image(probe):
    frame = probe.get_frame()
    image = Image.new("RGBA", (frame.width, frame.height))
    for tile in frame.tiles:
        pixels = Image.frombytes("RGBA", (tile.width, tile.height), tile.pixels)
        image.paste(pixels, (tile.x, tile.y))
    return image.convert("RGB")


def crop(image, control):
    x, y, w, h = control["box"]
    assert 0 <= x < x + w <= image.width and 0 <= y < y + h <= image.height, control
    # Discard the border, whose bright pixels do not show that the label painted.
    return image.crop((x + 5, y + 5, x + w - 5, y + h - 5))


def visible_ink(region):
    return sum(min(pixel) >= 182 for pixel in region.getdata()) >= 18


def visible_state(name, probe, expected, prior=None):
    screen, title, status = expected
    seen = {}
    reason = "app state absent"
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        seen = truth(name)
        if seen.get("screen") == screen and seen.get("status") == status:
            assert seen["bugs"] == [], seen["bugs"]
            labels = {item["role"]: item for item in seen["controls"] if item["role"] != "button"}
            controls = {item["text"]: item for item in seen["controls"] if item["role"] == "button"}
            assert labels["heading"]["text"] == title, labels
            assert labels["status"]["text"] == status, labels
            image = frame_image(probe)
            tabs = seen["controls"][:len(TAB_LABELS)]
            assert tuple(tab["text"] for tab in tabs) == TAB_LABELS, tabs
            for tab in tabs:
                assert tab["role"] == "button" and visible_ink(crop(image, tab)), tab
                assert tab["box"][3] >= 88, tab
            for control in controls.values():
                assert control["box"][3] >= 88, control
            title_pixels = crop(image, labels["heading"])
            status_pixels = crop(image, labels["status"])
            reason = "missing bright label pixels"
            if visible_ink(title_pixels) and visible_ink(status_pixels):
                if prior is None or (title_pixels.tobytes(), status_pixels.tobytes()) != prior:
                    return controls, image, (title_pixels.tobytes(), status_pixels.tobytes())
                reason = "heading and status pixels did not change"
        time.sleep(0.05)
    raise AssertionError(f"Expected {expected}, got {seen}. {reason}")


def tap(probe, control):
    assert control["role"] == "button", control
    x, y, w, h = control["box"]
    for kind in (InputKind.DOWN, InputKind.UP):
        probe.inject(Action(kind, x + w // 2, y + h // 2))


def run(name, port, frame_dir=None):
    captured = {"home"}
    if frame_dir:
        frame_dir.mkdir(parents=True, exist_ok=True)
    first_pid = reset(name, "--truth")
    with ProbeClient("127.0.0.1", port) as probe:
        probe.hello()
        controls, image, prior = visible_state(name, probe, HOME)
        first_frame = image.tobytes()
        if frame_dir:
            image.save(frame_dir / "home.png")
        assert controls["Climate"]["box"][1] > 200, "Home needs a Climate action below the tabs"
        print("PASS home | Ready to drive")
        for action, screen, title, status in STEPS:
            button = controls[action]
            assert visible_ink(crop(image, button)), button
            tap(probe, button)
            controls, image, prior = visible_state(name, probe, (screen, title, status), prior)
            if frame_dir and screen not in captured:
                image.save(frame_dir / f"{screen}.png")
                captured.add(screen)
            print(f"PASS {action} | {screen} | {status}")

    second_pid = reset(name, "--truth")
    assert second_pid != first_pid, "Reset reused the same process"
    stopped = subprocess.run([QVM, "ssh", name, f"kill -0 {first_pid} 2>/dev/null"],
                             capture_output=True, check=False)
    assert stopped.returncode == 1, f"Reset left process {first_pid} running"
    with ProbeClient("127.0.0.1", port) as probe:
        controls, _, _ = visible_state(name, probe, HOME)
        # Wait for the full start view to settle and match the first launch.
        for _ in range(20):
            image = frame_image(probe)
            if image.tobytes() == first_frame:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("Reset changed the start frame")
        tap(probe, controls["Climate"])
        visible_state(name, probe, (*CLIMATE, CLIMATE_READY))
    print(f"PASS T5: 5 screens, {len(STEPS)} tour taps, 1 fresh replay tap, all switches off")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("port", type=int)
    parser.add_argument("--frames", type=Path)
    args = parser.parse_args()
    run(args.name, args.port, args.frames)
