"""Logic fixtures for the success / termination rule (plan step 02). Run: .venv/bin/python -m pytest iros27/tests -q"""
import math
import sys
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "iros27/scripts"), str(ROOT / "src")]
from termination import success_step  # noqa: E402

DT = 0.02


def run(d_seq, e_seq, fell=None, tip=None, lost=None):
    """Feed per-step (d, e) for one env; returns the step index (1-based) of success or None, and final hold."""
    hold = torch.zeros(1)
    live = torch.ones(1, dtype=torch.bool)
    for i, (d, e) in enumerate(zip(d_seq, e_seq)):
        f = torch.tensor([bool(fell and fell(i))])
        tp = torch.tensor([bool(tip and tip(i))])
        ls = torch.tensor([bool(lost and lost(i))])
        ok, hold, succ = success_step(hold, live, f, tp, ls, torch.tensor([d]), torch.tensor([e]), DT)
        if bool(succ):
            return i + 1, float(hold)
        live = live & ok
    return None, float(hold)


def test_hold_is_51_float32_steps():
    k, h = run([0.05] * 100, [0.0] * 100)
    assert k == 51 and abs(h - 1.02) < 1e-5  # 1.02 s, documented in discrepancy D3


def test_position_boundary():
    assert run([0.0999] * 60, [0.0] * 60)[0] == 51
    assert run([0.1000] * 60, [0.0] * 60)[0] is None  # strict <


def test_yaw_boundary():
    assert run([0.0] * 60, [math.radians(5.99)] * 60)[0] == 51
    assert run([0.0] * 60, [math.radians(6.0)] * 60)[0] is None
    assert run([0.0] * 60, [-math.radians(5.99)] * 60)[0] == 51  # sign symmetric


def test_hold_resets_on_exit():
    d = [0.05] * 40 + [0.2] + [0.05] * 60
    assert run(d, [0.0] * len(d))[0] == 41 + 51


def test_fall_on_success_step_preempts():
    k, _ = run([0.05] * 60, [0.0] * 60, fell=lambda i: i == 50)
    assert k is None


def test_tip_and_lost_preempt():
    assert run([0.05] * 60, [0.0] * 60, tip=lambda i: i == 50)[0] is None
    assert run([0.05] * 60, [0.0] * 60, lost=lambda i: i == 50)[0] is None


def test_terminal_is_absorbing():
    # after a fall the env is not live: re-entering tolerance never succeeds
    k, _ = run([0.05] * 120, [0.0] * 120, fell=lambda i: i == 10)
    assert k is None


def test_symmetry_fold_and_sphere():
    from quadcoop.stage1b.mdp import fold
    err = torch.tensor([math.pi / 2, math.pi / 2, math.pi / 2, math.radians(93.0)])
    sym = torch.tensor([0.0, 4.0, 2.0, 4.0])  # sphere, cube (4-fold), long (2-fold), cube off by 3 deg
    f = fold(err, sym)
    assert float(f[0]) == 0.0  # sphere: any yaw is right
    assert abs(float(f[1])) < 1e-6  # 90 deg on a 4-fold object is aligned
    assert abs(abs(float(f[2])) - math.pi / 2) < 1e-6  # 90 deg on a 2-fold object is the worst case
    assert abs(float(f[3]) - math.radians(3.0)) < 1e-5


def test_clock_continuity_hold_survives_copy():
    # a branch copies S['hold'] with the state: a copy taken mid-hold finishes on the same step as its source
    hold = torch.zeros(2)
    live = torch.ones(2, dtype=torch.bool)
    z = torch.zeros(2, dtype=torch.bool)
    steps = []
    for i in range(80):
        if i == 30:
            hold[1] = hold[0]  # the branch copy
        _, hold, succ = success_step(hold, live, z, z, z, torch.full((2,), 0.05), torch.zeros(2), DT)
        if i < 30:
            hold[1] = 0.0  # lane 1 is junk before the copy
        steps.append(succ.clone())
    first = [next(i for i, s in enumerate(steps) if bool(s[j])) for j in range(2)]
    assert first[0] == first[1] == 50
