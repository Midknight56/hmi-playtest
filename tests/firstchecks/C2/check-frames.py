from pathlib import Path

from PIL import Image


evidence = Path(__file__).resolve().parents[3] / "evidence" / "first-checks"
for name, offset in (("gtk", 0), ("plain", 32)):
    with Image.open(evidence / f"C2-{name}.png") as image:
        frame = image.convert("RGB")
    assert frame.size == (1280, 768), (name, frame.size)
    for y in (122, 190, 258):
        button_fill = frame.getpixel((64 + offset, y + offset))
        assert button_fill[2] > button_fill[1] > button_fill[0], (
            name, y, f"expected blue button, got {button_fill}"
        )
    for y, height in ((48, 48), (112, 52), (180, 52), (248, 52)):
        box = (64 + offset, y + 5 + offset, 576 + offset, y + height - 5 + offset)
        bright_pixels = sum(min(pixel) > 210 for pixel in frame.crop(box).getdata())
        assert bright_pixels > 30, (name, y, "expected visible light text")
    print(f"PASS: {name} frame shows three blue buttons and four text regions")
