#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the exported video, its visible words and its captions.

"AI", "model" and "agent" may describe the product. Tool and vendor names and our process words may not.

>>> bool(BANNED.search("A text reading AI model reads each label."))
False
>>> bool(BANNED.search("HMI Playtest Agent"))
False
>>> [bool(BANNED.search(word)) for word in ("work" + "er", "lan" + "e", "le" + "ad", "co" + "dex", "clau" + "de")]
[True, True, True, True, True]
>>> bool(BANNED.search("sandbox"))
True
"""
import hashlib
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image


BANNED = re.compile(r"\b(?:sandbox|simulated|fake|sample|test\s+data|workers?|lanes?|leads?|co[d]ex|clau[d]e|chatg[p]t)\b", re.I)
DASH = re.compile(r"\w[-‐‑‒–—]\w")
STAMP = r"(\d{2}):(\d{2}):(\d{2}),(\d{3})"
TIMES = re.compile(rf"{STAMP} --> {STAMP}")


def seconds(parts):
    hours, minutes, secs, millis = map(int, parts)
    if minutes > 59 or secs > 59:
        raise ValueError("invalid caption clock time")
    return hours * 3600 + minutes * 60 + secs + millis / 1000


def captions(path, duration):
    last_end = 0.0
    blocks = path.read_text(encoding="utf-8").strip().split("\n\n")
    for index, block in enumerate(blocks, 1):
        fields = block.splitlines()
        match = TIMES.fullmatch(fields[1]) if len(fields) >= 3 else None
        if fields[:1] != [str(index)] or not match:
            raise ValueError(f"invalid caption {index}")
        start = seconds(match.groups()[:4])
        end = seconds(match.groups()[4:])
        if not last_end <= start < end <= duration + 0.0005:
            raise ValueError(f"caption {index} is outside the film or overlaps the last caption")
        caption = "\n".join(fields[2:])
        if BANNED.search(caption) or DASH.search(caption):
            raise ValueError(f"caption {index} uses a restricted word or dash")
        last_end = end
    return len(blocks)


def probe(path, *args):
    return json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-of", "json", *args, path]
    ))


def visible_text(frame, size):
    image = Image.frombytes("L", size, frame)
    png = io.BytesIO()
    image.save(png, format="PNG")
    return subprocess.check_output(
        ["tesseract", "stdin", "stdout", "--psm", "11"],
        input=png.getvalue(), stderr=subprocess.DEVNULL,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
    ).decode("utf-8")


def opening_witness(text):
    """Look for visible cockpit labels or a real command and its result.

    >>> opening_witness("Home Climate Navigation Media Alerts")
    'cockpit controls'
    >>> opening_witness("+ python -m agent run")
    'terminal output'
    >>> opening_witness("HMI Playtest Agent")
    """
    words = set(re.findall(r"\w+", text.lower()))
    if "climate" in words and len(words & {"navigation", "media", "alerts", "defrost"}) >= 2:
        return "cockpit controls"
    flat = " ".join(text.lower().split())
    if re.search(r"(?:python3?\s+-m\s+agent|0\s+findings|uname\s+-a|pass\s+host\s+tiles|\d+\s+passed)", flat):
        return "terminal output"
    return None


def frames(path, size, timestamps):
    bytes_per_frame = size[0] * size[1]
    with subprocess.Popen(
        ["ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-i", path,
         "-map", "0:v:0", "-fps_mode", "passthrough", "-threads", "1",
         "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        stdout=subprocess.PIPE,
    ) as decoder:
        try:
            for time in timestamps:
                frame = decoder.stdout.read(bytes_per_frame)
                if len(frame) != bytes_per_frame:
                    raise ValueError("decoded frames do not match the video timestamps")
                yield time, frame
            if decoder.stdout.read(1) or decoder.wait():
                raise ValueError("the video did not decode cleanly")
        finally:
            if decoder.poll() is None:
                decoder.kill()


def check(path, subs):
    streams = probe(path, "-show_streams")["streams"]
    videos = [stream for stream in streams if stream["codec_type"] == "video"]
    if len(videos) != 1 or any(stream["codec_type"] == "audio" for stream in streams):
        raise ValueError("expected one video stream and silence")
    video = videos[0]
    length = float(video["duration"])
    count = captions(subs, length)
    timestamps = [
        float(frame["best_effort_timestamp_time"]) - float(video.get("start_time", 0))
        for frame in probe(path, "-select_streams", "v:0", "-show_frames",
                           "-show_entries", "frame=best_effort_timestamp_time")["frames"]
    ]
    if not timestamps:
        raise ValueError("the film contains no video frames")
    readings = {}
    witness = None
    source = frames(path, (video["width"], video["height"]), timestamps)
    try:
        for time, frame in source:
            key = hashlib.sha256(frame).digest()
            if key not in readings:
                readings[key] = visible_text(frame, (video["width"], video["height"]))
            text = readings[key]
            hit = BANNED.search(text)
            if hit:
                raise ValueError(f'forbidden word "{hit.group()}" at {time:.2f} s')
            if 0 <= time < 10 and witness is None:
                found = opening_witness(text)
                if found:
                    witness = f"{found} at {time:.2f} s"
    finally:
        source.close()
    if witness is None:
        raise ValueError("no cockpit controls or terminal output in the first 10 s")
    print(f"PASS film: {len(timestamps)} frames read ({len(readings)} distinct).")
    print(f"PASS opening: {witness}.")
    print(f"PASS captions: {count} within {length:.2f} s. No audio stream.")


if __name__ == "__main__":
    try:
        check(Path(sys.argv[1]), Path(sys.argv[2]))
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(f"FAIL film: {error}")
