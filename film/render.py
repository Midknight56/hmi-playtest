#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Cut the recorded sources into one silent film."""
import argparse
import base64
import codecs
import importlib
import json
import os
import select
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps


SIZE = (1280, 720)
FPS = 10
# Frame colours come from the cockpit palette. The QNX terminal itself stays black with light text.
BG = "#232019"
INK = "#f5efe6"
ACCENT = "#ff7a1a"
TRACE = "#ffb27a"
TERMINAL = "#000000"
FONTS = Path("/usr/share/fonts/truetype/dejavu")


def film_trace(directory):
    """Save the exact screen frames and action coordinates used by exploration."""
    from agent.probe_client import InputKind

    run = importlib.import_module("agent.run")
    candidates = run._candidates

    def capture(screens, pid):
        bugs = candidates(screens, pid)
        directory.mkdir(parents=True, exist_ok=True)
        seen = {}
        taps = []
        freeze = None
        trigger = next((len(bug.actions) for bug in bugs if bug.kind == "freeze"), None)

        def save(view):
            frame = view.frame
            if frame.frame_id not in seen:
                name = f"view-{len(seen):03d}.png"
                Image.frombytes("RGBA", (frame.width, frame.height),
                                frame.tiles[0].pixels).convert("RGB").save(directory / name)
                seen[frame.frame_id] = name
            return seen[frame.frame_id]

        for index, step in enumerate(screens.steps):
            if step.action.kind != InputKind.DOWN:
                continue
            release = index + 1
            if release >= len(screens.steps):
                continue
            end = screens.steps[release]
            point = (step.action.x, step.action.y)
            if end.action.kind != InputKind.UP or (end.action.x, end.action.y) != point:
                continue
            taps.append({"before": save(step.before), "pressed": save(step.after),
                         "after": save(end.after), "point": point})
            if trigger in (index + 1, release + 1):
                freeze = len(taps) - 1
        (directory / "taps.json").write_text(
            json.dumps({"taps": taps, "freeze": freeze}, indent=2) + "\n", encoding="utf-8"
        )
        return bugs

    run._candidates = capture


def font(family, pixels):
    return ImageFont.truetype(str(FONTS / f"DejaVuSans{family}.ttf"), pixels)


def fitted(image, point=None):
    width, height = image.size
    image = ImageOps.contain(image.convert("RGB"), SIZE, Image.Resampling.LANCZOS)
    left, top = ((canvas - content) // 2 for canvas, content in zip(SIZE, image.size))
    page = Image.new("RGB", SIZE, BG)
    page.paste(image, (left, top))
    if point is not None:
        x, y = point
        x = left + x * image.width / width
        y = top + y * image.height / height
        draw = ImageDraw.Draw(page)
        draw.ellipse((x - 20, y - 20, x + 20, y + 20), outline="#1a1209", width=8)
        draw.ellipse((x - 18, y - 18, x + 18, y + 18), outline=ACCENT, width=4)
        draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill=ACCENT)
    return page


def picture(path, point=None):
    with Image.open(path) as source:
        return fitted(source, point)


def terminal_page(lines):
    page = Image.new("RGB", SIZE, BG)
    draw = ImageDraw.Draw(page)
    draw.rectangle((24, 24, 1255, 695), fill=TERMINAL, outline="#5c4f3d", width=2)
    face = font("Mono", 20)
    for row, line in enumerate(lines):
        color = TRACE if line.lstrip().startswith("+ ") else INK
        draw.text((56, 51 + row * 22), line, font=face, fill=color)
    return page


def terminal(recording, length):
    """Replay the captured terminal control codes at their recorded times."""
    import pyte

    screen = pyte.Screen(96, 28)
    stream = pyte.Stream(screen)
    events = []
    elapsed = 0.0
    decoder = codecs.getincrementaldecoder("utf-8")()
    with recording.with_suffix(".out").open("rb") as log:
        log.readline()  # Recorder header, outside the timed session.
        for line in recording.with_suffix(".time").read_text().splitlines():
            delay, count = line.split()
            elapsed += min(float(delay), 1.5)
            events.append((elapsed, decoder.decode(log.read(int(count)))))
    if not events:
        raise ValueError(f"no terminal output in {recording.name}")
    # Hold the final result. Shorten idle gaps and squeeze long runs into the shot.
    scale = min(1.0, (length / FPS - 1.8) / max(elapsed, 0.001))
    frame = None
    event = 0
    for index in range(length):
        updated = False
        while event < len(events) and events[event][0] * scale <= index / FPS:
            stream.feed(events[event][1])
            event += 1
            updated = True
        if updated or frame is None:
            frame = terminal_page(screen.display)
        yield frame


