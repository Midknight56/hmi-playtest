# SPDX-License-Identifier: Apache-2.0
"""Collect complete tap observations through the explorer's probe interface."""
from math import ceil
from time import monotonic

from agent.oracles import blocked_peer
from agent.perception import assemble_frame
from agent.probe_client import Action, Facts, Frame, InputKind, ProbeClient


class ObservationClient:
    """Give releases time to respond and resolve the UI thread's peer name.

    A release can repaint the button back to its appearance before the press.
    Keep waiting for a visible response when that is the only new frame.
    """

    def __init__(self, probe: ProbeClient, *, response_window_ms: int = 2200, ui_tid: int | None = None):
        if response_window_ms < 1:
            raise ValueError("The response window must be positive")
        self.probe = probe
        self.response_window_ms = response_window_ms
        self.ui_tid = ui_tid
        self._pressed: dict[int, Frame] = {}
        self._current: Frame | None = None
        self._before_tap: Frame | None = None
        self._observed: Frame | None = None

    def inject(self, action: Action) -> None:
        self._before_tap = None
        if action.kind == InputKind.DOWN and self._current is not None:
            self._pressed[action.contact] = self._current
        elif action.kind == InputKind.UP:
            self._before_tap = self._pressed.pop(action.contact, None)
        self.probe.inject(action)

    def get_frame(self, since_id: int = 0) -> Frame:
        if self._observed is not None:
            frame = self._observed
            self._observed = None
            self._current = frame
            if since_id == frame.frame_id:
                return Frame(frame.frame_id, frame.width, frame.height, ())
            return frame
        update = self.probe.get_frame(since_id)
        self._current = assemble_frame(update, self._current if since_id else None)
        return update

    def wait_for_change(self, since_id: int, timeout_ms: int) -> tuple[int, bool]:
        baseline = self._before_tap
        if baseline is None:
            return self.probe.wait_for_change(since_id, timeout_ms)

        deadline = monotonic() + max(timeout_ms, self.response_window_ms) / 1000
        while True:
            left_ms = ceil((deadline - monotonic()) * 1000)
            if left_ms <= 0:
                return since_id, False
            frame_id, changed = self.probe.wait_for_change(since_id, left_ms)
            if not changed:
                return frame_id, False
            observed = self._observed or self._current
            update = self.probe.get_frame(since_id)
            self._observed = assemble_frame(update, observed)
            if self._observed.tiles != baseline.tiles:
                return self._observed.frame_id, True
            since_id = self._observed.frame_id

    def facts(self, pid: int = 0, after_cursor: int = 0) -> Facts:
        facts = self.probe.facts(pid, after_cursor)
        peer = blocked_peer(facts, pid, self.ui_tid) if pid else None
        if peer and not any(proc["pid"] == peer for proc in facts["processes"]):
            facts = {**facts, "processes": facts["processes"] + self.probe.facts(peer)["processes"]}
        return facts
