import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from ask import make_frame, picture_analysis, score


class ProbeTest(unittest.TestCase):
    def test_picture_analysis(self):
        with TemporaryDirectory() as folder:
            frame = Path(folder) / "frame.png"
            truth = make_frame(frame, Path(folder) / "truth.json")
            self.assertEqual(score(truth, picture_analysis(frame)), (6, 6, 6, 0))

    def test_fixture(self):
        with TemporaryDirectory() as folder:
            frame = Path(folder) / "frame.png"
            truth = Path(folder) / "truth.json"
            buttons = make_frame(frame, truth)
            with Image.open(frame) as image:
                self.assertEqual(image.size, (1280, 768))
                for button in buttons:
                    left, top, right, bottom = button["box"]
                    self.assertLess(left, right)
                    self.assertLess(top, bottom)
                    self.assertEqual(image.getpixel((left + 35, top + 35)), (37, 73, 97))
            self.assertEqual(len(buttons), 6)
            self.assertEqual(len({button["text"] for button in buttons}), 6)
            self.assertTrue(truth.is_file())

    def test_scores_swapped_labels_by_position(self):
        truth = [
            {"text": "Radio", "box": [10, 10, 90, 90]},
            {"text": "Maps", "box": [110, 10, 190, 90]},
        ]
        answer = [
            {"text": "Maps", "box": [10, 10, 90, 90]},
            {"text": "Radio", "box": [110, 10, 190, 90]},
        ]
        self.assertEqual(score(truth, answer), (2, 0, 2, 0))

    def test_scores_missing_box_and_duplicates(self):
        truth = [
            {"text": "Radio", "box": [10, 10, 90, 90]},
            {"text": "Maps", "box": [110, 10, 190, 90]},
        ]
        answer = [
            {"text": "radio", "box": [10, 10, 90, 90]},
            {"text": "Radio", "box": [15, 15, 85, 85]},
            {"text": "Maps", "box": [190, 12, 200, 50]},
            {"text": "Sliders", "box": [10, 110, 100, 200]},
        ]
        self.assertEqual(score(truth, answer), (2, 2, 1, 2))


if __name__ == "__main__":
    unittest.main()
