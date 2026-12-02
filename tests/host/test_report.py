# SPDX-License-Identifier: Apache-2.0
"""Check a portable report against sample oracle and replay output."""
from html.parser import HTMLParser
from pathlib import Path
from shutil import move
from urllib.parse import unquote, urlsplit

from PIL import Image

from agent.map import ScreenMap, Step
from agent.oracles import Bug
from agent.perception import View, Widget
from agent.probe_client import Action, Frame, InputKind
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
        "Down at (88, 75)", "Up at (88, 75)", "Key 13", "flags 1",
        "mediasvc", "pid 73", "REPLY", "8192 bytes", "Signal 11 & dump saved",
        "Defrost <img src=bad>", "Defrost request <script>alert(1)</script>",
        "Screen map", "climate", "settings", "Reset & close", "Up at (214, 74)",
    ):
        assert value in content
    assert content.index("Down at (88, 75)") < content.index("Up at (88, 75)")
    assert not page.attrs("script")

    images = [local_target(report, attrs["src"]) for attrs in page.attrs("img")]
    assert len(images) == len(findings)
    for image, finding in zip(images, findings, strict=True):
        assert image.read_bytes() == finding.clip.read_bytes()
        with Image.open(image) as clip:
            assert clip.is_animated and clip.n_frames >= 2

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
