# SPDX-License-Identifier: Apache-2.0
"""Create an offline report from observations and confirmed bugs."""
from collections.abc import Sequence
from dataclasses import dataclass
from html import escape
from pathlib import Path
from shutil import copyfile
from urllib.parse import quote

from agent.map import ScreenMap
from agent.oracles import Bug
from agent.probe_client import Action, Facts, InputKind

from ._style import STYLE


@dataclass(frozen=True)
class Finding:
    """A confirmed bug, its local clip, and its generated test file."""
    bug: Bug
    clip: Path
    test: Path


def write_report(screens: ScreenMap, findings: Sequence[Finding], directory: Path) -> Path:
    """Write a local HTML page with a map, replay clips, facts and test links."""
    directory.mkdir(parents=True, exist_ok=True)
    screen_ids = {key: f"screen-{index}" for index, key in enumerate(screens.views, 1)}
    cards = [
        _finding_card(finding, directory, index, screen_ids)
        for index, finding in enumerate(findings, 1)
    ]
    report = directory / "index.html"
    report.write_text(
        f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>HMI Playtest Report</title>
<style>{STYLE}</style>
</head>
<body>
<header class="masthead"><div class="wrap header-row">
  <div><p class="product">HMI Playtest</p><h1>Playtest report</h1></div>
  <nav aria-label="Report sections"><a href="#findings">Findings</a>
    <a href="#screens">Screen map</a></nav>
</div></header>
<main class="wrap">
  <section aria-labelledby="findings">
    <div class="section-heading"><h2 id="findings">Confirmed findings</h2>
      <span class="count">{len(cards)} confirmed</span></div>
    {''.join(cards) if cards else '<p class="empty">No confirmed bugs.</p>'}
  </section>
  <section aria-labelledby="screens">
    <div class="section-heading"><h2 id="screens">Screen map</h2>
      <span class="count">{len(screen_ids)} screens · {len(screens.steps)} observations</span></div>
    {_screen_map(screens, screen_ids)}
  </section>
</main>
</body>
</html>
""",
        encoding="utf-8",
    )
    return report


def _copy_asset(source: Path, directory: Path, index: int, role: str) -> str:
    relative = Path("assets", str(index), role, source.name)
    target = directory / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() != target.resolve():
        copyfile(source, target)
    return quote(relative.as_posix())


def _finding_card(
    finding: Finding, directory: Path, index: int, screen_ids: dict[str, str]
) -> str:
    bug = finding.bug
    clip = _copy_asset(finding.clip, directory, index, "clip")
    test = _copy_asset(finding.test, directory, index, "test")
    suffix = finding.clip.suffix.lower()
    if suffix in {".mp4", ".webm", ".ogv", ".ogg", ".m4v"}:
        player = f'<video src="{clip}" controls muted playsinline preload="metadata"></video>'
    elif suffix in {".gif", ".png", ".apng", ".webp", ".jpg", ".jpeg", ".avif"}:
        player = f'<img src="{clip}" alt="Replay of {escape(bug.summary)}">'
    else:
        player = ""
    kind = escape(bug.kind.replace("_", " ").replace("-", " ").capitalize())
    steps = "".join(f"<li>{_action(action)}</li>" for action in bug.actions)
    steps = f"<ol>{steps}</ol>" if steps else "<p>No replay steps recorded.</p>"
    return f"""
<article class="finding" data-kind="{escape(bug.kind)}" aria-labelledby="finding-{index}">
  <header class="finding-head">
    <span class="kind">{kind}</span>
    <h3 id="finding-{index}">{escape(bug.summary)}</h3>
    <p>Screen {_screen_link(bug.screen, screen_ids)}</p>
  </header>
  <div class="finding-body">
    <figure>{player}<figcaption><a href="{clip}">Open replay clip</a></figcaption></figure>
    <div class="replay">
      <h4>Replay steps</h4>{steps}
      <h4>QNX evidence</h4>{_evidence(bug.facts)}
      <a class="test-link" href="{test}">Open generated test</a>
    </div>
  </div>
</article>"""


def _action(action: Action) -> str:
    if action.kind == InputKind.KEY:
        description = f"Key {action.value}"
    else:
        description = f"{action.kind.name.capitalize()} at ({action.x}, {action.y})"
        if action.value:
            description += f", value {action.value}"
    if action.contact:
        description += f", contact {action.contact}"
    if action.flags:
        description += f", flags {action.flags}"
    return description


def _evidence(facts: Facts) -> str:
    processes = {process["pid"]: process for process in facts["processes"]}

    def process_label(pid: int) -> str:
        process = processes.get(pid)
        return f'{escape(process["name"])} (pid {pid})' if process else f"pid {pid}"

    lines = []
    for thread in facts["threads"]:
        tid, state = thread["tid"], escape(thread["state"])
        line = f'Thread {tid} of {process_label(thread["pid"])}'
        if thread["blocked_on_pid"] is not None:
            line += f' blocked on {process_label(thread["blocked_on_pid"])}'
        lines.append(f"{line}, state {state}.")
    for crash in facts["crashes"]:
        lines.append(f'Crash notice for {process_label(crash["pid"])}. {escape(crash["notice"])}')
    for process in processes.values():
        if process["memory_bytes"] is not None:
            lines.append(f'{process_label(process["pid"])} used {process["memory_bytes"]} bytes.')
    for log in facts["logs"]:
        lines.append(f'Log from {process_label(log["pid"])}. {escape(log["line"])}')
    if not lines and not processes:
        return "<p>No process facts recorded.</p>"
    if not lines:
        lines = [process_label(pid) for pid in processes]
    return '<ul class="facts">' + "".join(f"<li>{line}</li>" for line in lines) + "</ul>"


def _screen_link(key: str, screen_ids: dict[str, str]) -> str:
    label = escape(key)
    return f'<a href="#{screen_ids[key]}">{label}</a>' if key in screen_ids else label


def _screen_map(screens: ScreenMap, screen_ids: dict[str, str]) -> str:
    if not screens.views and not screens.steps:
        return '<p class="empty">No screens observed.</p>'
    nodes = []
    for key, view in screens.views.items():
        labels = ", ".join(escape(widget.label) for widget in view.widgets if widget.label)
        nodes.append(
            f'<li id="{screen_ids[key]}"><strong>{escape(key)}</strong>'
            f'<span>{labels or "No control labels recorded."}</span></li>'
        )
    transitions = [
        f"<li>{_screen_link(step.before.key, screen_ids)} "
        f'<span aria-label="to">→</span> {_screen_link(step.after.key, screen_ids)}'
        f'<span class="transition-action">{_action(step.action)}</span></li>'
        for step in screens.steps
    ]
    observed = (
        '<ol class="transitions">' + "".join(transitions) + "</ol>"
        if transitions else "<p>No transitions observed.</p>"
    )
    return (
        '<div class="map"><ul class="screens">' + "".join(nodes)
        + f'</ul><div><h3>Observed transitions</h3>{observed}</div></div>'
    )
