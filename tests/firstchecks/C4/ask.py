import argparse
import base64
import json
from pathlib import Path
from subprocess import CREATE_NO_WINDOW, run as run_process
from time import perf_counter
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont


HERE = Path(__file__).resolve().parent
WIDTH, HEIGHT = 1280, 768
BUTTON_FILL = (37, 73, 97)
PROMPT = (
    'List the buttons and their text on this car screen as JSON. '
    'Return {"buttons":[{"text":"button label","box":[left,top,right,bottom]}]}. '
    'Use integer coordinates on a 0 to 1000 scale on each axis across the full image. '
    'Copy the text exactly. Exclude headings and sliders.'
)


def make_frame(frame_path, truth_path):
    image = Image.new("RGB", (WIDTH, HEIGHT), "#0c1b2a")
    draw = ImageDraw.Draw(image)
    draw.text((64, 88), "Drive Controls", fill="#f4fbff",
              font=ImageFont.load_default(size=58), anchor="lm")
    draw.line((64, 148, 1215, 148), fill="#47687d", width=2)
    buttons = []
    font = ImageFont.load_default(size=36)
    labels = ("Navigation", "Radio", "Phone", "Climate", "Seat Heat", "Defrost")
    for index, label in enumerate(labels):
        row, column = divmod(index, 3)
        x, y = 64 + column * 392, 192 + row * 174
        box = [x, y, x + 368, y + 144]
        draw.rounded_rectangle((x, y, box[2] - 1, box[3] - 1), radius=22,
                               fill=BUTTON_FILL, outline="#75a4be", width=3)
        draw.text((x + 184, y + 72), label, fill="#f4fbff", font=font, anchor="mm")
        buttons.append({"text": label, "box": box})
    draw.text((64, 655), "Volume", fill="#f4fbff",
              font=ImageFont.load_default(size=30), anchor="lm")
    draw.line((246, 655, 1215, 655), fill="#47687d", width=8)
    draw.line((246, 655, 678, 655), fill="#73d6f7", width=8)
    draw.ellipse((662, 639, 694, 671), fill="#daeff7")
    image.save(frame_path)
    truth_path.write_text(json.dumps(buttons, indent=2) + "\n", encoding="utf-8")
    return buttons


def contains_center(box, bounds):
    if not isinstance(box, list) or len(box) != 4:
        return False
    if any(type(value) not in (int, float) for value in box):
        return False
    left, top, right, bottom = box
    if not (0 <= left < right <= WIDTH and 0 <= top < bottom <= HEIGHT):
        return False
    x, y = (left + right) / 2, (top + bottom) / 2
    return bounds[0] <= x < bounds[2] and bounds[1] <= y < bounds[3]


def score(truth, answer):
    available = set(range(len(answer)))
    assignments = {}
    # Pair by center first so swapped labels cannot earn text credit.
    for index, expected in enumerate(truth):
        inside = [i for i in sorted(available)
                  if contains_center(answer[i].get("box"), expected["box"])]
        if inside:
            picked = next((i for i in inside if answer[i].get("text") == expected["text"]),
                          inside[0])
            assignments[index] = picked
            available.remove(picked)
    centers = len(assignments)
    # A correct label can still identify a button when its center misses.
    for index, expected in enumerate(truth):
        if index in assignments:
            continue
        picked = next((i for i in sorted(available)
                       if answer[i].get("text") == expected["text"]), None)
        if picked is not None:
            assignments[index] = picked
            available.remove(picked)
    labels = sum(answer[picked].get("text") == truth[index]["text"]
                 for index, picked in assignments.items())
    return len(assignments), labels, centers, len(available)


def pixel_boxes(buttons):
    answer = []
    for button in buttons:
        if not isinstance(button, dict):
            answer.append({})
            continue
        box = button.get("box")
        if (isinstance(box, list) and len(box) == 4
                and all(type(value) is int and 0 <= value <= 1000 for value in box)):
            box = [value * extent / 1000 for value, extent in
                   zip(box, (WIDTH, HEIGHT, WIDTH, HEIGHT))]
        else:
            box = None
        answer.append({"text": button.get("text"), "box": box})
    return answer


def picture_analysis(frame):
    import cv2
    import numpy as np

    with Image.open(frame) as image:
        pixels = np.asarray(image.convert("RGB"))
    mask = cv2.inRange(pixels, BUTTON_FILL, BUTTON_FILL)
    _, _, regions, _ = cv2.connectedComponentsWithStats(mask)
    words = json.loads(run_process(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
         str(HERE / "read_text.ps1"), str(frame)],
        check=True, capture_output=True, encoding="utf-8", timeout=15,
        creationflags=CREATE_NO_WINDOW,
    ).stdout)
    answer = []
    for left, top, width, height, area in regions[1:].tolist():
        if area < 500:
            continue
        box = [left, top, left + width, top + height]
        label = [word for word in words if contains_center(word["box"], box)]
        label.sort(key=lambda word: word["box"][0])
        answer.append({"text": " ".join(word["text"] for word in label), "box": box})
    return answer


def ask(endpoint, model, frame, seed, timeout):
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": PROMPT, "images": [frame]}],
        "stream": False,
        "think": False,
        "format": "json",
        "keep_alive": "5m",
        "options": {"temperature": 0.2, "seed": seed, "num_predict": 512, "num_ctx": 4096},
    }
    request = Request(endpoint + "/api/chat", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--make-frame", action="store_true")
    mode.add_argument("--picture-analysis", action="store_true")
    parser.add_argument("--endpoint", default="http://127.0.0.1:11435")
    parser.add_argument("--model")
    args = parser.parse_args()
    frame_path = HERE / "frame.png"
    truth_path = HERE / "truth.json"
    if args.make_frame:
        make_frame(frame_path, truth_path)
        return
    truth = json.loads(truth_path.read_text(encoding="utf-8"))
    if args.picture_analysis:
        start = perf_counter()
        buttons = picture_analysis(frame_path)
        found, labels, centers, extras = score(truth, buttons)
        print(f"Picture analysis: {perf_counter() - start:.2f} s")
        print(f"Found {found}/6, text {labels}/6, centers {centers}/6, extras {extras}")
        print(json.dumps(buttons))
        return
    if not args.model:
        parser.error("--model is required to ask for answers")

    frame = base64.b64encode(frame_path.read_bytes()).decode("ascii")
    for run in range(1, 6):
        start = perf_counter()
        try:
            body = ask(args.endpoint, args.model, frame, seed=run,
                       timeout=240 if run == 1 else 30)
        except TimeoutError as error:
            print(f"Run {run}: {perf_counter() - start:.2f} s, TimeoutError: {error}",
                  flush=True)
            continue
        elapsed = perf_counter() - start
        load = body.get("load_duration", 0) / 1e9
        cached = body.get("prompt_eval_cached_count", "unknown")
        raw = body["message"]["content"]
        print(f"Run {run}: {elapsed:.2f} s (load {load:.2f} s, cached tokens {cached})",
              flush=True)
        try:
            buttons = json.loads(raw)["buttons"]
            if not isinstance(buttons, list):
                raise ValueError("buttons must be a list")
            found, labels, centers, extras = score(truth, pixel_boxes(buttons))
        except (ValueError, KeyError, TypeError) as error:
            print(f"Invalid response: {error}")
            found, labels, centers, extras = 0, 0, 0, 0
        print(f"Found {found}/6, text {labels}/6, centers {centers}/6, extras {extras}")
        print(raw, flush=True)


if __name__ == "__main__":
    main()