def card(title, rows=()):
    page = Image.new("RGB", SIZE, BG)
    draw = ImageDraw.Draw(page)
    rule_y = 102 if rows else 166
    draw.rectangle((94, rule_y, 164, rule_y + 6), fill=ACCENT)
    draw.text((92, 207 if not rows else 139), title, font=font("-Bold", 62), fill=INK)
    for index, (number, label) in enumerate(rows):
        y = 257 + index * 83
        draw.text((94, y), number, font=font("-Bold", 43), fill=ACCENT)
        draw.text((318, y + 8), label, font=font("", 30), fill=INK)
    return page


def gate_rows(gate):
    rows = {}
    for line in gate.read_text(encoding="utf-8").splitlines():
        fields = line.split("|")
        if len(fields) == 6 and fields[3].strip() == "GREEN":
            rows[fields[1].strip()] = fields[4]
    specs = (
        ("T5", r"(\d+) screens", "Cockpit screens"),
        ("T7", r"(\d+/\d+) planted candidates", "Planted bugs found"),
        ("T7", r"(\d+) false alarms", "False alarms"),
        ("T8", r"(\d+/\d+) generated tests checked", "Generated tests checked"),
    )
    return [(match(rows[test], pattern), label) for test, pattern, label in specs]


def match(text, pattern):
    import re

    found = re.search(pattern, text)
    if found is None:
        raise ValueError(f"the committed gate row is missing {pattern}")
    return found[1]


def repeated(image, frames):
    for _ in range(frames):
        yield image


def trace(directory):
    return json.loads((directory / "taps.json").read_text(encoding="utf-8"))


def tour(directory, length):
    taps = trace(directory)["taps"]
    if not taps or len(taps) * 2 > length:
        raise ValueError("the cockpit shot needs room to show each recorded tap")
    for index, tap in enumerate(taps):
        span = (index + 1) * length // len(taps) - index * length // len(taps)
        yield from repeated(picture(directory / tap["before"], tap["point"]), span - 1)
        yield picture(directory / tap["after"])


def live_frames(run, gate):
    yield from repeated(card("HMI Playtest Agent"), 8)
    yield from tour(run / "clean-taps", 142)
    yield from terminal(run / "clean", 70)

    directory = run / "freeze-taps"
    history = trace(directory)
    if history["freeze"] is None:
        raise ValueError("no freeze tap was captured")
    tap = history["taps"][history["freeze"]]
    yield from repeated(picture(directory / tap["before"], tap["point"]), 10)
    yield from repeated(picture(directory / tap["pressed"], tap["point"]), 21)
    yield from repeated(picture(directory / tap["after"]), 9)
    for name, duration in (("finding", 40), ("pictures", 40), ("steps", 35), ("details", 45)):
        yield from repeated(picture(run / f"{name}.png"), duration)
    yield from terminal(run / "test-on", 65)
    yield from terminal(run / "test-off", 65)
    # End on the product, not a card: the cockpit as the clean run left it.
    clean = trace(run / "clean-taps")["taps"]
    yield from repeated(picture(run / "clean-taps" / clean[-1]["after"]), 50)


def dry_frames(run, repo):
    yield from repeated(picture(repo / "evidence/foundation/frame.png"), 20)
    yield from terminal(run / "host", 40)
    yield from repeated(picture(repo / "evidence/packages/8-L/T10-freeze.png"), 20)


def encode(images, target):
    # Lossless encoding keeps repeated frames identical for the word check.
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo",
               "-pixel_format", "rgb24", "-video_size", f"{SIZE[0]}x{SIZE[1]}",
               "-framerate", str(FPS), "-i", "-", "-an", "-c:v", "libx264",
               "-threads", "2", "-preset", "fast", "-qp", "0", "-pix_fmt", "yuv420p",
               "-movflags", "+faststart", str(target)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        try:
            for image in images:
                encoder.stdin.write(image.tobytes())
            encoder.stdin.close()
            if encoder.wait():
                raise ValueError("video encoding failed")
        finally:
            if encoder.poll() is None:
                encoder.kill()


class BrowserPipe:
    """Send browser commands through private pipes, with no network port."""

    def __init__(self, process):
        self.process = process
        self.buffer = b""
        self.number = 0

    def call(self, method, params=None, session=None):
        self.number += 1
        request = {"id": self.number, "method": method, "params": params or {}}
        if session:
            request["sessionId"] = session
        self.process.stdin.write(json.dumps(request).encode() + b"\0")
        self.process.stdin.flush()
        while True:
            while b"\0" not in self.buffer:
                ready, _, _ = select.select([self.process.stdout], [], [], 15)
                if not ready:
                    raise TimeoutError(f"browser did not answer {method}")
                chunk = os.read(self.process.stdout.fileno(), 65536)
                if not chunk:
                    raise ValueError(f"browser exited during {method}")
                self.buffer += chunk
            line, self.buffer = self.buffer.split(b"\0", 1)
            reply = json.loads(line)
            if reply.get("id") != self.number:
                continue
            if "error" in reply:
                raise ValueError(f"{method}: {reply['error']}")
            return reply["result"]


