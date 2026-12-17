"""IROS 2027: the 2 -> 3 decision tree with restore audits and repeats (iros27 plan steps 02-03).

Same system and task design as scripts/chain_branch.py (the v1 kc trees the frozen dispatcher was fitted on): the
contact planner (expert rule 4 + Stage 4 executor turn_debug/model_15000), robot 1 alone under the scripted controller
until robot 2 joins at t1 = 8 s by scripted approach, 80 s total, clock never restarted. Only the source lane "src" is
simulated up to t2 = 20 s; at t2 it is copied (scripts/branch_help.clone_envs) into
    stay0 .. stay{R-1}   restore and continue the pair (no recruitment allowed later)
    stay0b               (--audit) a second restore of the pair on the same random stream as stay0
    rec0 .. rec{R-1}     restore and recruit robot 3 (staged 3 m behind the object, joint trio planning)
src itself continues uninterrupted, so src vs stay0 is "uninterrupted vs restore-and-stay".

--lane-rng 1: the planner's in-episode draws (re-plan timer) come from a per-env counter-based stream keyed by
task x salt (mdp._urand). stay0, stay0b and rec0 keep src's stream (salt 0); repeat r uses salt r for both stay_r and
rec_r, so actions share disturbances within a repeat. --lane-rng 0 is the v1 behaviour (global torch RNG).
--branch-order rev and --shuffle-lanes S test order / batch-lane effects.

Logged per lane (relative to the task's src lane): obs difference right after the copy, first-step action
difference, object / robot / yaw drift at 1 step, 0.1, 1, 5 and 10 s after t2, first time the object position
differs by > 1e-5 m, planner contact-assignment mismatch within 1 s. Films (quadcoop/branch_film.py): matched
side-by-side clips for --film-pairs (default src:stay0, stay0:stay1, stay0:rec0), outcome flips first.

    python iros27/scripts/tree23.py --seed 9001 --masses 20,80 --repeats 2 --audit 1 --lane-rng 1 --prefix qc-p02-...
Output: logs/evals/<prefix>/ (episodes.csv, trace_<mass>kg.npz, summary.md, videos/).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

SCENARIOS = (("A_straight", 3.0, 0.0, 0.0), ("B_left", 3.0, 60.0, 30.0), ("C_backright", 3.0, -135.0, -60.0),
             ("D_far_turn", 5.0, 0.0, 90.0))
TEN = "cube,long,sphere,cylinder,arch,dumbbell,t_shape,l_shape,u_channel,plus"
BLIND = ("t", "d", "e_deg", "d0", "speed", "yawrate", "prog_rate", "force", "stall_s", "on1", "on2")
AWARE = ("mass", "strength", "need_more")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkpoint", default="logs/keep/marl2/turn_debug/model_15000.pt")
    ap.add_argument("--objects", default=TEN)
    ap.add_argument("--masses", default="20,40,60,80,100")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--seed", type=int, default=1001)
    ap.add_argument("--horizon", type=float, default=80.0)
    ap.add_argument("--t1", type=float, default=8.0, help="first decision (s): add robot 2?")
    ap.add_argument("--t2", type=float, default=20.0, help="second decision (s): add the next robot?")
    ap.add_argument("--stage-dist", type=float, default=3.0)
    ap.add_argument("--push-force", type=float, default=160.0)
    ap.add_argument("--slow-min-s", type=float, default=1.0)
    ap.add_argument("--join", choices=("executor", "approach"), default="approach",
                    help="robot 2 joining: the learned executor at once, or the scripted controller walks it to its planned "
                         "contact and hands it to the executor once it is on it")
    ap.add_argument("--repick-s", type=float, default=2.0, help="robot 1 alone: re-pick its contact this often (s)")
    ap.add_argument("--prefix", default="kchain")
    ap.add_argument("--device", default=None)
    ap.add_argument("--scenarios", default="", help="subset of goal scenarios (names); default all four")
    ap.add_argument("--repeats", type=int, default=2, help="R restored copies per action")
    ap.add_argument("--audit", type=int, default=1, help="1 = add stay0b (second restore on the same stream)")
    ap.add_argument("--lane-rng", type=int, default=1, help="1 = per-env planner random streams (mdp._urand)")
    ap.add_argument("--branch-order", choices=("fwd", "rev"), default="fwd")
    ap.add_argument("--shuffle-lanes", type=int, default=-1, help=">= 0: permute batch lanes with this seed")
    ap.add_argument("--film", type=int, default=1)
    ap.add_argument("--film-pairs", default="src:stay0,stay0:stay1,stay0:rec0")
    ap.add_argument("--film-max", type=int, default=4, help="films per pair and mass")
    ap.add_argument("--walker-noise", type=int, default=1, help="1 (v1): the frozen walkers' training observation noise stays "
                    "on (make_walker_env_cfg without play); 0: off, as in walker play mode")
    ap.add_argument("--nconmax", type=int, default=0, help="contacts per world for the shared pool (0: simulator default, 48; overflow drops contacts silently)")
    ap.add_argument("--film-size", default="960x720")
    ap.add_argument("--film-stride", type=int, default=2)
    a = ap.parse_args()
    assert a.t2 > a.t1 > 0
    R = a.repeats
    COPIES = ([f"stay{r}" for r in range(R)] + (["stay0b"] if a.audit else []) + [f"rec{r}" for r in range(R)]
              + (["rec0b"] if a.audit else []))
    ARMS = ["src"] + COPIES
    SALT = {"src": 0, "stay0b": 0, "rec0b": 0, **{f"stay{r}": r for r in range(R)}, **{f"rec{r}": r for r in range(R)}}
    ROBOTS_OF = {arm: (3 if arm.startswith("rec") else 2) for arm in ARMS}

    os.environ["QUADCOOP_HELPER"] = "1"
    from train_coop2 import resolve_models, set_env

    set_env(resolve_models("b", "anymal3"))
    import numpy as np
    import torch
    from tensordict import TensorDict

    import quadcoop  # noqa: F401
    from mjlab.envs import ManagerBasedRlEnv
    from mjlab.utils.lab_api.math import quat_from_euler_xyz

    from branch_help import ContactMonitor, clone_envs
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from termination import success_step
    from quadcoop import falls
    from quadcoop.contact_control import IDLE_ACTION, ContactController, to_action
    from quadcoop.coop2 import mdp as cm
    from quadcoop.coop2.env_cfg import SPECS, make_coop2_env_cfg
    from quadcoop.coop2.marl import actor_groups, actor_state, make_model
    from quadcoop.coop2.mdp import AGENTS, PLAN
    from quadcoop.stage1.mdp import wrap, yaw_of
    from quadcoop.stage1b import mdp as hb
    from quadcoop.stage1b.shapes import NOMINAL_MASS
    from quadcoop.stage2 import mdp as m2
    from quadcoop.stage2.shapes import OBJ_NAMES2, SHAPE_NAMES2, SHAPES2

    assert len(AGENTS) == 3, AGENTS
    H = AGENTS[2]
    device = a.device or ("cuda:0" if torch.cuda.is_available() else "cpu")
    ck = torch.load(a.checkpoint, map_location="cpu", weights_only=False)
    ck_cfg = ck.get("cfg", {})
    objects = [o.strip() for o in a.objects.split(",")]
    masses = [float(x) for x in a.masses.split(",")]
    out = ROOT / "logs" / "evals" / a.prefix
    out.mkdir(parents=True, exist_ok=True)

    full = [(o, s, r) for o in objects for s in range(len(SCENARIOS)) for r in range(a.reps)]
    rng = random.Random(f"{a.seed}-coop2")
    jit_f = [[rng.uniform(-10, 10) for _ in range(2)] for _ in full]
    gap_f = [[rng.uniform(0.3, 0.6) for _ in range(2)] for _ in full]
    hrng = random.Random(f"{a.seed}-helper")
    jit_hf = [hrng.uniform(-10, 10) for _ in full]
    want_sc = {x.strip() for x in a.scenarios.split(",") if x.strip()}
    keep_i = [i for i, (o, s, r) in enumerate(full) if not want_sc or SCENARIOS[s][0] in want_sc]
    base_cases = [full[i] for i in keep_i]
    jit_b, gap_b, jit_h = [jit_f[i] for i in keep_i], [gap_f[i] for i in keep_i], [jit_hf[i] for i in keep_i]
    cases = [(arm, o, s, r, k) for arm in ARMS for k, (o, s, r) in enumerate(base_cases)]
    if a.shuffle_lanes >= 0:
        random.Random(a.shuffle_lanes).shuffle(cases)
    n = len(cases)
    print(f"K-chain: {len(base_cases)} tasks x {len(ARMS)} twins = {n} envs per mass; masses {masses}; "
          f"decisions at {a.t1:g} s and {a.t2:g} s", flush=True)
    rows = []
    t_start = time.time()
    rs = ck_cfg.get("reselect_s", (3.0, 6.0))

    for mass in masses:
        cfg = make_coop2_env_cfg(
            "b", play=True, helper=True, partner_map=bool(ck_cfg.get("partner_map", False)),
            reward_set=ck_cfg.get("reward_set", "r7"), contacts=True, tol_levels=tuple(tuple(x) for x in ck_cfg.get("tol_levels", ())),
            drift_dist=float(ck_cfg.get("drift_dist", 0.35)), drift_heading_deg=float(ck_cfg.get("drift_heading_deg", 45.0)),
            reselect_s=(float(rs[0]), float(rs[-1])), guide=bool(ck_cfg.get("guide", False)),
            off_contact=ck_cfg.get("off_contact", "soft") if ck_cfg.get("guide") else "soft", push_sensors=True,
            push_cmd=bool(ck_cfg.get("push_cmd", False)), wrench=True, walk_cost=float(ck_cfg.get("walk_cost", 0.3)),
            reselect_min_dist=float(ck_cfg.get("reselect_min_dist", 0.15)), expert=True,
            exec_v2=bool(ck_cfg.get("exec_v2", False)), effort=bool(ck_cfg.get("effort", False)),
            contact_sense=bool(ck_cfg.get("contact_sense", False)))
        cfg.scene.num_envs = n
        cfg.episode_length_s = 1e5
        cfg.terminations = {}
        if a.nconmax:
            cfg.sim.nconmax = a.nconmax
        if not a.walker_noise:
            for k_, grp_ in cfg.observations.items():
                if k_.startswith("walker_"):
                    grp_.enable_corruption = False
        cfg.commands["goal"].robot_push_force = a.push_force
        cfg.commands["goal"].lane_rng = bool(a.lane_rng)
        alpha = 0.5 * math.log(mass / NOMINAL_MASS)
        for name in OBJ_NAMES2:
            cfg.events[f"{name}_mass"].params["alpha_range"] = (alpha, alpha)
        torch.manual_seed(a.seed)
        base = ManagerBasedRlEnv(cfg=cfg, device=device)
        g = base.command_manager.get_term("goal")
        dev = base.device
        ids = torch.arange(n, device=dev)
        for k in range(len(SHAPES2)):
            m2.apply_geometry(base, ids, k, torch.ones(n, 3, device=dev))
        arm_of = [c[0] for c in cases]
        # lanes of each arm in task order (k), so position i of every arm is the same task even with --shuffle-lanes
        idx_of = {tw: torch.tensor(sorted((j for j, c in enumerate(cases) if c[0] == tw), key=lambda j: cases[j][4]),
                                   device=dev) for tw in ARMS}
        g.c_cap_mult[:] = 1.0

        obj_idx = torch.tensor([SHAPE_NAMES2.index(o) for _, o, _, _, _ in cases], device=dev)
        dist = torch.tensor([SCENARIOS[s][1] for _, _, s, _, _ in cases], device=dev)
        gdir = torch.deg2rad(torch.tensor([SCENARIOS[s][2] for _, _, s, _, _ in cases], device=dev))
        turn = torch.deg2rad(torch.tensor([SCENARIOS[s][3] for _, _, s, _, _ in cases], device=dev))
        sym = g.sym[obj_idx]
        capy = torch.where(sym > 0, (math.pi / sym.clamp(min=1)) * g.cfg.max_yaw_frac_of_symmetry, torch.zeros_like(sym))
        turn = torch.sign(turn) * torch.minimum(turn.abs(), capy)
        jit = torch.tensor([jit_b[k] for *_, k in cases], device=dev)
        gap = torch.tensor([gap_b[k] for *_, k in cases], device=dev)
        jh = torch.tensor([jit_h[k] for *_, k in cases], device=dev)
        bearings = [math.pi + torch.deg2rad(sgn * 35.0 + jit[:, i]) for i, sgn in enumerate((-1.0, 1.0))]
        bearings.append(math.pi + torch.deg2rad(jh))
        z = torch.zeros(n, device=dev)
        T_ = torch.ones(n, dtype=torch.bool, device=dev)
        F_ = torch.zeros(n, dtype=torch.bool, device=dev)
        sc = {"shape": obj_idx, "obj_xy_rel": torch.zeros(n, 2, device=dev), "obj_heading": z.clone(),
              "goal_xy_rel": dist.unsqueeze(-1) * torch.stack([torch.cos(gdir), torch.sin(gdir)], -1),
              "goal_yaw": wrap(turn), "bearings": bearings, "gaps": [gap[:, 0], gap[:, 1], torch.full((n,), 1.2, device=dev)],
              "yaw_noise": [z, z, z], "park": [F_, T_, T_],
              "contact_rule": torch.full((n,), 4, dtype=torch.long, device=dev),
              "contact_idx": torch.full((n, 2), -1, dtype=torch.long, device=dev),
              "start_behind": torch.ones(n, dtype=torch.bool, device=dev)}
        g.scenario = lambda env_ids: {k: ([x[env_ids] for x in v] if isinstance(v, list) else v[env_ids])
                                      for k, v in sc.items()}
        obs, _ = base.reset()
        g.scenario = None
        g.cfg.expert_first_only = False
        g.cfg.slow_min_s = a.slow_min_s
        g.c_in_group[:, 1] = False  # robot 2 parked: robot 1 pushes without waiting for it
        task_of = torch.tensor([c[4] for c in cases], device=dev)
        g.c_rng_key[:] = task_of * 1000
        g.c_rng_ctr[:] = 0
        lane_src = {c[4]: j for j, c in enumerate(cases) if c[0] == "src"}
        src_of = torch.tensor([lane_src[c[4]] for c in cases], device=dev)
        TR = {}
        obs = TensorDict({k: v for k, v in obs.items() if not k.startswith("walker_")}, batch_size=[n])
        actors = {}
        for ag in PLAN:
            m_ = make_model(obs, actor_groups(ag, "b"), 3, (256, 128, 64), "b", True).to(dev)
            m_.load_state_dict(actor_state(ck["actors"], ag))
            actors[ag] = m_.eval()
        robots = [base.scene[ag] for ag in AGENTS]
        hr = robots[2]
        ctrl = ContactController(n, dev, reach=SPECS[H].half_length)
        ctrl1 = ContactController(n, dev, reach=SPECS[AGENTS[0]].half_length)  # robot 1 while alone
        ctrl2 = ContactController(n, dev, reach=SPECS[AGENTS[1]].half_length)  # robot 2 approaching (--join approach)
        idle = torch.tensor(IDLE_ACTION, device=dev)
        radius = g.radius_env[ids, obj_idx]

        # every per-env quantity of this script lives in S, so a branch copies it with the simulator state
        nanv = lambda: torch.full((n,), float("nan"), device=dev)  # noqa: E731
        zf = lambda: torch.zeros(n, device=dev)  # noqa: E731
        zb = lambda: torch.zeros(n, dtype=torch.bool, device=dev)  # noqa: E731
        S = {"done": zb(), "hold": zf(), "t_succ": nanv(), "fell0": zb(), "fell1": zb(), "fell2": zb(),
             "pres1": zb(), "pres2": zb(), "joint_on": zb(), "h_on": zb(), "h_has": zb(),
             "h_p": torch.zeros(n, 2, device=dev), "h_n": torch.zeros(n, 2, device=dev), "h_pre": torch.zeros(n, 2, device=dev),
             "h_idx": torch.full((n,), -1, dtype=torch.long, device=dev), "h_arr": nanv(),
             "s_p": torch.zeros(n, 2, device=dev), "s_n": torch.zeros(n, 2, device=dev), "s_pre": torch.zeros(n, 2, device=dev),
             "s_idx": torch.full((n,), -1, dtype=torch.long, device=dev), "s_has": zb(), "s_next": zf(), "j2": zb(),
             "tf0": nanv(), "tf1": nanv(), "tf2": nanv(), "t_add2": nanv(), "t_add3": nanv(),
             "touch_t": zf(), "live_t": zf(), "robot_s": zf(), "last_d": g.errors()[0].clone(), "last_e": zf(),
             "ema_v": zf(), "ema_w": zf(), "ema_p": zf(), "ema_f": zf(), "best_d": g.errors()[0].clone(), "stall": zf(),
             "prev_xy": g.box_pos()[:, :2].clone(), "prev_yaw": g.contact_frame_yaw().clone(), "prev_d": g.errors()[0].clone()}
        d0 = g.errors()[0].clone()
        how = [""] * n
        feats = {1: None, 2: None}

        def snapshot():
            d_, e_ = g.errors()
            e_ = torch.where(g.symmetry() > 0, e_, torch.zeros_like(e_))
            return {"t": torch.full((n,), t, device=dev), "d": d_.clone(), "e_deg": torch.rad2deg(e_.abs()),
                    "d0": d0.clone(), "speed": S["ema_v"].clone(), "yawrate": S["ema_w"].clone(),
                    "prog_rate": S["ema_p"].clone(), "force": S["ema_f"].clone(), "stall_s": S["stall"].clone(),
                    "on1": torch.where(S["pres1"], g.on_contact(0), ctrl1.pushing).float(), "on2": (g.on_contact(1) & S["pres1"]).float(),
                    "mass": torch.full((n,), mass, device=dev), "strength": g.current_strength().clamp(max=1e3),
                    "need_more": g.c_need_more.float().clone(), "done": S["done"].clone()}

        def branch(src_arm, dst_arms):
            src = idx_of[src_arm]
            cnt = 0
            for tw in dst_arms:
                dst = idx_of[tw]
                cnt = clone_envs(base, obs, src, dst)
                for v in S.values():
                    v[dst] = v[src]
                for fd in feats.values():
                    if fd is not None:
                        for v in fd.values():
                            v[dst] = v[src]
                for jj, kk in zip(dst.tolist(), src.tolist()):
                    how[jj] = how[kk]
                for cc in (ctrl, ctrl1, ctrl2):
                    for v in vars(cc).values():
                        if torch.is_tensor(v) and v.ndim >= 1 and v.shape[0] == n:
                            v[dst] = v[src]
            return cnt

        def stage(robot, e_, others):
            """Put robot at the staging point behind the object, on the side away from the robots in `others`."""
            bp = g.box_pos()[e_, :2]
            u = g.goal_xy[e_] - bp
            u = u / torch.linalg.norm(u, dim=-1, keepdim=True).clamp(min=1e-6)
            lat = torch.stack([-u[:, 1], u[:, 0]], -1)
            cen = sum(robots[k].data.root_link_pos_w[e_, :2] for k in others) / len(others) - bp
            side = torch.where((cen * lat).sum(-1) >= 0, -1.0, 1.0).unsqueeze(-1)
            pos = bp - a.stage_dist * u + 0.8 * side * lat
            yw = torch.atan2(bp[:, 1] - pos[:, 1], bp[:, 0] - pos[:, 0])
            st = torch.zeros(len(e_), 13, device=dev)
            st[:, :2] = pos
            st[:, 2] = robot.data.root_link_pos_w[e_, 2]
            zz = torch.zeros(len(e_), device=dev)
            st[:, 3:7] = quat_from_euler_xyz(zz, zz, yw)
            robot.write_root_state_to_sim(st, e_)

        def add_robot2(arm):
            e_ = idx_of[arm][~S["done"][idx_of[arm]]]
            if len(e_) == 0:
                return 0
            stage(robots[1], e_, [0])
            S["pres1"][e_] = True
            S["t_add2"][e_] = t
            g.c_in_group[e_, 1] = True
            g._reselect_expert(e_)
            if a.join == "approach":
                S["j2"][e_] = True
                ctrl2.reset(torch.zeros(n, dtype=torch.bool, device=dev).index_fill_(0, e_, True))
            return len(e_)

        def contact_scores(e_, p, nn):
            yaw = g.contact_frame_yaw()[e_]
            cs, sn = torch.cos(yaw), torch.sin(yaw)
            vw = g.c_vdes[e_]
            v_o = torch.stack([cs * vw[:, 0] + sn * vw[:, 1], -sn * vw[:, 0] + cs * vw[:, 1]], -1)
            wz, cg = g.c_wdes[e_], g.c_cg[e_]
            vn = torch.linalg.norm(v_o, dim=-1, keepdim=True)
            u = v_o / vn.clamp(min=1e-6)
            f = -nn
            along = (f * u.unsqueeze(1)).sum(-1) * (vn > 1e-3).float()
            r = p - g.c_cof[e_].unsqueeze(1)
            tau = (r[..., 0] * f[..., 1] - r[..., 1] * f[..., 0]) / cg.unsqueeze(-1)
            tfrac = ((cg * wz).abs() / ((cg * wz).abs() + vn.squeeze(-1)).clamp(min=1e-6)).unsqueeze(-1)
            return along + tfrac * torch.sign(wz).unsqueeze(-1) * tau - 0.3 * (1.0 - tfrac) * tau.abs(), along > -0.2

        def solo_pick(e_):
            """Robot 1 alone: the best single contact under the direct score (never against the wanted motion)."""
            if len(e_) == 0:
                return
            p, nn, pre, _, valid, _ = g._contact_geom(e_, g.shape[e_])
            sc_, ok_ = contact_scores(e_, p, nn)
            sc_ = torch.where(ok_ & valid, sc_, torch.full_like(sc_, -1e9))
            best, j = sc_.max(-1)
            has = best > -1e8
            ar = torch.arange(len(e_), device=dev)
            changed = has & (j != S["s_idx"][e_])
            S["s_idx"][e_] = torch.where(has, j, S["s_idx"][e_])
            for key, src_ in (("s_p", p), ("s_n", nn), ("s_pre", pre)):
                S[key][e_] = torch.where(has.unsqueeze(-1), src_[ar, j], S[key][e_])
            S["s_has"][e_] = has | S["s_has"][e_]
            if bool(changed.any()):
                ctrl1.reset(torch.zeros(n, dtype=torch.bool, device=dev).index_fill_(0, e_[changed], True))

        def joint_decide(e_):
            """helper_branch.joint_decide (summed per-contact score): all three robots' contacts together."""
            if len(e_) == 0:
                return
            c_ = g.cfg
            prop = g._propose_expert(e_)
            p, nn, pre, use, cur = prop["p"], prop["nn"], prop["pre"], prop["use"], prop["cur"]
            m_, K = p.shape[0], p.shape[1]
            ar = torch.arange(m_, device=dev)
            _, _, _, _, valid, sep = g._contact_geom(e_, g.shape[e_])
            sc_, ok_ = contact_scores(e_, p, nn)
            ok_ = ok_ & valid
            t1_, t2_ = prop["t_route"]
            yw = g.contact_frame_yaw()[e_]
            cs, sn = torch.cos(yw), torch.sin(yw)
            pw = g.box_pos()[e_, :2].unsqueeze(1) + torch.stack([cs.unsqueeze(1) * pre[..., 0] - sn.unsqueeze(1) * pre[..., 1],
                                                                  sn.unsqueeze(1) * pre[..., 0] + cs.unsqueeze(1) * pre[..., 1]], -1)
            th = 1.3 * torch.linalg.norm(pw - hr.data.root_link_pos_w[e_, :2].unsqueeze(1), dim=-1) / c_.walk_speed
            on = prop["on"]
            kk = torch.arange(K, device=dev)
            stop1 = ((kk.unsqueeze(0) != cur[:, :1]) & on[:, :1]).float()
            stop2 = ((kk.unsqueeze(0) != cur[:, 1:2]) & on[:, 1:2]).float()
            A3 = lambda x: x[:, :, None, None] + x[:, None, :, None] + x[:, None, None, :]  # noqa: E731
            Tm = (A3(sc_) - c_.time_weight * torch.maximum(torch.maximum(t1_[:, :, None, None], t2_[:, None, :, None]),
                                                           th[:, None, None, :])
                  - c_.stop_weight * (stop1[:, :, None, None] + stop2[:, None, :, None]))
            feas = (use[:, :, :, None] & sep[:, :, None, :] & sep[:, None, :, :]
                    & ok_[:, :, None, None] & ok_[:, None, :, None] & ok_[:, None, None, :])
            feas &= (kk[:, None, None] != kk[None, None, :]).unsqueeze(0) & (kk[None, :, None] != kk[None, None, :]).unsqueeze(0)
            Tm = torch.where(feas, Tm, torch.full_like(Tm, -1e9))
            best, flat = Tm.view(m_, -1).max(-1)
            has = best > -1e8
            ia, ib, ic = flat // (K * K), (flat // K) % K, flat % K
            new = torch.where(has.unsqueeze(-1), torch.stack([ia, ib], -1), cur)
            g.c_need_more[e_] = prop["need_more"]
            g.apply_assignment(e_, new, p, nn, pre, prop["t_route"])
            changed = has & (ic != S["h_idx"][e_])
            S["h_idx"][e_] = torch.where(has, ic, S["h_idx"][e_])
            for key, src_ in (("h_p", p), ("h_n", nn), ("h_pre", pre)):
                S[key][e_] = torch.where(has.unsqueeze(-1), src_[ar, ic], S[key][e_])
            S["h_has"][e_] = has | S["h_has"][e_]
            if bool(changed.any()):
                ctrl.reset(torch.zeros(n, dtype=torch.bool, device=dev).index_fill_(0, e_[changed], True))

        def add_robot3(arm):
            e_ = idx_of[arm][~S["done"][idx_of[arm]]]
            if len(e_) == 0:
                return 0
            stage(hr, e_, [0, 1])
            S["joint_on"][e_] = True
            joint_decide(e_)
            go = torch.zeros(n, dtype=torch.bool, device=dev).index_fill_(0, e_, True) & S["h_has"]
            S["h_on"] |= go
            S["pres2"] |= go
            S["t_add3"] = torch.where(go, torch.full_like(S["t_add3"], t), S["t_add3"])
            ctrl.reset(go)
            return int(go.sum())

        class Coord:
            def __call__(self, g_, ids_):
                jm = S["joint_on"][ids_]
                joint_decide(ids_[jm])
                if bool((~jm).any()):
                    g_._reselect_expert(ids_[~jm])
        g.coordinator = Coord()

        dt = base.step_dt
        MIL = {"1step": 1, "0p1s": max(1, round(0.1 / dt)), "1s": round(1.0 / dt), "5s": round(5.0 / dt),
               "10s": round(10.0 / dt)}
        film = None
        if a.film:
            import types

            from quadcoop import branch_film as bf

            bf.LABEL.update({"src": "pair, uninterrupted source", "stay0": "pair, restored copy (src stream)",
                             "stay0b": "pair, 2nd restored copy (src stream)", "rec0": "trio, robot 3 called at t2",
                             "rec0b": "trio, 2nd restored copy (src stream)",
                             **{f"stay{r}": f"pair, restored copy (repeat {r})" for r in range(1, R)},
                             **{f"rec{r}": f"trio, robot 3 at t2 (repeat {r})" for r in range(1, R)}})
            dummy = types.SimpleNamespace(data=types.SimpleNamespace(root_link_pos_w=torch.zeros(n, 3, device=dev)))
            fpairs = [tuple(x.split(":")) for x in a.film_pairs.split(",") if x.strip()]
            fpairs = [p_ for p_ in fpairs if p_[0] in ARMS and p_[1] in ARMS]
            fw, fh = (int(x) for x in a.film_size.lower().split("x"))
            film = bf.BranchFilm(base, g, robots + [dummy], cases, fpairs, a.film_stride, out / "videos", a.film_max,
                                 (fw, fh), t_from=a.t2 - 2.0)
        steps = int(a.horizon / dt)
        n1, n2 = int(round(a.t1 / dt)), int(round(a.t2 / dt))
        pt, yt = 0.10, math.radians(6.0)
        ph = torch.zeros(n, dtype=torch.bool, device=dev)
        t0 = time.time()
        t = 0.0
        cmon = ContactMonitor(base)
        with torch.no_grad():
            for i in range(steps):
                t = i * dt
                if i == n1:
                    feats[1] = snapshot()
                    # determinism probe (no restore involved): until t1 every lane of a task ran the same task from the
                    # same reset under the same solo controller, so on deterministic physics they are bitwise equal here
                    org = base.scene.env_origins[:, :2]  # lanes sit on a world grid: compare env-local positions
                    bp1 = g.box_pos()[:, :2] - org
                    rp1 = robots[0].data.root_link_pos_w[:, :2] - org
                    TR["t1_obj_dev"] = torch.linalg.norm(bp1 - bp1[src_of], dim=-1)
                    TR["t1_rob_dev"] = torch.linalg.norm(rp1 - rp1[src_of], dim=-1)
                    print(f"  [{mass:g} kg] determinism at t1 (same task, no restore): object differs from its src lane "
                          f"in {int((TR['t1_obj_dev'] > 0).sum())}/{n} lanes, max {float(TR['t1_obj_dev'].max()):.3g} m", flush=True)
                    na = add_robot2("src")
                    print(f"  [{mass:g} kg] t1 {t:.1f} s: {int(feats[1]['done'][idx_of['src']].sum())}/{len(base_cases)} "
                          f"ended; robot 2 added in {na}", flush=True)
                if i == n2:
                    feats[2] = snapshot()
                    c_ = branch("src", COPIES if a.branch_order == "fwd" else COPIES[::-1])
                    for arm in COPIES:
                        g.c_rng_key[idx_of[arm]] = task_of[idx_of[arm]] * 1000 + SALT[arm]
                    od0 = torch.zeros(n, device=dev)
                    for kk in obs.keys():
                        v_ = obs[kk].float()
                        od0 = torch.maximum(od0, (v_ - v_[src_of]).abs().flatten(1).max(1).values)
                    TR["obs_dev0"] = od0
                    TR["t_div"] = torch.full((n,), float("nan"), device=dev)
                    TR["assign_mm_1s"] = torch.zeros(n, dtype=torch.bool, device=dev)
                    TR["obj_trace"] = []
                    nc = sum(add_robot3(arm) for arm in COPIES if arm.startswith("rec"))
                    print(f"  [{mass:g} kg] t2 {t:.1f} s ({c_} tensors per copy): {len(COPIES)} copies of src, "
                          f"robot 3 activated in {nc}; max obs diff of stay copies "
                          f"{float(max(od0[idx_of[x]].max() for x in COPIES if x.startswith('stay'))):.3g}", flush=True)
                live = ~S["done"]
                act = torch.cat([actors[ag](obs) for ag in PLAN], -1)
                act[:, 3:6] = torch.where(S["pres1"].unsqueeze(-1), act[:, 3:6], idle.expand(n, 3))  # parked: stand
                _, e = g.errors()
                e = torch.where(g.symmetry() > 0, e, torch.zeros_like(e))
                alone = ~S["pres1"] & live
                due = alone & (t >= S["s_next"])
                if bool(due.any()):
                    solo_pick(due.nonzero().flatten())
                    S["s_next"] = torch.where(due, torch.full_like(S["s_next"], t + a.repick_s), S["s_next"])
                act1 = alone & S["s_has"]
                tw1, _ = ctrl1(robots[0].data.root_link_pos_w[:, :2], yaw_of(robots[0].data.root_link_quat_w),
                               g.box_pos()[:, :2], g.contact_frame_yaw(), radius, S["s_p"], S["s_n"], g.c_cof, g.goal_xy, e,
                               pre_obj=S["s_pre"], partner_pos=robots[1].data.root_link_pos_w[:, :2], active=act1)
                act[:, 0:3] = torch.where(act1.unsqueeze(-1), to_action(tw1), act[:, 0:3])
                if a.join == "approach":
                    S["j2"] &= ~g.on_contact(1) & live  # on its contact: the executor takes over
                    tw2, _ = ctrl2(robots[1].data.root_link_pos_w[:, :2], yaw_of(robots[1].data.root_link_quat_w),
                                   g.box_pos()[:, :2], g.contact_frame_yaw(), radius, g.c_pobj[:, 1], g.c_nobj[:, 1], g.c_cof,
                                   g.goal_xy, e, pre_obj=g.c_preobj[:, 1], partner_pos=robots[0].data.root_link_pos_w[:, :2],
                                   active=S["j2"])
                    act[:, 3:6] = torch.where(S["j2"].unsqueeze(-1), to_action(tw2), act[:, 3:6])
                mates = torch.stack([robots[k].data.root_link_pos_w[:, :2] for k in range(2)], 1)
                hp = hr.data.root_link_pos_w[:, :2]
                near = mates[torch.arange(n, device=dev), torch.linalg.norm(mates - hp.unsqueeze(1), dim=-1).argmin(-1)]
                act_h = S["h_on"] & S["h_has"] & live
                tw_, ph = ctrl(hp, yaw_of(hr.data.root_link_quat_w), g.box_pos()[:, :2], g.contact_frame_yaw(), radius,
                               S["h_p"], S["h_n"], g.c_cof, g.goal_xy, e, pre_obj=S["h_pre"], partner_pos=near, active=act_h)
                a_h = torch.where(act_h.unsqueeze(-1), to_action(tw_), idle.expand(n, 3))
                full_act = torch.cat([act, a_h], -1)
                o_, _, _, _, _ = base.step(full_act)
                cmon(i)
                obs = TensorDict({kk: v for kk, v in o_.items() if not kk.startswith("walker_")}, batch_size=[n])
                t = (i + 1) * dt
                pres = [torch.ones(n, dtype=torch.bool, device=dev), S["pres1"], S["pres2"]]
                f_any = torch.zeros(n, dtype=torch.bool, device=dev)
                for k, ag in enumerate(AGENTS):
                    f_ = falls.fallen(base, asset_name=ag, nominal_height=SPECS[ag].nominal_height) & pres[k] & live
                    S[f"fell{k}"] |= f_
                    S[f"tf{k}"] = torch.where(f_ & torch.isnan(S[f"tf{k}"]), torch.full_like(S[f"tf{k}"], t), S[f"tf{k}"])
                    f_any |= f_
                tip = hb.box_tipped(base) & live & ~f_any
                lost = cm.box_lost(base) & live & ~f_any & ~tip
                d, e2 = g.errors()
                ok, S["hold"], succ = success_step(S["hold"], live, f_any, tip, lost, d, e2, dt, pt, yt, 1.0)
                S["last_d"] = torch.where(ok, d, S["last_d"])
                S["last_e"] = torch.where(ok, e2.abs(), S["last_e"])
                S["t_succ"] = torch.where(succ, torch.full_like(S["t_succ"], t), S["t_succ"])
                # observable motion statistics (2 s EMAs): object speed, yaw rate, progress rate, robots' contact force
                xy, yw_ = g.box_pos()[:, :2], g.contact_frame_yaw()
                al = dt / 2.0
                S["ema_v"] += al * (torch.linalg.norm(xy - S["prev_xy"], dim=-1) / dt - S["ema_v"])
                S["ema_w"] += al * (wrap(yw_ - S["prev_yaw"]).abs() / dt - S["ema_w"])
                S["ema_p"] += al * ((S["prev_d"] - d) / dt - S["ema_p"])
                fsum = sum(torch.linalg.norm(cm.object_force_from(base, ag), dim=-1) * pres[k].float()
                           for k, ag in enumerate(AGENTS))
                S["ema_f"] += al * (fsum - S["ema_f"])
                S["prev_xy"], S["prev_yaw"], S["prev_d"] = xy.clone(), yw_.clone(), d.clone()
                better = d < S["best_d"] - 0.05
                S["best_d"] = torch.where(better, d, S["best_d"])
                S["stall"] = torch.where(better, torch.zeros_like(S["stall"]), S["stall"] + dt)
                pushing_h = ph & act_h & ok
                S["h_arr"] = torch.where(pushing_h & torch.isnan(S["h_arr"]), torch.full_like(S["h_arr"], t), S["h_arr"])
                S["touch_t"] += (cm.robots_touching(base) > 0).float() * ok.float() * dt
                S["live_t"] += ok.float() * dt
                S["robot_s"] += ok.float() * dt * sum(p_.float() for p_ in pres)
                for j in f_any.nonzero().flatten().tolist():
                    how[j] = "fell_" + "+".join(ag for k, ag in enumerate(AGENTS) if bool(S[f"fell{k}"][j]))
                for j in tip.nonzero().flatten().tolist():
                    how[j] = "tipped"
                for j in lost.nonzero().flatten().tolist():
                    how[j] = "lost"
                for j in succ.nonzero().flatten().tolist():
                    how[j] = "success"
                S["done"] |= f_any | tip | lost | succ
                if n2 <= i < n2 + MIL["10s"]:
                    off = i - n2 + 1
                    bp_ = g.box_pos()[:, :2]
                    od = torch.linalg.norm(bp_ - bp_[src_of], dim=-1)
                    yd = wrap(g.contact_frame_yaw() - g.contact_frame_yaw()[src_of]).abs()
                    rd = torch.stack([torch.linalg.norm(robots[q].data.root_link_pos_w[:, :2]
                                                        - robots[q].data.root_link_pos_w[src_of, :2], dim=-1)
                                      for q in range(2)], -1).max(-1).values
                    if off == 1:
                        TR["act_dev1"] = (full_act - full_act[src_of]).abs().max(-1).values
                    for nm, st_ in MIL.items():
                        if off == st_:
                            TR[f"obj_dev_{nm}"], TR[f"yaw_dev_{nm}"], TR[f"rob_dev_{nm}"] = od, yd, rd
                    TR["t_div"] = torch.where((od > 1e-5) & torch.isnan(TR["t_div"]), torch.full_like(od, off * dt), TR["t_div"])
                    if off <= MIL["1s"]:
                        TR["assign_mm_1s"] |= (g.c_idx != g.c_idx[src_of]).any(-1)
                        TR["obj_trace"].append(od.cpu().numpy().astype(np.float32))
                if film is not None and (i + 1) % a.film_stride == 0 and t >= a.t2 - 2.0 - 1e-6:
                    try:
                        z0 = torch.zeros(n, device=dev)
                        zb0 = torch.zeros(n, dtype=torch.bool, device=dev)
                        Sf = {"h_p0": S["h_p"], "h_n0": S["h_n"], "h_has0": S["h_has"] & S["h_on"], "h_idx0": S["h_idx"],
                              "h_p1": torch.zeros_like(S["h_p"]), "h_n1": torch.zeros_like(S["h_n"]), "h_has1": zb0,
                              "h_idx1": torch.full_like(S["h_idx"], -1), "sw2": z0, "sw3": z0, "nh": S["h_on"].float(),
                              "wd": zb0, "fell0": S["fell0"], "fell1": S["fell1"], "fell2": S["fell2"], "fell3": zb0}
                        pres4 = [torch.ones(n, dtype=torch.bool, device=dev), S["pres1"], S["pres2"], zb0]
                        prs4 = [torch.where(S["pres1"], g.on_contact(0), ctrl1.pushing), g.on_contact(1) & S["pres1"],
                                ph & S["h_on"], zb0]
                        frc4 = [torch.linalg.norm(cm.object_force_from(base, ag), dim=-1) for ag in AGENTS] + [z0]
                        film.record(t, Sf, pres4, prs4, frc4, cm.robots_touching(base))
                    except Exception as ex:  # noqa: BLE001  (films never cost the episode data)
                        print(f"  [film] recording off: {ex}", flush=True)
                        film = None
                if i % 1000 == 0:
                    print(f"  [{mass:g} kg] step {i}/{steps}: live {int((~S['done']).sum())}/{n} ({time.time() - t0:.0f} s)",
                          flush=True)
                if i > n2 and bool(S["done"].all()):
                    break
        if feats[2] is None:
            feats[2] = snapshot()
        cms = {**cmon.summary(), "mass": mass, "per_arm_contacts_mean": {
            tw: round(float(cmon.per[idx_of[tw]].mean()) / max(cmon.samples, 1), 2) for tw in ARMS},
            "per_arm_njmax_frac": {tw: round(float(cmon.hits[idx_of[tw]].mean()) / max(cmon.samples, 1), 4) for tw in ARMS}}
        print(f"  [{mass:g} kg] contact pool: {cms}", flush=True)
        with open(out / "contact_monitor.jsonl", "a") as fh_:
            fh_.write(json.dumps(cms) + "\n")
        for j, (arm, o, s, r, k) in enumerate(cases):
            fv = lambda q, key: round(float(feats[q][key][j]), 4)  # noqa: E731
            tv = lambda key: (round(float(TR[key][j]), 7) if key in TR and not math.isnan(float(TR[key][j])) else "")  # noqa: E731
            rows.append({**cmon.lane(j), "nconmax": a.nconmax, "walker_noise": a.walker_noise, "arm": arm, "salt": SALT[arm], "lane": j, "seed": a.seed, "lane_rng": a.lane_rng,
                         "branch_order": a.branch_order, "shuffle_lanes": a.shuffle_lanes,
                         "object": o, "mass": mass, "scenario": SCENARIOS[s][0], "rep": r, "task": k,
                         "obs_dev0": tv("obs_dev0"), "act_dev1": tv("act_dev1"),
                         **{f"{q}_dev_{nm}": tv(f"{q}_dev_{nm}") for nm in MIL for q in ("obj", "yaw", "rob")},
                         "t1_obj_dev": tv("t1_obj_dev"), "t1_rob_dev": tv("t1_rob_dev"), "t_div_s": tv("t_div"), "assign_mm_1s": int(bool(TR["assign_mm_1s"][j])) if "assign_mm_1s" in TR else "",
                         "success": int(how[j] == "success"), "outcome": how[j] or "horizon",
                         "t_success": "" if math.isnan(float(S["t_succ"][j])) else round(float(S["t_succ"][j]), 2),
                         "final_pos_err": round(float(S["last_d"][j]), 3),
                         "robots": ROBOTS_OF[arm], "robot_s": round(float(S["robot_s"][j]), 1),
                         "t_add2": "" if math.isnan(float(S["t_add2"][j])) else round(float(S["t_add2"][j]), 2),
                         "t_add3": "" if math.isnan(float(S["t_add3"][j])) else round(float(S["t_add3"][j]), 2),
                         "helper_arrive_s": "" if math.isnan(float(S["h_arr"][j])) else round(float(S["h_arr"][j]), 2),
                         **{f"fell_{ag}": int(bool(S[f"fell{q}"][j])) for q, ag in enumerate(AGENTS)},
                         **{f"t_fall_{ag}": ("" if math.isnan(float(S[f"tf{q}"][j])) else round(float(S[f"tf{q}"][j]), 2))
                            for q, ag in enumerate(AGENTS)},
                         "robots_touch_frac": round(float(S["touch_t"][j] / S["live_t"][j].clamp(min=1e-6)), 3),
                         "ended_t1": int(bool(feats[1]["done"][j])), "ended_t2": int(bool(feats[2]["done"][j])),
                         **{f"f1_{key}": fv(1, key) for key in BLIND + AWARE},
                         **{f"f2_{key}": fv(2, key) for key in BLIND + AWARE}})
        sel = [x for x in rows if x["mass"] == mass]
        print(f"[{mass:g} kg] " + "  ".join(f"{arm} {sum(x['success'] for x in sel if x['arm'] == arm)}/"
                                          f"{sum(1 for x in sel if x['arm'] == arm)}" for arm in ARMS)
              + f"  ({time.time() - t_start:.0f} s)", flush=True)
        if TR.get("obj_trace"):
            np.savez_compressed(out / f"trace_{mass:g}kg.npz", obj_dev=np.stack(TR["obj_trace"]), dt=dt,
                                arms=np.array([c[0] for c in cases]), tasks=np.array([c[4] for c in cases]))
        if film is not None:
            try:
                film.render(rows, mass, a.t2, a.horizon)
            except Exception as ex:  # noqa: BLE001  (films never cost the episode data)
                import traceback

                traceback.print_exc()
                print(f"  [film] skipped: {ex}", flush=True)
            film = None
        base.close()
        del base

    with open(out / "episodes.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    md = [f"# 2 -> 3 tree with restore audit: {a.prefix}", "",
          f"Seed {a.seed}; lane_rng {a.lane_rng}; branch order {a.branch_order}; shuffle {a.shuffle_lanes}; "
          f"{len(base_cases)} tasks per mass; copies of src at {a.t2:g} s: {', '.join(COPIES)}.", "",
          "Eligible = src not ended by t2. Disagreement = share of eligible tasks whose two lanes differ in success.", "",
          "| mass | eligible | " + " | ".join(ARMS) + " | src vs stay0 | stay0 vs stay0b | stay0 vs stay1 | rec0 vs rec1 |",
          "|---" * (len(ARMS) + 6) + "|"]
    summ = {"seed": a.seed, "lane_rng": a.lane_rng, "by_mass": {}}
    by = {(r_["arm"], r_["mass"], r_["task"]): r_ for r_ in rows}
    for m in masses + ["all"]:
        ks = [(r_["mass"], r_["task"]) for r_ in rows if r_["arm"] == "src" and (m == "all" or r_["mass"] == m)
              and not r_["ended_t2"]]
        y = {arm: np.array([by[(arm, mm, kk)]["success"] for mm, kk in ks], dtype=float) for arm in ARMS}
        dis = lambda x_, y_: (f"{100 * np.mean(y[x_] != y[y_]):.1f}%" if x_ in y and y_ in y and len(ks) else "")  # noqa: E731
        md.append(f"| {m if m == 'all' else f'{m:g}'} | {len(ks)} | " + " | ".join(f"{100 * y[arm].mean():.0f}%" if len(ks) else ""
                                                                       for arm in ARMS)
                  + f" | {dis('src', 'stay0')} | {dis('stay0', 'stay0b')} | {dis('stay0', 'stay1')} | {dis('rec0', 'rec1')} |")
        summ["by_mass"][str(m)] = {"eligible": len(ks), "success": {arm: float(y[arm].mean()) if len(ks) else None for arm in ARMS}}
    (out / "summary.md").write_text("\n".join(md) + "\n")
    (out / "summary.json").write_text(json.dumps(summ, indent=1))
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
