# SPDX-License-Identifier: Apache-2.0
"""Create an offline report from observations and confirmed bugs."""
from collections.abc import Sequence
from dataclasses import dataclass
from html import escape
from pathlib import Path
from shutil import copyfile
from urllib.parse import quote

from PIL import Image

from agent.map import ScreenMap, Step
from agent.oracles import Bug
from agent.perception import View
from agent.probe_client import Action, Facts, InputKind
from agent.shrink import action_groups

from ._labels import ScreenText
from ._style import STYLE


@dataclass(frozen=True)
class Finding:
    """A bug with its observation clip, replay trace and generated test."""
    bug: Bug
    clip: Path
    test: Path
    steps: tuple[Step, ...] | None = None
    original_steps: int | None = None
    capped: bool = False
    observed_screen: str | None = None


def write_report(screens: ScreenMap, findings: Sequence[Finding], directory: Path,
                 *, text: ScreenText | None = None) -> Path:
    """Write a local HTML page with finding snapshots, replay steps and a screen map."""
    directory.mkdir(parents=True, exist_ok=True)
    text = text if text is not None else ScreenText()
    names = {key: text.title(view) or f"Screen {index}"
             for index, (key, view) in enumerate(screens.views.items(), 1)}
    # Views that share a title are one screen whose status text changed: one anchor for all of them.
    anchors: dict[str, str] = {}
    screen_ids = {key: anchors.setdefault(names[key], f"screen-{len(anchors) + 1}") for key in screens.views}
    cards = [
        _finding_card(finding, directory, index, screen_ids, names, screens.steps, text)
        for index, finding in enumerate(findings, 1)
    ]
    toc = "".join(
        f'<a class="sub" href="#finding-{index}">{escape(finding.bug.kind.replace("_", " ").capitalize())}'
        f'<small>{escape(finding.bug.summary)}</small></a>'
        for index, finding in enumerate(findings, 1)
    )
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
<header class="masthead"><div class="header-row">
  <div><p class="product">HMI Playtest</p><h1>Playtest report</h1></div>
  <nav aria-label="Report sections"><a href="#findings">Findings</a>
    <a href="#screens">Screen map</a></nav>
</div></header>
<div class="doc">
<nav class="toc" aria-label="Contents"><p class="toc-label">Contents</p>
  <a href="#findings">Confirmed findings</a>{toc}
  <a href="#screens">Screen map</a>
</nav>
<main>
  <section aria-labelledby="findings">
    <div class="section-heading"><h2 id="findings">Confirmed findings</h2>
      <span class="count">{len(cards)} confirmed</span></div>
    {''.join(cards) if cards else '<p class="empty">No confirmed bugs.</p>'}
  </section>
  <section aria-labelledby="screens">
    <div class="section-heading"><h2 id="screens">Screen map</h2>
      <span class="count">{len(anchors)} screens · {len(screens.steps)} observations</span></div>
    {_screen_map(screens, screen_ids, names, text)}
  </section>
</main>
</div>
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


def _snapshots(finding: Finding, steps: Sequence[Step], directory: Path, index: int) -> str:
    folder = Path("assets", str(index), "screens")
    (directory / folder).mkdir(parents=True, exist_ok=True)
    trigger = action_groups(tuple(step.action for step in steps))
    if trigger:
        last = max(trigger, key=lambda group: group[-1])
        views = (steps[last[0]].before, steps[last[-1]].after)
    else:
        views = (None, None)

    figures = []
    for view, caption in zip(views, ("Before", "After"), strict=True):
        target = folder / (caption.lower() + ".png")
        if view is not None and view.frame.tiles:
            frame = view.frame
            Image.frombytes("RGBA", (frame.width, frame.height), frame.tiles[0].pixels).save(directory / target)
        elif finding.clip.suffix.lower() in {".gif", ".png", ".apng", ".webp", ".jpg", ".jpeg"}:
            with Image.open(finding.clip) as clip:
                if caption == "After":
                    clip.seek(getattr(clip, "n_frames", 1) - 1)
                clip.convert("RGBA").save(directory / target)
        else:
            figures.append(f'<figure><figcaption>{caption}</figcaption><p>Screenshot unavailable.</p></figure>')
            continue
        figures.append(f'<figure><figcaption>{caption}</figcaption>'
                       f'<img src="{target.as_posix()}" alt="{caption} the finding"></figure>')
    return '<div class="snapshots">' + "".join(figures) + "</div>"


