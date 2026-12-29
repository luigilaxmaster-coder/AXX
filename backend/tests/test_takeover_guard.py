"""Tests for DeskDive-style PhysicalTakeoverGuard and read-only Win32 host input reader."""
from __future__ import annotations

import os
import time

import pytest

from backend.live.takeover_guard import PhysicalTakeoverGuard, read_win32_host_input


def test_synthetic_moves_and_small_jitter_do_not_trigger():
    hits = []
    guard = PhysicalTakeoverGuard(deadband_px=18, synthetic_grace_ms=250, on_takeover=hits.append)
    guard.begin_automation('s1', cursor_x=100, cursor_y=100, last_input_tick=1000, now=1.0)

    # Synthetic pointer jump recorded inside grace window
    guard.record_synthetic_cursor(400, 300, now=1.05)
    r1 = guard.observe_host_input(405, 302, 1010, now=1.10)
    assert r1['triggered'] is False

    # Small physical jitter (<18 px) after grace window does NOT trigger
    r2 = guard.observe_host_input(410, 306, 1010, now=1.50)
    assert r2['triggered'] is False
    assert hits == []


def test_human_pointer_deadband_triggers_exactly_once():
    hits = []
    guard = PhysicalTakeoverGuard(deadband_px=18, synthetic_grace_ms=200, on_takeover=hits.append)
    guard.begin_automation('s2', cursor_x=200, cursor_y=200, last_input_tick=500, now=2.0)

    r1 = guard.observe_host_input(240, 200, 500, now=2.5)
    assert r1['triggered'] is True
    assert r1['reason'] == 'pointer_deadband'
    assert r1['delta_px'] == 40.0

    # Subsequent movement must NOT emit duplicate takeover events
    r2 = guard.observe_host_input(500, 500, 550, now=2.6)
    assert r2['triggered'] is False
    assert r2['taken_over'] is True
    assert len(hits) == 1


def test_keyboard_tick_jump_triggers_takeover():
    hits = []
    guard = PhysicalTakeoverGuard(deadband_px=18, synthetic_grace_ms=200, on_takeover=hits.append)
    guard.begin_automation('s3', cursor_x=100, cursor_y=100, last_input_tick=700, now=3.0)

    r = guard.observe_host_input(100, 100, 742, now=3.5)
    assert r['triggered'] is True
    assert r['reason'] == 'keyboard_or_input_tick'
    assert len(hits) == 1


def test_release_takeover_is_epoch_fenced():
    guard = PhysicalTakeoverGuard(deadband_px=18)
    guard.begin_automation('s4', cursor_x=10, cursor_y=10, last_input_tick=1, now=1.0)
    ev = guard.observe_host_input(100, 10, 1, now=2.0)
    assert ev['triggered'] is True
    current_epoch = ev['epoch']

    stale = guard.release_takeover(expected_epoch=current_epoch - 1)
    assert stale['released'] is False
    assert stale['reason'] == 'STALE_EPOCH'
    assert guard.status()['taken_over'] is True

    ok = guard.release_takeover(expected_epoch=current_epoch)
    assert ok['released'] is True
    assert guard.status()['taken_over'] is False


def test_win32_read_only_host_input_smoke():
    if os.name != 'nt':
        pytest.skip('Windows-only smoke test')
    cx, cy, tick = read_win32_host_input()
    assert isinstance(cx, int) and isinstance(cy, int)
    assert isinstance(tick, int) and tick >= 0
