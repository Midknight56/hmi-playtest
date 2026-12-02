# SPDX-License-Identifier: Apache-2.0
"""Check a portable report against sample oracle and replay output."""
from html.parser import HTMLParser
from pathlib import Path
from shutil import move
from urllib.parse import unquote, urlsplit

from PIL import Image, ImageDraw, ImageFont

from agent.map import ScreenMap, Step
from agent.oracles import Bug
from agent.perception import View, Widget
from agent.probe_client import Action, Frame, InputKind, Tile
from agent.report import Finding, write_report

FIXTURES = Path(__file__).parent / "fixtures" / "report"


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.content = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.content.append(data)

    def attrs(self, tag):
        return [attrs for name, attrs in self.tags if name == tag]


def report_inputs():
    """Build the records produced by the oracle and replay stages."""
    climate = View("climate", Frame(1, 480, 240, ()), (
        Widget("Defrost <img src=bad>", 40, 50, 110, 70),
        Widget("Settings", 192, 50, 110, 70),
    ))
    settings = View("settings", Frame(2, 480, 240, ()), (
        Widget("Reset & close", 64, 72, 140, 60),
    ))
    down = Action(InputKind.DOWN, 88, 75, contact=1)
    up = Action(InputKind.UP, 88, 75, contact=1)
    navigate = Action(InputKind.UP, 214, 74)
    clean = dict(cursor=0, processes=[], threads=[], crashes=[], logs=[])
    frozen = dict(
        clean, cursor=5,
        processes=[
            dict(pid=42, name="cockpit", memory_bytes=8192),
            dict(pid=73, name="mediasvc", memory_bytes=None),
        ],
        threads=[dict(pid=42, tid=1, state="REPLY", blocked_on_pid=73)],
        logs=[dict(pid=42, line="Defrost request <script>alert(1)</script>")],
    )
    crashed = dict(clean, cursor=6, crashes=[dict(pid=42, notice="Signal 11 & dump saved")])
    screens = ScreenMap(views={view.key: view for view in (climate, settings)}, steps=[
        Step(climate, up, climate, frozen, 0),
        Step(climate, navigate, settings, clean, 0),
    ])
    findings = [
        Finding(Bug("freeze", climate.key, "Defrost left the screen frozen",
                    (down, up), frozen),
                FIXTURES / "defrost.gif", FIXTURES / "freeze" / "replay.py"),
        Finding(Bug("crash", settings.key, "Reset closed the app",
                    (Action(InputKind.UP, 94, 103),), crashed),
                FIXTURES / "reset.gif", FIXTURES / "crash" / "replay.py"),
        Finding(Bug("dead_button", settings.key, "Reset ignored a keyboard press",
                    (Action(InputKind.KEY, value=13, flags=1),), clean),
                FIXTURES / "reset key.gif", FIXTURES / "button" / "replay.py"),
    ]
    return screens, findings


def local_target(report, link):
    parts = urlsplit(link)
    assert not (parts.scheme or parts.netloc or parts.query or parts.fragment)
    target = (report.parent / unquote(parts.path)).resolve()
    assert target.is_relative_to(report.parent.resolve())
    return target


def test_report_cards_replay_facts_and_map(tmp_path):
    screens, findings = report_inputs()
    report = write_report(screens, findings, tmp_path / "report")
    new_folder = tmp_path / "moved report"
    move(report.parent, new_folder)
    report = new_folder / report.name
    html = report.read_text(encoding="utf-8")
    page = Page(html)
    content = " ".join(page.content)

    assert len(page.attrs("article")) == len(findings)
    assert [card["data-kind"] for card in page.attrs("article")] == [
        "freeze", "crash", "dead_button",
    ]
    for finding in findings:
        assert finding.bug.summary in content
    for value in (
        "Tap at (88, 75)", "Key 13", "flags 1",
        "mediasvc", "pid 73", "REPLY", "8192 bytes", "Signal 11 & dump saved",
        "Defrost <img src=bad>", "Defrost request <script>alert(1)</script>",
        "Screen map", "Screen 1", "Screen 2", "Reset & close",
    ):
        assert value in content
    assert "Up at (214, 74)" not in content
    assert not page.attrs("script")

    images = [local_target(report, attrs["src"]) for attrs in page.attrs("img")]
    assert len(images) == 2 * len(findings)
    for index, finding in enumerate(findings):
        before, after = images[2 * index:2 * index + 2]
        with Image.open(finding.clip) as clip:
            with Image.open(before) as image:
                assert image.tobytes() == clip.convert("RGBA").tobytes()
            clip.seek(clip.n_frames - 1)
            with Image.open(after) as image:
                assert image.tobytes() == clip.convert("RGBA").tobytes()

    anchors = {attrs["id"] for _, attrs in page.tags if "id" in attrs}
    test_links = []
    for attrs in page.attrs("a"):
        href = attrs["href"]
        if href.startswith("#"):
            assert href[1:] in anchors
        elif href.endswith(".py"):
            test_links.append(local_target(report, href))
        else:
            assert local_target(report, href).is_file()
    assert len(test_links) == len(set(test_links)) == len(findings)
    for link, finding in zip(test_links, findings, strict=True):
        assert link.read_bytes() == finding.test.read_bytes()


def test_report_empty(tmp_path):
    report = write_report(ScreenMap(), [], tmp_path)
    page = Page(report.read_text(encoding="utf-8"))
    content = " ".join(page.content)
    assert "No confirmed bugs" in content
    assert "No screens observed" in content
    assert not page.attrs("article")
    assert not page.attrs("img")


