"""The per-step termination / success rule of the 2 -> 3 trees, factored out of scripts/chain_branch.py unchanged
(v1 semantics) so it can be unit-tested (iros27/tests/test_termination.py).

Success: object within pos_tol (10 cm) AND folded yaw error within yaw_tol (6 deg), held continuously for hold_s
(1 s, accumulated in the hold tensor's dtype: float32 with dt = 0.02 s needs 51 steps = 1.02 s). Leaving the
tolerance resets the hold. A robot fall, object tip or object loss on the same step pre-empts success. The yaw error
must already be folded by the object's symmetry (stage1b.mdp.fold; symmetry 0 = sphere = any yaw).
"""
from __future__ import annotations

import math

import torch

POS_TOL, YAW_TOL, HOLD_S = 0.10, math.radians(6.0), 1.0


def success_step(hold, live, fell_any, tipped, lost, d, e, dt, pos_tol=POS_TOL, yaw_tol=YAW_TOL, hold_s=HOLD_S):
    """-> (ok, new_hold, succ). ok = still running and nothing failed this step."""
    ok = live & ~fell_any & ~tipped & ~lost
    inside = ok & (d < pos_tol) & (e.abs() < yaw_tol)
    hold = torch.where(inside, hold + dt, torch.zeros_like(hold))
    return ok, hold, ok & (hold >= hold_s)