def _finding_card(finding: Finding, directory: Path, index: int, screen_ids: dict[str, str],
                  names: dict[str, str], observed: Sequence[Step], text: ScreenText) -> str:
    bug = finding.bug
    clip = _copy_asset(finding.clip, directory, index, "clip")
    test = _copy_asset(finding.test, directory, index, "test")
    trace = finding.steps
    if trace is None:
        prefix = observed[:len(bug.actions)]
        trace = prefix if tuple(step.action for step in prefix) == bug.actions else ()
    kind = escape(bug.kind.replace("_", " ").replace("-", " ").capitalize())
    groups = action_groups(bug.actions)
    steps = "".join(f"<li>{_describe_group(bug.actions, group, trace, text)}</li>" for group in groups)
    steps = f"<ol>{steps}</ol>" if steps else "<p>No replay steps recorded.</p>"
    counts = ""
    if finding.original_steps is not None:
        original, remaining = finding.original_steps, len(groups)
        counts = (f'<p class="count">{original} {"step" if original == 1 else "steps"} before shortening. '
                  f'{remaining} {"step" if remaining == 1 else "steps"} after.</p>')
    if finding.capped:
        counts += '<p class="count">The replay limit stopped further shortening.</p>'
    screen = bug.screen if bug.screen in names else finding.observed_screen or bug.screen
    return f"""
<article class="finding" data-kind="{escape(bug.kind)}" data-screen="{escape(bug.screen)}" aria-labelledby="finding-{index}">
  <header class="finding-head">
    <span class="kind">{kind}</span>
    <h3 id="finding-{index}">{escape(bug.summary)}</h3>
    <p>{_screen_link(screen, screen_ids, names, trace[-1].before if trace else None, text)}</p>
  </header>
  <div class="finding-body">
    {_snapshots(finding, trace, directory, index)}
    <div class="replay"><h4>Replay steps</h4>{steps}{counts}</div>
    <details><summary>Details</summary>
      <h4>QNX evidence</h4>{_evidence(bug.facts)}
      <a href="{clip}">Open observation clip</a>
    </details>
    <a class="test-link" href="{test}">Open generated test</a>
  </div>
</article>"""


def _action(action: Action) -> str:
    if action.kind == InputKind.KEY:
        description = f"Key {action.value}"
    else:
        verb = "Press" if action.kind == InputKind.DOWN else action.kind.name.capitalize()
        description = f"{verb} at ({action.x}, {action.y})"
        if action.value:
            description += f", value {action.value}"
    if action.contact:
        description += f", contact {action.contact}"
    if action.flags:
        description += f", flags {action.flags}"
    return description


def _describe_group(actions: Sequence[Action], group: tuple[int, ...],
                    steps: Sequence[Step], text: ScreenText) -> str:
    start, end = group[0], group[-1]
    action = actions[start]
    if actions[end].kind != InputKind.UP:
        return _action(action)
    label = text.tapped(steps[start].before, action) if start < len(steps) else ""
    if (action.x, action.y) != (actions[end].x, actions[end].y):
        return f"Drag from ({action.x}, {action.y}) to ({actions[end].x}, {actions[end].y})"
    return f"Tap {escape(label)}" if label else f"Tap at ({action.x}, {action.y})"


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


def _screen_link(key: str, screen_ids: dict[str, str], names: dict[str, str],
                 view: View | None = None, text: ScreenText | None = None) -> str:
    label = escape(names.get(key) or (text.title(view) if text and view else "") or "Screen")
    return f'<a href="#{screen_ids[key]}">{label}</a>' if key in screen_ids else label


def _screen_map(screens: ScreenMap, screen_ids: dict[str, str], names: dict[str, str], text: ScreenText) -> str:
    if not screens.views and not screens.steps:
        return '<p class="empty">No screens observed.</p>'
    merged: dict[str, tuple[str, list[str]]] = {}
    for key, view in screens.views.items():
        first, labels = merged.setdefault(screen_ids[key], (key, []))
        for widget in view.widgets:
            if (label := text.label(view, widget)) and label not in labels:
                labels.append(label)
    nodes = [
        f'<li id="{anchor}" data-screen="{escape(key)}"><strong>{escape(names[key])}</strong>'
        f'<span>{", ".join(escape(label) for label in labels) or "No control labels recorded."}</span></li>'
        for anchor, (key, labels) in merged.items()
    ]
    actions = tuple(step.action for step in screens.steps)
    transitions, seen = [], set()
    for group in action_groups(actions):
        before, after = screens.steps[group[0]].before, screens.steps[group[-1]].after
        described = _describe_group(actions, group, screens.steps, text)
        if (edge := (screen_ids.get(before.key), screen_ids.get(after.key), described)) in seen:
            continue
        seen.add(edge)
        transitions.append(
            f"<li>{_screen_link(before.key, screen_ids, names)} "
            f'<span aria-label="to">→</span> {_screen_link(after.key, screen_ids, names)}'
            f'<span class="transition-action">{described}</span></li>'
        )
    observed = (
        '<ol class="transitions">' + "".join(transitions) + "</ol>"
        if transitions else "<p>No transitions observed.</p>"
    )
    return (
        '<div class="map"><ul class="screens">' + "".join(nodes)
        + f'</ul><div><h3>Observed transitions</h3>{observed}</div></div>'
    )