def test_report_reads_new_screen_titles_and_tapped_words(tmp_path):
    def font(size):
        try:
            return ImageFont.truetype("DejaVuSans.ttf", size)
        except OSError:
            return ImageFont.truetype("arial.ttf", size)

    def draw_view(key, title, button, x):
        width, height = 680, 380
        image = Image.new("RGBA", (width, height), "#172630")
        draw = ImageDraw.Draw(image)
        draw.text((24, 10), "Toolbar", fill="white", font=font(17))
        if title:
            draw.text((30, 57), title, fill="white", font=font(40))
        draw.text((60, 282), "Very large footer", fill="white", font=font(58))
        draw.rectangle((x, 172, x + 186, 226), fill="#315568")
        draw.text((x + 16, 182), button, fill="white", font=font(24))
        frame = Frame(1, width, height, (Tile(0, 0, width, height, image.tobytes()),))
        return View(key, frame, (Widget("", x, 172, 187, 55),))

    first = draw_view("1a" * 16, "Depot overview", "Load cargo", 290)
    second = draw_view("2b" * 16, "Cargo desk", "Send crate", 96)
    blank_pixels = Image.new("RGBA", (680, 380), "#172630").tobytes()
    blank = View("3c" * 16, Frame(3, 680, 380, (Tile(0, 0, 680, 380, blank_pixels),)), ())
    _, fixtures = report_inputs()
    facts = fixtures[0].bug.facts
    stray = Action(InputKind.UP, 11, 13)
    actions = (stray, Action(InputKind.DOWN, 411, 213), Action(InputKind.UP, 411, 213),
               Action(InputKind.DOWN, 12, 151), Action(InputKind.UP, 12, 151),
               Action(InputKind.DOWN, 203, 213), Action(InputKind.UP, 203, 213))
    views = (first, first, first, second, second, second, second, blank)
    steps = [Step(before, action, after, facts, 0)
             for before, action, after in zip(views[:-1], actions, views[1:], strict=True)]
    screens = ScreenMap()
    for step in steps:
        screens.record(step)
    fixture = fixtures[0]
    bug = Bug("freeze", second.key, "The depot stopped responding.", actions, facts)
    finding = Finding(bug, fixture.clip, fixture.test, original_steps=8, capped=True)
    report = write_report(screens, [finding], tmp_path / "report")
    page = Page(report.read_text(encoding="utf-8"))
    content = " ".join(page.content)

    assert all(name in content for name in ("Depot overview", "Cargo desk", "Screen 3"))
    assert "Very large footer" not in content
    assert all(view.key not in content for view in views)
    assert [attrs["data-screen"] for attrs in page.attrs("li") if "data-screen" in attrs] == [
        first.key, second.key, blank.key,
    ]
    expected = (bug.summary, "Before", "After", "Tap Load cargo", "Tap at (12, 151)",
                "Tap Send crate", "Details", "QNX evidence", "Open generated test")
    offsets = [content.index(item) for item in expected]
    assert offsets == sorted(offsets)
    assert 'Tap at (11, 13)' not in content
    assert "Down at" not in content and "Up at" not in content
    assert page.attrs("details") == [{}]
    assert "8 steps before shortening. 3 steps after." in content
    assert "The replay limit stopped further shortening." in content
    for attrs, view in zip(page.attrs("img"), (second, blank), strict=True):
        with Image.open(local_target(report, attrs["src"])) as screenshot:
            assert screenshot.tobytes() == view.frame.tiles[0].pixels


def test_report_map_merges_views_with_the_same_title(tmp_path):
    from agent.report._labels import ScreenText

    class Titles(ScreenText):
        names = {"a1": "Media", "a2": "Media", "b1": "Alerts"}

        def title(self, view):
            return self.names[view.key]

        def label(self, view, widget):
            return widget.label

        def tapped(self, view, action):
            return ""

    def view(key, *labels):
        return View(key, Frame(1, 480, 240, ()),
                    tuple(Widget(label, 10 + 60 * i, 10, 50, 40) for i, label in enumerate(labels)))

    playing, paused, alerts = view("a1", "Play", "Next"), view("a2", "Play", "Cover"), view("b1", "Acknowledge")
    down, up = Action(InputKind.DOWN, 20, 20, contact=1), Action(InputKind.UP, 20, 20, contact=1)
    facts = dict(cursor=0, processes=[], threads=[], crashes=[], logs=[])
    screens = ScreenMap()
    for before, after in ((playing, paused), (paused, playing), (playing, paused), (paused, alerts)):
        screens.record(Step(before, down, before, facts, 0))
        screens.record(Step(before, up, after, facts, 0))
    page = Page(write_report(screens, [], tmp_path, text=Titles()).read_text(encoding="utf-8"))
    content = " ".join(page.content)

    nodes = [attrs for attrs in page.attrs("li") if "data-screen" in attrs]
    assert [attrs["data-screen"] for attrs in nodes] == ["a1", "b1"]
    assert "2 screens" in content
    assert "Play, Next, Cover" in content
    links = [attrs["href"] for attrs in page.attrs("a") if attrs.get("href", "").startswith("#screen-")]
    assert set(links) <= {"#" + attrs["id"] for attrs in nodes}
    transitions = [attrs for attrs in page.attrs("li") if "data-screen" not in attrs]
    assert len(transitions) == 2