def browser_path():
    configured = os.environ.get("FILM_BROWSER")
    if configured:
        return configured
    for name in ("google-chrome", "chromium", "chromium-browser"):
        binary = shutil.which(name)
        if binary:
            return binary
    cache = Path.home() / ".cache/ms-playwright"
    shells = list(cache.glob("chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell"))
    if shells:
        return max(shells, key=lambda path: int(path.parents[1].name.rsplit("-", 1)[1]))
    raise ValueError("no headless browser found; set FILM_BROWSER to its executable")


def report_shots(run, profile):
    report = (run / "freeze/index.html").resolve()
    if not report.is_file():
        raise ValueError("the freeze report is missing")
    command = ["bash", "-c", 'exec 3<&0 4>&1; exec "$@"', "browser",
               str(browser_path()), "--headless", "--mute-audio", "--disable-gpu",
               "--no-first-run", "--no-default-browser-check", "--force-device-scale-factor=1",
               "--hide-scrollbars",
               "--remote-debugging-pipe", f"--user-data-dir={profile}", "about:blank"]
    with (run / "browser.log").open("wb") as log, subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
    ) as browser:
        pipe = BrowserPipe(browser)
        try:
            target = pipe.call("Target.createTarget", {"url": "about:blank"})["targetId"]
            session = pipe.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
            pipe.call("Emulation.setDeviceMetricsOverride",
                      {"width": SIZE[0], "height": SIZE[1], "deviceScaleFactor": 1, "mobile": False},
                      session)
            pipe.call("Page.navigate", {"url": report.as_uri()}, session)

            def evaluate(expression):
                value = pipe.call("Runtime.evaluate", {"expression": expression, "awaitPromise": True,
                                                        "returnByValue": True}, session)
                if "exceptionDetails" in value:
                    raise ValueError(f"the real report could not be framed: {expression}")
                return value["result"].get("value")

            ready = """new Promise((resolve, reject) => {
                const deadline = Date.now() + 10000;
                function wait() {
                    const f = document.querySelector('article[data-kind="freeze"]');
                    if (f && document.readyState === 'complete') resolve(f.querySelector('h3').innerText);
                    else if (Date.now() > deadline) reject(new Error('freeze report did not load'));
                    else setTimeout(wait, 40);
                }
                wait();
            })"""
            summary = evaluate(ready)
            if "Defrost froze the screen" not in summary or "blocked on mediasvc" not in summary:
                raise ValueError("report does not show the expected Defrost finding")
            if evaluate("""(() => {
                const f = document.querySelector('article[data-kind="freeze"]');
                const steps = [...f.querySelectorAll('.replay li')].map(li => li.innerText);
                const shots = [...f.querySelectorAll('.snapshots img')];
                return steps.length === 2 && steps[0].includes('Tap Climate') &&
                    steps[1].includes('Tap Defrost') && shots.length === 2 &&
                    shots.every(img => img.complete && img.naturalWidth > 0);
            })()""") is not True:
                raise ValueError("report does not show both pictures and the two expected replay steps")
            shots = {
                "finding": "window.scrollTo(0, 0)",
                "pictures": "document.querySelector('.finding-head').scrollIntoView()",
                "steps": "document.querySelector('.replay').scrollIntoView()",
                "details": "document.querySelector('details summary').click(); "
                           "document.querySelector('details').scrollIntoView()",
            }
            for name, scroll in shots.items():
                evaluate(scroll)
                evaluate("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                result = pipe.call("Page.captureScreenshot", {"format": "png"}, session)
                (run / f"{name}.png").write_bytes(base64.b64decode(result["data"]))
            # One full size picture of the report for a look review (1920 by 1080).
            pipe.call("Emulation.setDeviceMetricsOverride",
                      {"width": 1920, "height": 1080, "deviceScaleFactor": 1, "mobile": False}, session)
            evaluate("document.querySelector('details').open = false; window.scrollTo(0, 0)")
            evaluate("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
            result = pipe.call("Page.captureScreenshot", {"format": "png"}, session)
            (run / "look.png").write_bytes(base64.b64decode(result["data"]))
        finally:
            browser.stdin.close()
            try:
                browser.wait(timeout=5)
            except subprocess.TimeoutExpired:
                browser.terminate()
                try:
                    browser.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    browser.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("live", "dry", "report", "browser"))
    parser.add_argument("run", type=Path, nargs="?")
    parser.add_argument("target", type=Path, nargs="?")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parent.parent
    if args.mode == "browser":
        print(browser_path())
    elif args.mode == "report":
        report_shots(args.run, args.target)
    else:
        if args.mode == "dry":
            frames = dry_frames(args.run, repo)
        else:
            frames = live_frames(args.run, repo / "evidence/gate/gate-2026-12-02.md")
        encode(frames, args.target)
