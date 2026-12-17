"""2 -> 3 and 3 -> 4 at the same decision time, on one system with four ANYmal C (docs/k_dispatch.md, "3 -> 4").

    python scripts/chain4_branch.py --masses 20,40,60,80,100 --seed 1001 --prefix k4-s1001
    python scripts/chain4_branch.py --masses 60,100 --reps 1 --prefix k4-check     # validation

The contact planner (expert rule 4 + the Stage 4 executor turn_debug/model_15000, start behind, 80 s) drives the pair
(robots 1, 2) from t = 0, exactly as in planner-bench. Robots 3 and 4 are scripted helpers
(quadcoop.contact_control.ContactController), parked and idle until added. An added helper appears --stage-dist m behind
the object, 0.8 m to the side away from the robots already there, and from then on all contacts are planned jointly:

    1 helper   helper_branch's joint trio search (summed per-contact score - time_weight x the slowest arrival -
               stop_weight per incumbent leaving a contact it pushes on; keep / move one / move both all candidates)
    2 helpers  the same objective over joint quadruples: the pair's contacts over all K candidates, the helpers'
               over the top --prune contacts by per-contact score (bounded search: K^2 x M^2 per env)

Tree (every branch a full state copy, scripts/branch_help.clone_envs):

    t1: k2 --+-- (keep) k2 ------ t2 --+-- (keep) k2      leaf "k2"   (the pair)
             |                         +-- (add)  k3b     leaf "k3b"  (robot 3 at t2: a 2 -> 3 decision at t2)
             +-- (add)  k3 ------ t2 --+-- (keep) k3      leaf "k3"   (robot 3 at t1)
                                       +-- (add)  k4      leaf "k4"   (robot 4 at t2: a 3 -> 4 decision at t2)
    nulls: k2null = k2 copied at t2 (stays 2); k3null = k3 copied at t2 (stays 3)

Size-and-entry tree (--place 1): k2 is only the root; the 3 -> 4 leaves at t2 are k3 (stay at three), k4 (robot 4
called, the joint search assigns contacts, it walks in from staging) and k4p (robot 4 placed): a copy of k4 taken
right after that assignment, so the same contacts, in which only robot 4 is moved to the standing point of its
assigned contact (contact + normal x (reach + standoff), facing the push), when that footprint is clear of the object
(>= 2 cm) and of robots 1-3 (rectangles 0.55 x 0.30 half extents + 5 cm). Object, incumbents and the deadline are
untouched. A stance that is not clear is not forced: robot 4 walks in as in k4, and place_ok = 0 records it
(so k4p is analysed both as requested and over the clear stances).

So both transitions are decided at the same time (t2, 60 s left) from a team that has had its size since t1 (2 -> 3)
or since t1 with the pair since 0 (3 -> 4). Logged at each decision (f1_*, f2_*): the chain_branch features plus
team-size-invariant ones: k, the fraction of present robots pressing, force per robot, and whether the next helper
has a useful unoccupied contact (n_free, free_best: contacts compatible with every current contact, never against the
wanted motion, and the best per-contact score among them).

Validation output (per twin): per-robot pressing fraction after it is added, falls, the joint search's call count,
mean runtime and feasible-assignment rate for 1 and 2 helpers.
Output: logs/evals/<prefix>/ (episodes.csv, planner.json, summary.md / json).
"""

from __future__ import annotations

import argparse
import csv
import gc
import json
import math
import re
import os
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

SCENARIOS = (("A_straight", 3.0, 0.0, 0.0), ("B_left", 3.0, 60.0, 30.0), ("C_backright", 3.0, -135.0, -60.0),
             ("D_far_turn", 5.0, 0.0, 90.0))
TEN = "cube,long,sphere,cylinder,arch,dumbbell,t_shape,l_shape,u_channel,plus"
ARMS_STD = ("k2", "k2null", "k3b", "k3", "k3null", "k4")
LEAVES_STD = ("k2", "k3b", "k3", "k4")
ROBOTS_STD = {"k2": 2, "k2null": 2, "k3b": 3, "k3": 3, "k3null": 3, "k4": 4}
BLIND = ("t", "d", "e_deg", "d0", "speed", "yawrate", "prog_rate", "force", "stall_s", "on1", "on2", "on3", "on4")
INV = ("k", "frac_press", "force_per", "n_free", "free_best")
AWARE = ("mass", "strength", "need_more")
D_AT = (30, 40, 50, 60)  # position error logged at these times (s)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkpoint", default="logs/keep/marl2/turn_debug/model_15000.pt")
    ap.add_argument("--objects", default=TEN)
    ap.add_argument("--masses", default="20,40,60,80,100")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--seed", type=int, default=1001)
    ap.add_argument("--horizon", type=float, default=80.0)
    ap.add_argument("--t1", type=float, default=8.0, help="first decision (s): add robot 3?")
    ap.add_argument("--t2", type=float, default=20.0, help="second decision (s): add the next robot?")
    ap.add_argument("--stage-dist", type=float, default=3.0)
    ap.add_argument("--push-force", type=float, default=160.0)
    ap.add_argument("--slow-min-s", type=float, default=1.0)
    ap.add_argument("--prune", type=int, default=8, help="helpers' candidate contacts in the joint quadruple search")
    ap.add_argument("--withdraw", default="", help="diagnostic tree (docs/k_dispatch.md, step 1): comma list of radii (m); "
                    "arm k4w<cm> = robot 4 joins at t2 and withdraws once the position error first drops below the radius")
    ap.add_argument("--place", type=int, default=0, help="1 = size-and-entry tree: leaves k3, k4 (robot 4 walks in), "
                    "k4p (robot 4 placed at its assigned stance)")
    ap.add_argument("--hold-s", type=float, default=0.0,
                    help="IROS27 intervention C tree (> 0): leaves k3 (stay at three), k4 (robot 4 joins, all contacts "
                         "re-planned jointly) and k4h (robot 4 joins on the best feasible unused contact while the pair "
                         "and robot 3 keep their assignments for this many seconds; then normal joint re-planning)")
    ap.add_argument("--dyn", default="",
                    help="IROS27 team-composition development tree: comma list of decision times (s). At each, the pair "
                         "(k2), the trio (k3, robot 3 since t1) and the quartet (k4, robot 4 since t2; decisions after t2 "
                         "only) are copied into: stay, recruit the next robot (pair, trio), withdraw the newest robot (trio, "
                         "quartet); --dyn-reps restored repeats each, plus one instantaneous removal (diagnostic)")
    ap.add_argument("--probe", default="", help="restore probe 'src:dst' (e.g. k3:k3null): at t2 log per-quantity "
                    "differences between the two arms for the first steps after the copy")
    ap.add_argument("--probe-at", type=float, default=0.0, help="probe step time (s); 0 = t2. --probe may list several "
                    "comma-separated src:dst pairs")
    ap.add_argument("--dyn-reps", type=int, default=2, help="--dyn: restored repeats per action (stay repeats = matched control)")
    ap.add_argument("--dyn-plan", default="", help="--dyn arms, explicit: 'T:root=act,act;...' (e.g. "
                    "'20:k2=stay,rec;20:k3=stay,rec,hold,ghost,wd;30:k4=stay,wd'); overrides --dyn and --dyn-instant. "
                    "Actions: stay, rec (next robot joins), hold (k3: robot 4 joins with the incumbents' contacts held "
                    "--hold-s s), ghost (k3, intervention B: the team re-plans for robot 4, which never comes), wd "
                    "(newest robot walks out), inst (newest robot removed at once)")
    ap.add_argument("--recwd-after", type=float, default=10.0, help="--dyn-plan recwd arms: robot 4 joins at the decision "
                    "and walks out this many seconds later, if the episode is live and robot 4 is still in the team")
    ap.add_argument("--ts", type=int, default=0, help="1: time-resolved mechanism traces per lane (timeseries_<mass>.npz) in "
                    "--ts-bin s bins of absolute episode time; copied with the lane at every branch")
    ap.add_argument("--ts-bin", type=float, default=0.5)
    ap.add_argument("--rr-force", type=int, default=0, help="1: robot-robot contact sensors also report the net force, "
                    "for per-robot contact time and impulse (read-only; v1 default 0)")
    ap.add_argument("--shard", default="0/1", help="i/k: keep tasks whose index (over objects x goals x placements) is i mod k")
    ap.add_argument("--only-rep", type=int, default=-1, help=">= 0: keep only this placement index (jitter still drawn for all)")
    ap.add_argument("--dyn-instant", type=int, default=1, help="--dyn: add one instantaneous-removal lane per removal")
    ap.add_argument("--mech-window", type=float, default=10.0, help="common post-decision window (s) for mechanism metrics (robot 4 arrives 3-6 s after the call)")
    ap.add_argument("--region", type=float, default=0.5, help="near-goal region (position error, m) for t_region")
    ap.add_argument("--release-dist", type=float, default=1.5, help="withdrawn helper released this far beyond the radius")
    ap.add_argument("--scale", type=float, default=1.0,
                    help="footprint enlargement (docs/k_dispatch.md, step 2): horizontal size factors x this, heights kept "
                         "(cylinder: length only; sphere: radius, so it grows in height too); inertia stretched to match "
                         "(pseudo_inertia d1/d2, mass unchanged); contact separation recomputed at the new size")
    ap.add_argument("--film", type=int, default=1, help="1 = side-by-side films of matched branches (quadcoop/branch_film.py)")
    ap.add_argument("--film-pairs", default="", help="left:right arms to film (default k3:k4,k2:k3b; withdraw trees "
                    "k3:k4 and k3 / k4 against the first withdrawal arm)")
    ap.add_argument("--film-max", type=int, default=8, help="films per pair and mass")
    ap.add_argument("--lane-rng", type=int, default=0, help="1: the planner's re-plan timer uses a per-lane stream keyed by "
                    "task (copies of a lane continue its stream); 0 (v1): the global torch RNG")
    ap.add_argument("--walker-noise", type=int, default=1, help="1 (v1): the frozen walkers' training observation noise stays "
                    "on (make_walker_env_cfg without play); 0: off, as in walker play mode")
    ap.add_argument("--nconmax", type=int, default=0, help="contacts per world for the shared pool (0: simulator default, 48; overflow drops contacts silently)")
    ap.add_argument("--film-size", default="960x720", help="per panel")
    ap.add_argument("--film-stride", type=int, default=2, help="steps per frame")
    ap.add_argument("--prefix", default="k4chain")
    ap.add_argument("--device", default=None)
    a = ap.parse_args()
    assert a.t2 > a.t1 > 0
    assert not a.ts or a.rr_force, "--ts needs --rr-force 1 (robot-robot contact bins would silently stay 0)"
    WD = [float(x) for x in a.withdraw.split(",") if x.strip()]
    WARMS = tuple(f"k4w{round(100 * x)}" for x in WD)
    assert not (WD and a.place), "--withdraw and --place are separate trees"
    HOLD = a.hold_s > 0
    assert not (HOLD and (WD or a.place)), "--hold-s is its own tree"
    DYN = sorted(float(x) for x in a.dyn.split(",") if x.strip())
    SW_SCALE = {"sw0": 0.0, "sw05": 0.5, "sw2": 2.0, "sw4": 4.0}  # k3 -> 4 recruitment with stop_weight x scale
    PLAN_ = {}  # (decision time, root) -> actions
    for it_ in (x for x in a.dyn_plan.split(";") if x.strip()):
        tt_, rest_ = it_.split(":")
        root_, acts_ = rest_.split("=")
        PLAN_[(float(tt_), root_.strip())] = tuple(x.strip() for x in acts_.split(",") if x.strip())
    if PLAN_:
        DYN = sorted({k_[0] for k_ in PLAN_})
    assert not (DYN and (WD or a.place)), "--dyn is its own tree"
    assert not (DYN and HOLD and not PLAN_), "--dyn with --hold-s needs a --dyn-plan with hold arms"
    HOLD_TREE = HOLD and not DYN
    DYN_ARMS = {}  # (decision time, root) -> {arm: (action, repeat)}
    for (dt_, root_), acts_ in PLAN_.items():
        assert root_ in ("k2", "k3", "k4") and (root_ != "k4" or dt_ > a.t2 + 1e-6), (dt_, root_)
        for x_ in acts_:
            assert x_ in {"k2": ("stay", "rec"), "k3": ("stay", "rec", "recwd", "hold", "ghost", "wd", "inst") + tuple(SW_SCALE),
                          "k4": ("stay", "wd", "inst")}[root_], (root_, x_)
            assert x_ != "hold" or HOLD, "hold arms need --hold-s > 0"
        DYN_ARMS[(dt_, root_)] = {f"d{dt_:g}_{root_}_{x_}{r_}": (x_, r_) for x_ in acts_ for r_ in range(a.dyn_reps)}
    for dt_ in ([] if PLAN_ else DYN):
        roots_ = [("k2", ("stay", "rec")), ("k3", ("stay", "rec", "wd"))] + ([("k4", ("stay", "wd"))] if dt_ > a.t2 + 1e-6 else [])
        for root_, acts_ in roots_:
            m_ = {f"d{dt_:g}_{root_}_{x_}{r_}": (x_, r_) for x_ in acts_ for r_ in range(a.dyn_reps)}
            if a.dyn_instant and root_ in ("k3", "k4"):
                m_[f"d{dt_:g}_{root_}_inst"] = ("inst", 0)
            DYN_ARMS[(dt_, root_)] = m_
    if DYN:  # team-composition tree: roots k2 (pair), k3 (robot 3 at t1), k4 (robot 4 at t2); decision arms copied from them
        ARMS = ("k2", "k3", "k4") + tuple(x for m_ in DYN_ARMS.values() for x in m_)
        LEAVES = ("k2", "k3", "k4")
    elif HOLD_TREE:  # intervention C tree: k2 is only the root
        ARMS = ("k2", "k3", "k3null", "k4", "k4h")
        LEAVES = ("k3", "k4", "k4h")
    elif WD:  # diagnostic tree: k2 is only the root; the 3 -> 4 leaves are k3, k4 and the withdrawing k4w arms
        ARMS = ("k2", "k3", "k3null", "k4") + WARMS
        LEAVES = ("k3", "k4") + WARMS
    elif a.place:
        ARMS = ("k2", "k3", "k3null", "k4", "k4p")
        LEAVES = ("k3", "k4", "k4p")
    else:
        ARMS, LEAVES = ARMS_STD, LEAVES_STD
    ROBOTS_OF = {**ROBOTS_STD, **{w: 4 for w in WARMS}, "k4p": 4, "k4h": 4}
    TEAM_AFTER = {("k2", "stay"): 2, ("k2", "rec"): 3, ("k3", "stay"): 3, ("k3", "rec"): 4, ("k3", "wd"): 2, ("k3", "inst"): 2,
                  ("k3", "hold"): 4, ("k3", "ghost"): 3, ("k3", "recwd"): 4, **{("k3", x_): 4 for x_ in SW_SCALE},
                  ("k4", "stay"): 4, ("k4", "wd"): 3, ("k4", "inst"): 3}
    DYN_INFO = {}  # arm -> (decision time, root, action, repeat)
    for (dt_, root_), m_ in DYN_ARMS.items():
        for arm_, (x_, r_) in m_.items():
            ROBOTS_OF[arm_] = TEAM_AFTER[(root_, x_)]
            DYN_INFO[arm_] = (dt_, root_, x_, r_)
    ROOTED = bool(WD or a.place or HOLD_TREE)  # k2 only the root: every other arm takes robot 3 at t1

    os.environ["QUADCOOP_PAIR"] = "anymal4"
    os.environ["QUADCOOP_HELPER"] = "1"
    from train_coop2 import resolve_models, set_env

    set_env(resolve_models("b", "anymal4"))
    import numpy as np
    import torch
    from tensordict import TensorDict

    import quadcoop  # noqa: F401
    from mjlab.envs import ManagerBasedRlEnv
    from mjlab.utils.lab_api.math import quat_from_euler_xyz

    from branch_help import ContactMonitor, clone_envs
    from quadcoop import falls
    from quadcoop.contact_control import IDLE_ACTION, VX, VY, ContactController, to_action
    from quadcoop.coop2 import mdp as cm
    from quadcoop.coop2.env_cfg import SPECS, make_coop2_env_cfg
    from quadcoop.coop2.marl import actor_groups, actor_state, make_model
    from quadcoop.coop2.mdp import AGENTS, PLAN
    from quadcoop.stage1.mdp import wrap, yaw_of
    from quadcoop.stage1b import mdp as hb
    from quadcoop.stage1b.shapes import NOMINAL_MASS
    from quadcoop.stage2 import mdp as m2
    from quadcoop.stage2.shapes import OBJ_NAMES2, SHAPE_NAMES2, SHAPES2

    assert len(AGENTS) == 4, AGENTS
    HS = AGENTS[2:]
    device = a.device or ("cuda:0" if torch.cuda.is_available() else "cpu")
    ck = torch.load(a.checkpoint, map_location="cpu", weights_only=False)
    ck_cfg = ck.get("cfg", {})
    objects = [o.strip() for o in a.objects.split(",")]
    masses = [float(x) for x in a.masses.split(",")]
    out = ROOT / "logs" / "evals" / a.prefix
    out.mkdir(parents=True, exist_ok=True)

    base_cases = [(o, s, r) for o in objects for s in range(len(SCENARIOS)) for r in range(a.reps)]
    rng = random.Random(f"{a.seed}-coop2")
    jit_b = [[rng.uniform(-10, 10) for _ in range(2)] for _ in base_cases]
    gap_b = [[rng.uniform(0.3, 0.6) for _ in range(2)] for _ in base_cases]
    # --shard i/k and --only-rep keep a fixed subset of the tasks AFTER every task's jitter is drawn, so a task (its
    # placement, its lane-RNG key k) is the same whichever subset a run keeps
    sh_i, sh_k = (int(x) for x in a.shard.split("/"))
    keep_k = [k for k, (o, s, r) in enumerate(base_cases) if k % sh_k == sh_i and (a.only_rep < 0 or r == a.only_rep)]
    cases = [(arm, *base_cases[k], k) for arm in ARMS for k in keep_k]
    base_cases = [base_cases[k] for k in keep_k]
    n = len(cases)
    print(f"K4-chain: {len(base_cases)} tasks x {len(ARMS)} twins = {n} envs per mass; masses {masses}; "
          f"decisions at {a.t1:g} s and {a.t2:g} s", flush=True)
    rows = []
    plan_stats = {}
    t_start = time.time()
    rs = ck_cfg.get("reselect_s", (3.0, 6.0))

    def run_mass(mass):  # one function call per mass, so its GPU state is freed before the next mass is built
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
        cfg.commands["goal"].lane_rng = bool(a.lane_rng)
        if not a.walker_noise:
            for k_, grp_ in cfg.observations.items():
                if k_.startswith("walker_"):
                    grp_.enable_corruption = False
        if a.rr_force:  # robot-robot sensors: also the net force between the two robots (read-only)
            import dataclasses as dc_
            cfg.scene.sensors = tuple(dc_.replace(s_, fields=("found", "force"), reduce="netforce")
                                      if re.fullmatch(r"robots_touch_\d_\d", s_.name) else s_ for s_ in cfg.scene.sensors)
        cfg.sim.contact_sensor_maxmatch = 256  # four robots on an enlarged object reach ~84 matches (default 64 overflows)
        cfg.commands["goal"].robot_push_force = a.push_force
        alpha = 0.5 * math.log(mass / NOMINAL_MASS)
        ls_ = math.log(a.scale)
        for name, shp in zip(OBJ_NAMES2, SHAPES2, strict=True):
            cfg.events[f"{name}_mass"].params["alpha_range"] = (alpha, alpha)
            if a.scale != 1.0:  # stretch the inertia with the footprint (mass set by alpha alone)
                dx, dy, dz = {"cylinder": (0.0, ls_, 0.0), "sphere": (ls_, ls_, ls_)}.get(shp.name, (ls_, ls_, 0.0))
                for key, v in (("d1_range", dx), ("d2_range", dy), ("d3_range", dz)):
                    cfg.events[f"{name}_mass"].params[key] = (v, v)
        torch.manual_seed(a.seed)
        base = ManagerBasedRlEnv(cfg=cfg, device=device)
        g = base.command_manager.get_term("goal")
        if a.lane_rng:
            g.c_rng_key[:] = torch.tensor([c[4] for c in cases], dtype=torch.long, device=base.device)
        dev = base.device
        ids = torch.arange(n, device=dev)
        for k in range(len(SHAPES2)):
            fk = {"cylinder": (1.0, a.scale, 1.0)}.get(SHAPES2[k].name, (a.scale, a.scale, 1.0))
            m2.apply_geometry(base, ids, k, torch.tensor(fk, device=dev).expand(n, 3).contiguous())
        if a.scale != 1.0:
            g.cfg.scaled_sep = True  # the nominal separation table would hide the room the enlargement adds
        idx_of = {tw: torch.tensor([j for j, c in enumerate(cases) if c[0] == tw], device=dev) for tw in ARMS}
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
        bearings = [math.pi + torch.deg2rad(sgn * 35.0 + jit[:, i]) for i, sgn in enumerate((-1.0, 1.0))]
        bearings += [torch.full((n,), math.pi, device=dev), torch.full((n,), math.pi, device=dev)]
        z = torch.zeros(n, device=dev)
        T_ = torch.ones(n, dtype=torch.bool, device=dev)
        F_ = torch.zeros(n, dtype=torch.bool, device=dev)
        sc = {"shape": obj_idx, "obj_xy_rel": torch.zeros(n, 2, device=dev), "obj_heading": z.clone(),
              "goal_xy_rel": dist.unsqueeze(-1) * torch.stack([torch.cos(gdir), torch.sin(gdir)], -1),
              "goal_yaw": wrap(turn), "bearings": bearings,
              "gaps": [gap[:, 0], gap[:, 1], torch.full((n,), 1.2, device=dev), torch.full((n,), 1.2, device=dev)],
              "yaw_noise": [z, z, z, z], "park": [F_, F_, T_, T_],
              "contact_rule": torch.full((n,), 4, dtype=torch.long, device=dev),
              "contact_idx": torch.full((n, 2), -1, dtype=torch.long, device=dev),
              "start_behind": torch.ones(n, dtype=torch.bool, device=dev)}
        g.scenario = lambda env_ids: {k: ([x[env_ids] for x in v] if isinstance(v, list) else v[env_ids])
                                      for k, v in sc.items()}
        obs, _ = base.reset()
        g.scenario = None
        g.cfg.expert_first_only = False
        g.cfg.slow_min_s = a.slow_min_s
        obs = TensorDict({k: v for k, v in obs.items() if not k.startswith("walker_")}, batch_size=[n])
        actors = {}
        for ag in PLAN:
            m_ = make_model(obs, actor_groups(ag, "b"), 3, (256, 128, 64), "b", True).to(dev)
            m_.load_state_dict(actor_state(ck["actors"], ag))
            actors[ag] = m_.eval()
        robots = [base.scene[ag] for ag in AGENTS]
        park = [(robots[2 + j_].data.root_link_pos_w.clone(), robots[2 + j_].data.root_link_quat_w.clone()) for j_ in range(2)]
        ctrls = [ContactController(n, dev, reach=SPECS[h].half_length) for h in HS]
        idle = torch.tensor(IDLE_ACTION, device=dev)
        radius = g.radius_env[ids, obj_idx]
        bid = torch.tensor([g.objs[int(k)].indexing.body_ids[0] for k in obj_idx.tolist()], device=dev)
        obj_mass = base.sim.model.body_mass[ids, bid].clone()
        obj_izz = base.sim.model.body_inertia[ids, bid, 2].clone()

        nanv = lambda: torch.full((n,), float("nan"), device=dev)  # noqa: E731
        zf = lambda: torch.zeros(n, device=dev)  # noqa: E731
        zb = lambda: torch.zeros(n, dtype=torch.bool, device=dev)  # noqa: E731
        z2 = lambda: torch.zeros(n, 2, device=dev)  # noqa: E731
        S = {"done": zb(), "hold": zf(), "t_succ": nanv(), "nh": torch.zeros(n, dtype=torch.long, device=dev),
             "t_add3": nanv(), "t_add4": nanv(), "touch_t": zf(), "live_t": zf(), "robot_s": zf(),
             "last_d": g.errors()[0].clone(), "last_e": zf(),
             "ema_v": zf(), "ema_w": zf(), "ema_p": zf(), "ema_f": zf(), "best_d": g.errors()[0].clone(), "stall": zf(),
             "prev_xy": g.box_pos()[:, :2].clone(), "prev_yaw": g.contact_frame_yaw().clone(), "prev_d": g.errors()[0].clone()}
        for q in range(4):
            S[f"fell{q}"], S[f"tf{q}"], S[f"press_t{q}"], S[f"pres_t{q}"] = zb(), nanv(), zf(), zf()
            S[f"sw{q}"] = zf()  # contact switches from t2 on (robot q + 1)
        for j in range(2):
            S[f"h_on{j}"], S[f"h_has{j}"], S[f"h_arr{j}"] = zb(), zb(), nanv()
            S[f"h_p{j}"], S[f"h_n{j}"], S[f"h_pre{j}"] = z2(), z2(), z2()
            S[f"h_idx{j}"] = torch.full((n,), -1, dtype=torch.long, device=dev)
            S[f"ph{j}"] = zb()
        S["wd"], S["rel"], S["t_wd"], S["t_rel"] = zb(), zb(), nanv(), nanv()  # robot 4 withdrawn / released
        S["wd0"], S["rel0"], S["t_wd0"], S["t_rel0"] = zb(), zb(), nanv(), nanv()  # --dyn: robot 3 withdrawn / released
        S["t_dec"] = torch.full((n,), a.t2, device=dev)  # decision time of the lane (mechanism window start)
        S["rs_dec"] = zf()  # robot-seconds already spent at the decision
        DF = {}  # --dyn: features of the root team at each lane's decision
        S["t_reg"], S["h4_s"] = nanv(), zf()
        S["live2"] = zf()  # live seconds from t2 on
        for q in range(4):
            S[f"fg{q}"], S[f"fa{q}"] = zf(), zf()  # goal-directed and |force| integrals from t2 on (robot q + 1)
        S["pl"] = torch.full((n,), -1, dtype=torch.long, device=dev)  # k4p: 1 placed, 0 not clear, -1 n/a
        S["pl_obj"], S["pl_rob"] = nanv(), nanv()  # k4p: stance clearance to the object / nearest robot (m)
        S["pl_tgt"] = nanv()  # k4p: stance clearance to the incumbents' assigned stances (m)
        S["pl_who"] = torch.zeros(n, dtype=torch.long, device=dev)  # k4p: the incumbent nearest R4's stance (1-3)
        for tt in D_AT:
            S[f"d{tt}"] = nanv()
        # intervention C and mechanism metrics (IROS27 step 07)
        RRP = [(qa_, qb_) for qa_ in range(4) for qb_ in range(qa_ + 1, 4)]
        for qa_, qb_ in RRP:  # --rr-force: contact time (s) and impulse (N s) of each robot pair, episode / mechanism window
            S[f"rr_t{qa_}{qb_}"], S[f"rr_J{qa_}{qb_}"], S[f"rr_tw{qa_}{qb_}"], S[f"rr_Jw{qa_}{qb_}"] = zf(), zf(), zf(), zf()
        S["ghost"] = torch.zeros(n, dtype=torch.bool, device=dev)
        S["t_end"] = nanv()  # time the episode ended (success, fall, tip, lost); NaN = ran to the horizon
        S["wd_at"] = torch.full((n,), -1.0, device=dev)  # recwd: time robot 4 is due to walk out
        S["nrep"] = zf()  # coordinator re-plans after the lane's decision
        S["r4_disp"] = zf()  # robot 4's largest distance from its parking spot after the decision (ghost check)
        for kk_ in ("pre_c0", "pre_c1", "pre_h0", "pre_h1", "call_c0", "call_c1", "call_h0", "call_h1"):
            S[kk_] = torch.full((n,), -9, dtype=torch.long, device=dev)  # contact indices before / right after the action
        for q_ in range(4):  # contact switches counted at every time (sw* count only after the decision)
            S[f"swa{q_}"], S[f"swa_prev{q_}"] = zf(), zf()
        S["gpos"] = torch.zeros(n, 2, device=dev)  # ghost: its staging point (the planner's arrival times use it after the call)
        S["gpo"] = torch.zeros(n, dtype=torch.bool, device=dev)  # ghost position override on (off during the call itself)
        S["r4_ref"] = torch.zeros(n, 2, device=dev)  # robot 4's position one step after the lane's decision
        for j_ in range(2):  # parking spot of helper j in the lane's own (possibly copied) coordinates; copied with the lane
            S[f"park_p{j_}"], S[f"park_q{j_}"] = park[j_][0].clone(), park[j_][1].clone()
        S["swk"] = torch.ones(n, device=dev)  # stop_weight scale of the lane's joint searches (sweep arms sw*)  # intervention B: planned-for robot 4 that never comes
        S["hold4_until"] = torch.full((n,), -1.0, device=dev)  # k4h: incumbents' assignments frozen until this time
        S["call4"] = zb()  # robot 4 was requested at t2 (k4, k4h): call4 & no assignment = infeasible request
        S["live5"], S["touch5"], S["yawdef5"], S["yawdef2"] = zf(), zf(), zf(), zf()
        S["d_t2"], S["e_t2"], S["d_t2w"], S["e_t2w"] = nanv(), nanv(), nanv(), nanv()
        for q in range(4):
            S[f"tq{q}"], S[f"np{q}"] = zf(), zf()  # corrective yaw torque integral; seconds present without productive push
            S[f"fg5_{q}"], S[f"tq5_{q}"], S[f"np5_{q}"], S[f"swW{q}"] = zf(), zf(), zf(), zf()
        rw = torch.full((n,), -1.0, device=dev)  # withdrawal radius per env (-1: never)
        for w_, x_ in zip(WARMS, WD):
            rw[idx_of[w_]] = x_
        d0 = g.errors()[0].clone()
        how = [""] * n
        feats = {1: None, 2: None}
        st_ = {1: {"calls": 0, "envs": 0, "feasible": 0, "sec": 0.0}, 2: {"calls": 0, "envs": 0, "feasible": 0, "sec": 0.0}}

        film = None
        if a.film:
            from quadcoop.branch_film import BranchFilm

            dm_ = DYN[len(DYN) // 2] if DYN else a.t2
            if DYN and PLAN_:
                dm_ = min(DYN)
            fp = a.film_pairs or (",".join(f"d{t_:g}_{r_}_stay0:d{t_:g}_{r_}_{x_}0" for (t_, r_), xs_ in PLAN_.items()
                                           for x_ in xs_ if x_ not in ("stay", "inst")) if PLAN_ else None) or (",".join(f"d{dm_:g}_{x_}" for x_ in (
                "k3_stay0:d{0:g}_k3_wd0", "k3_stay0:d{0:g}_k3_rec0", "k2_stay0:d{0:g}_k2_rec0")).format(dm_)
                                  + (f",d{dm_:g}_k4_stay0:d{dm_:g}_k4_wd0" if dm_ > a.t2 else "") if DYN else
                                  "k3:k4,k3:k4h,k4:k4h" if HOLD_TREE else
                                  "k3:k4," + ",".join(f"k3:{w},k4:{w}" for w in WARMS[:1]) if WD else
                                  "k3:k4,k3:k4p,k4:k4p" if a.place else "k3:k4,k2:k3b")
            pairs = [tuple(x.split(":")) for x in fp.split(",") if x.strip()]
            fw, fh = (int(x) for x in a.film_size.lower().split("x"))
            film = BranchFilm(base, g, robots, cases, pairs, a.film_stride, out / "videos", a.film_max, (fw, fh),
                              t_from=dm_ - 4.0)

        def present():
            return [torch.ones(n, dtype=torch.bool, device=dev), torch.ones(n, dtype=torch.bool, device=dev),
                    (S["nh"] >= 1) | (S["wd0"] & ~S["rel0"]), ((S["nh"] >= 2) & ~S["ghost"]) | (S["wd"] & ~S["rel"])]

        def pressing():
            return [g.on_contact(0), g.on_contact(1), S["ph0"] & (S["nh"] >= 1), S["ph1"] & (S["nh"] >= 2)]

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

        def free_contacts():
            """For the next helper: contacts compatible with every current contact, not against the wanted motion."""
            p, nn, _, _, valid, sep = g._contact_geom(ids, g.shape[ids])
            sc_, ok_ = contact_scores(ids, p, nn)
            K = p.shape[1]
            ar = torch.arange(n, device=dev)
            ok = ok_ & valid
            used = [g.c_idx[:, 0], g.c_idx[:, 1]] + [S[f"h_idx{j}"] for j in range(2)]
            act = [torch.ones(n, dtype=torch.bool, device=dev)] * 2 + [S["nh"] >= 1, S["nh"] >= 2]
            for u_, on_ in zip(used, act):
                good = on_ & (u_ >= 0)
                ok &= ~good.unsqueeze(-1) | sep[ar, u_.clamp(min=0, max=K - 1)]
            best = torch.where(ok, sc_, torch.full_like(sc_, -1e9)).max(-1).values
            return ok.float().sum(-1), torch.where(best > -1e8, best, torch.zeros_like(best))

        def snapshot():
            d_, e_ = g.errors()
            e_ = torch.where(g.symmetry() > 0, e_, torch.zeros_like(e_))
            pr, ps = pressing(), present()
            k_ = sum(x.float() for x in ps)
            nf, fb = free_contacts()
            return {"t": torch.full((n,), t, device=dev), "d": d_.clone(), "e_deg": torch.rad2deg(e_.abs()),
                    "d0": d0.clone(), "speed": S["ema_v"].clone(), "yawrate": S["ema_w"].clone(),
                    "prog_rate": S["ema_p"].clone(), "force": S["ema_f"].clone(), "stall_s": S["stall"].clone(),
                    **{f"on{q + 1}": (pr[q] & ps[q]).float() for q in range(4)},
                    "k": k_, "frac_press": sum((pr[q] & ps[q]).float() for q in range(4)) / k_, "force_per": S["ema_f"] / k_,
                    "n_free": nf, "free_best": fb,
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
                if TS is not None:
                    TS[dst] = TS[src]
                for cc in ctrls:
                    for v in vars(cc).values():
                        if torch.is_tensor(v) and v.ndim >= 1 and v.shape[0] == n:
                            v[dst] = v[src]
            return cnt

        def stage(robot, e_, others, move=True):
            bp = g.box_pos()[e_, :2]
            u = g.goal_xy[e_] - bp
            u = u / torch.linalg.norm(u, dim=-1, keepdim=True).clamp(min=1e-6)
            lat = torch.stack([-u[:, 1], u[:, 0]], -1)
            cen = sum(robots[k].data.root_link_pos_w[e_, :2] for k in others) / len(others) - bp
            side = torch.where((cen * lat).sum(-1) >= 0, -1.0, 1.0).unsqueeze(-1)
            pos = bp - a.stage_dist * u + 0.8 * side * lat
            if not move:  # ghost: where the robot would have been staged
                return pos
            yw = torch.atan2(bp[:, 1] - pos[:, 1], bp[:, 0] - pos[:, 0])
            st = torch.zeros(len(e_), 13, device=dev)
            st[:, :2] = pos
            st[:, 2] = robot.data.root_link_pos_w[e_, 2]
            zz = torch.zeros(len(e_), device=dev)
            st[:, 3:7] = quat_from_euler_xyz(zz, zz, yw)
            robot.write_root_state_to_sim(st, e_)

        def joint_decide(e_, nh):
            """All contacts together for the pair + nh helpers (1: full trio search; 2: bounded quadruple search)."""
            if len(e_) == 0:
                return
            if nh == 2 and HOLD:
                hold_ = S["hold4_until"][e_] > t + 1e-9
                if bool(hold_.any()):
                    eh = e_[hold_]
                    first = eh[S["h_idx1"][eh] < 0]
                    assign_r4_only(first)  # at the call: robot 4 only; later re-plans inside the hold change nothing
                    e_ = e_[~hold_]
                    if len(e_) == 0:
                        return
            t_c = time.time()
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
            rp_ = [robots[2 + j].data.root_link_pos_w[e_, :2] for j in range(nh)]
            if nh == 2:
                rp_[1] = torch.where((S["ghost"] & S["gpo"])[e_].unsqueeze(-1), S["gpos"][e_], rp_[1])
            th = [1.3 * torch.linalg.norm(pw - rp_[j].unsqueeze(1), dim=-1) / c_.walk_speed for j in range(nh)]
            on = prop["on"]
            kk = torch.arange(K, device=dev)
            stop1 = ((kk.unsqueeze(0) != cur[:, :1]) & on[:, :1]).float()
            stop2 = ((kk.unsqueeze(0) != cur[:, 1:2]) & on[:, 1:2]).float()
            pair_t = torch.maximum(t1_[:, :, None], t2_[:, None, :])  # (m, K, K)
            pair_sc = sc_[:, :, None] + sc_[:, None, :] - (c_.stop_weight * S["swk"][e_])[:, None, None] * (stop1[:, :, None] + stop2[:, None, :])
            pair_ok = use & ok_[:, :, None] & ok_[:, None, :] & (kk[:, None] != kk[None, :]).unsqueeze(0)
            if nh == 1:
                Tm = (pair_sc[..., None] + sc_[:, None, None, :]
                      - c_.time_weight * torch.maximum(pair_t[..., None], th[0][:, None, None, :]))
                feas = (pair_ok[..., None] & sep[:, :, None, :] & sep[:, None, :, :] & ok_[:, None, None, :]
                        & (kk[:, None, None] != kk[None, None, :]).unsqueeze(0) & (kk[None, :, None] != kk[None, None, :]).unsqueeze(0))
                Tm = torch.where(feas, Tm, torch.full_like(Tm, -1e9))
                best, flat = Tm.view(m_, -1).max(-1)
                ia, ib, hc = flat // (K * K), (flat // K) % K, [flat % K]
            else:
                M = min(a.prune, K)
                # the top M contacts by score, always including each present helper's current (still valid) contact,
                # so the bounded search never evicts a helper from a contact it is pushing at (the trio search, over
                # all K contacts, can always keep it)
                rank = torch.where(ok_, sc_, torch.full_like(sc_, -1e9))
                for j in range(nh):
                    hc0 = S[f"h_idx{j}"][e_]
                    kp = (hc0 >= 0) & ok_[ar, hc0.clamp(min=0)]
                    rank[ar[kp], hc0[kp]] += 1e6
                cand = rank.topk(M, -1).indices  # (m, M)
                cok = ok_.gather(1, cand)
                csc = sc_.gather(1, cand)
                ct = [x.gather(1, cand) for x in th]
                sepPC = sep.gather(2, cand.unsqueeze(1).expand(m_, K, M))  # (m, K, M): pair contact vs candidate
                sepCC = sep[ar[:, None, None], cand[:, :, None], cand[:, None, :]]  # (m, M, M)
                dPC = kk.view(1, K, 1) != cand.unsqueeze(1)
                dCC = cand[:, :, None] != cand[:, None, :]
                Tm = (pair_sc[:, :, :, None, None] + csc[:, None, None, :, None] + csc[:, None, None, None, :]
                      - c_.time_weight * torch.maximum(torch.maximum(pair_t[:, :, :, None, None], ct[0][:, None, None, :, None]),
                                                       ct[1][:, None, None, None, :]))
                hok = (sepPC & dPC)  # (m, K, M)
                feas = (pair_ok[:, :, :, None, None]
                        & hok[:, :, None, :, None] & hok[:, None, :, :, None] & hok[:, :, None, None, :] & hok[:, None, :, None, :]
                        & (sepCC & dCC)[:, None, None, :, :] & cok[:, None, None, :, None] & cok[:, None, None, None, :])
                Tm = torch.where(feas, Tm, torch.full_like(Tm, -1e9))
                best, flat = Tm.view(m_, -1).max(-1)
                ia, ib = flat // (K * M * M), (flat // (M * M)) % K
                hc = [cand[ar, (flat // M) % M], cand[ar, flat % M]]
            has = best > -1e8
            new = torch.where(has.unsqueeze(-1), torch.stack([ia, ib], -1), cur)
            post = t >= S["t_dec"][e_] - 1e-6
            for q in range(2):
                S[f"sw{q}"][e_] += (has & (new[:, q] != cur[:, q]) & post & ~S["done"][e_]).float()  # live envs only
                S[f"swa{q}"][e_] += (has & (new[:, q] != cur[:, q]) & ~S["done"][e_]).float()
            g.c_need_more[e_] = prop["need_more"]
            g.apply_assignment(e_, new, p, nn, pre, prop["t_route"])
            for j, ic in enumerate(hc):
                changed = has & (ic != S[f"h_idx{j}"][e_])
                S[f"sw{2 + j}"][e_] += (changed & (S[f"h_idx{j}"][e_] >= 0) & post & ~S["done"][e_]).float()
                S[f"swa{2 + j}"][e_] += (changed & (S[f"h_idx{j}"][e_] >= 0) & ~S["done"][e_]).float()
                S[f"h_idx{j}"][e_] = torch.where(has, ic, S[f"h_idx{j}"][e_])
                for key, src_ in (("h_p", p), ("h_n", nn), ("h_pre", pre)):
                    S[f"{key}{j}"][e_] = torch.where(has.unsqueeze(-1), src_[ar, ic], S[f"{key}{j}"][e_])
                S[f"h_has{j}"][e_] = has | S[f"h_has{j}"][e_]
                if bool(changed.any()):
                    ctrls[j].reset(torch.zeros(n, dtype=torch.bool, device=dev).index_fill_(0, e_[changed], True))
            if torch.cuda.is_available():
                torch.cuda.synchronize()
            st_[nh]["calls"] += 1
            st_[nh]["envs"] += m_
            st_[nh]["feasible"] += int(has.sum())
            st_[nh]["sec"] += time.time() - t_c

        def assign_r4_only(e_):
            """Intervention C: robot 4 takes the best feasible contact that is unused by and compatible (separation)
            with the pair's current contacts and robot 3's; nobody else moves. No such contact: no assignment."""
            if len(e_) == 0:
                return
            c_ = g.cfg
            prop = g._propose_expert(e_)
            p, nn, pre, cur = prop["p"], prop["nn"], prop["pre"], prop["cur"]
            m_, K = p.shape[0], p.shape[1]
            ar = torch.arange(m_, device=dev)
            kk = torch.arange(K, device=dev)
            _, _, _, _, valid, sep = g._contact_geom(e_, g.shape[e_])
            sc_, ok_ = contact_scores(e_, p, nn)
            feas = ok_ & valid
            for inc in (cur[:, 0], cur[:, 1], S["h_idx0"][e_]):
                has_i = inc >= 0
                ic = inc.clamp(min=0)
                feas &= ~(has_i.unsqueeze(-1) & (kk.unsqueeze(0) == ic.unsqueeze(-1)))
                feas &= ~has_i.unsqueeze(-1) | sep[ar, ic]
            yw = g.contact_frame_yaw()[e_]
            cs, sn = torch.cos(yw), torch.sin(yw)
            pw = g.box_pos()[e_, :2].unsqueeze(1) + torch.stack([cs.unsqueeze(1) * pre[..., 0] - sn.unsqueeze(1) * pre[..., 1],
                                                                  sn.unsqueeze(1) * pre[..., 0] + cs.unsqueeze(1) * pre[..., 1]], -1)
            th = 1.3 * torch.linalg.norm(pw - robots[3].data.root_link_pos_w[e_, :2].unsqueeze(1), dim=-1) / c_.walk_speed
            sco = torch.where(feas, sc_ - c_.time_weight * th, torch.full_like(sc_, -1e9))
            best, ic = sco.max(-1)
            has = best > -1e8
            S["h_idx1"][e_] = torch.where(has, ic, S["h_idx1"][e_])
            for key, src_ in (("h_p", p), ("h_n", nn), ("h_pre", pre)):
                S[f"{key}1"][e_] = torch.where(has.unsqueeze(-1), src_[ar, ic], S[f"{key}1"][e_])
            S["h_has1"][e_] = has | S["h_has1"][e_]
            st_[2]["calls"] += 1
            st_[2]["envs"] += m_
            st_[2]["feasible"] += int(has.sum())

        def add_helper(arm, j, hold=False, ghost=False):
            """Helper j (0: robot 3, 1: robot 4) joins in every live env of arm; returns how many were added.
            ghost (robot 4 only, intervention B): the team plans for robot 4 exactly as for a real join (same call, same
            feasibility rule, same re-plans with a contact kept free for it), but robot 4 never leaves its parking spot."""
            assert not ghost or j == 1
            e_ = idx_of[arm][~S["done"][idx_of[arm]]]
            if len(e_) == 0:
                return 0
            hr_ = robots[2 + j]
            parked = torch.cat([hr_.data.root_link_pos_w[e_], hr_.data.root_link_quat_w[e_],
                                torch.zeros(len(e_), 6, device=dev)], -1)
            if ghost:
                S["ghost"][e_] = True
                S["gpos"][e_] = stage(hr_, e_, list(range(2 + j)), move=False)
            else:
                stage(hr_, e_, list(range(2 + j)))
            S["nh"][e_] = j + 1
            if j == 1:
                S["call4"][e_] = True
            if hold:
                S["hold4_until"][e_] = t + a.hold_s
            joint_decide(e_, j + 1)
            # no feasible assignment now: the helper does not join (it goes back to its parking spot and the team keeps
            # its size). Before this, nh stayed j + 1 with the helper idle at staging, and the team kept planning around
            # a robot that never came (25% of the 3 -> 4 calls in the first k4 trees).
            no = ~S[f"h_has{j}"][e_]
            if bool(no.any()):
                S["nh"][e_[no]] = j
                if ghost:
                    S["ghost"][e_[no]] = False
                else:
                    hr_.write_root_state_to_sim(parked[no], e_[no])
            go = torch.zeros(n, dtype=torch.bool, device=dev).index_fill_(0, e_, True) & S[f"h_has{j}"]
            if ghost:
                # the call above saw robot 4 exactly as rec's call does (rec stages it in this same step, and positions
                # read from forward kinematics refresh only at the next step, so rec's call also sees the parking spot);
                # from now on the ghost's arrival times come from its staging point
                S["gpo"][e_] = True
                return int(go.sum())  # planned for, never switched on
            S[f"h_on{j}"] |= go
            S[f"t_add{3 + j}"] = torch.where(go, torch.full_like(S[f"t_add{3 + j}"], t), S[f"t_add{3 + j}"])
            ctrls[j].reset(go)
            return int(go.sum())

        def obb_gap(c1, y1, c2, y2, hl=0.55, hw=0.30):
            """Separation (m) of two robot rectangles (centres (m, 2), yaws (m,)) along the best separating axis;
            < 0: they overlap (by that much)."""
            ax = [torch.stack([torch.cos(y1), torch.sin(y1)], -1), torch.stack([-torch.sin(y1), torch.cos(y1)], -1),
                  torch.stack([torch.cos(y2), torch.sin(y2)], -1), torch.stack([-torch.sin(y2), torch.cos(y2)], -1)]
            d = c2 - c1
            gaps = []
            for u in ax:
                r1 = hl * (ax[0] * u).sum(-1).abs() + hw * (ax[1] * u).sum(-1).abs()
                r2 = hl * (ax[2] * u).sum(-1).abs() + hw * (ax[3] * u).sum(-1).abs()
                gaps.append((d * u).sum(-1).abs() - r1 - r2)
            return torch.stack(gaps, -1).max(-1).values

        def place4(arm):
            """k4p: move robot 4 to the standing point of the contact the joint search just gave it (copied from k4),
            if that footprint is clear; otherwise leave it to walk in (place_ok 0). Returns how many were placed."""
            e_ = idx_of[arm][~S["done"][idx_of[arm]] & S["h_has1"][idx_of[arm]] & (S["nh"][idx_of[arm]] >= 2)]
            if len(e_) == 0:
                return 0
            r4 = robots[3]
            oy = g.contact_frame_yaw()[e_]
            cs, sn = torch.cos(oy), torch.sin(oy)
            rw = lambda v: torch.stack([cs * v[:, 0] - sn * v[:, 1], sn * v[:, 0] + cs * v[:, 1]], -1)  # noqa: E731
            p_w = g.box_pos()[e_, :2] + rw(S["h_p1"][e_])
            n_w = rw(S["h_n1"][e_])
            stand = p_w + n_w * (ctrls[1].reach + ctrls[1].standoff)
            yw = torch.atan2(-n_w[:, 1], -n_w[:, 0])
            fwd = -n_w
            lat = torch.stack([-fwd[:, 1], fwd[:, 0]], -1)
            clear_o = torch.full((len(e_),), 1e3, device=dev)
            for x in torch.linspace(-0.55, 0.51, 9).tolist():
                for y in torch.linspace(-0.30, 0.30, 5).tolist():
                    q = r4.data.root_link_pos_w[:, :2].clone()
                    q[e_] = stand + x * fwd + y * lat
                    clear_o = torch.minimum(clear_o, g.nearest_surface(q)[0][e_])
            # why a stance is not clear: the same check against the incumbents' assigned (target) stances. < 0.05
            # there too: the joint assignment itself puts two bodies in one place; clear there: an incumbent is
            # only passing through R4's stance
            gaps_r, clear_t = [], torch.full((len(e_),), 1e3, device=dev)
            for k in range(3):
                rk = robots[k]
                gaps_r.append(obb_gap(stand, yw, rk.data.root_link_pos_w[e_, :2], yaw_of(rk.data.root_link_quat_w[e_])))
                if k < 2:
                    pk, nk = g.c_pobj[e_, k], g.c_nobj[e_, k]
                else:
                    pk, nk = S["h_p0"][e_], S["h_n0"][e_]
                nkw = rw(nk)
                tk = g.box_pos()[e_, :2] + rw(pk) + nkw * (ctrls[0].reach + ctrls[0].standoff)
                clear_t = torch.minimum(clear_t, obb_gap(stand, yw, tk, torch.atan2(-nkw[:, 1], -nkw[:, 0])))
            gr = torch.stack(gaps_r, -1)
            clear_r = gr.min(-1).values
            ok_ = (clear_o >= 0.02) & (clear_r >= 0.05)
            S["pl"][e_] = ok_.long()
            S["pl_obj"][e_], S["pl_rob"][e_] = clear_o, clear_r
            S["pl_tgt"][e_], S["pl_who"][e_] = clear_t, gr.argmin(-1) + 1
            ep = e_[ok_]
            if len(ep):
                st = torch.zeros(len(ep), 13, device=dev)
                st[:, :2] = stand[ok_]
                st[:, 2] = r4.data.root_link_pos_w[ep, 2]
                zz = torch.zeros(len(ep), device=dev)
                st[:, 3:7] = quat_from_euler_xyz(zz, zz, yw[ok_])
                r4.write_root_state_to_sim(st, ep)
                ctrls[1].reset(torch.zeros(n, dtype=torch.bool, device=dev).index_fill_(0, ep, True))
            return int(ok_.sum())

        def release(j, m):
            """--dyn: a withdrawing helper that is clear of the object leaves the field (parked where it started)."""
            wk, rk, trk = ("wd0", "rel0", "t_rel0") if j == 0 else ("wd", "rel", "t_rel")
            m = m & S[wk] & ~S[rk]
            if not bool(m.any()):
                return
            S[rk] |= m
            S[trk] = torch.where(m, torch.full_like(S[trk], t), S[trk])
            ids_ = m.nonzero().flatten()
            st = torch.zeros(len(ids_), 13, device=dev)
            st[:, :3] = S[f"park_p{j}"][ids_]
            st[:, 3:7] = S[f"park_q{j}"][ids_]
            robots[2 + j].write_root_state_to_sim(st, ids_)

        def withdraw(arm, j, instant=False):
            """--dyn: helper j (0: robot 3, 1: robot 4; always the newest robot of the team) stops pushing and walks straight
            out from the object, clear of teammates, until release_dist beyond the object's radius or 8 s; then it leaves
            the field. instant: it leaves at once (diagnostic). The remaining team re-plans its contacts now."""
            return withdraw_lanes(idx_of[arm][~S["done"][idx_of[arm]] & (S["nh"][idx_of[arm]] == j + 1)], j, instant)

        def withdraw_lanes(e_, j, instant=False):
            if len(e_) == 0:
                return 0
            m = torch.zeros(n, dtype=torch.bool, device=dev).index_fill_(0, e_, True)
            wk, twk = ("wd0", "t_wd0") if j == 0 else ("wd", "t_wd")
            S[wk] |= m
            S[twk] = torch.where(m, torch.full_like(S[twk], t), S[twk])
            S[f"h_on{j}"] &= ~m
            S["nh"][e_] = j
            ctrls[j].reset(m)
            if instant:
                release(j, m)
            if j == 1:
                joint_decide(e_, 1)
            else:
                g._reselect_expert(e_)
            return len(e_)

        class Coord:
            def __call__(self, g_, ids_):
                S["nrep"][ids_] += (t >= S["t_dec"][ids_] - 1e-9).float()
                nh_ = S["nh"][ids_]
                for q in (1, 2):
                    joint_decide(ids_[nh_ == q], q)
                if bool((nh_ == 0).any()):
                    g_._reselect_expert(ids_[nh_ == 0])
        g.coordinator = Coord()

        dt = base.step_dt
        steps = int(a.horizon / dt)
        n1, n2 = int(round(a.t1 / dt)), int(round(a.t2 / dt))
        npb = int(round(a.probe_at / dt)) if a.probe_at else n2
        n_mech = int(round(min(DYN) / dt)) if DYN else n2
        pt, yt = 0.10, math.radians(6.0)
        t0 = time.time()
        t = 0.0
        cmon = ContactMonitor(base)
        TS_NAMES = (["live_s"] + [f"fgoal_x_s{q}" for q in range(1, 5)] + [f"prod_s{q}" for q in range(1, 5)]
                    + [f"switch{q}" for q in range(1, 5)] + [f"ctq_x_s{q}" for q in range(1, 5)] + ["progress_m", "yawerr_x_s"]
                    + [f"rr_s{x + 1}{y + 1}" for x, y in RRP] + [f"rr_Ns{x + 1}{y + 1}" for x, y in RRP]
                    + [f"pres_s{q}" for q in range(1, 5)])
        NB = int(math.ceil(a.horizon / a.ts_bin)) + 1
        TS = torch.zeros(n, NB, len(TS_NAMES), device=dev) if a.ts else None
        with torch.no_grad():
            for i in range(steps):
                t = i * dt
                if i == n1:
                    feats[1] = snapshot()
                    if DYN:  # decision arms stay pairs until their decision copies a root into them
                        c_ = branch("k2", ["k3", "k4"])
                        na = sum(add_helper(tw, 0) for tw in ("k3", "k4"))
                    elif ROOTED:
                        c_ = branch("k2", [x for x in ARMS if x != "k2"])
                        na = sum(add_helper(tw, 0) for tw in ARMS if tw != "k2")
                    else:
                        c_ = branch("k2", ["k3", "k3null", "k4", "k2null", "k3b"])
                        na = sum(add_helper(tw, 0) for tw in ("k3", "k3null", "k4"))
                    print(f"  [{mass:g} kg] t1 {t:.1f} s ({c_} tensors per copy): "
                          f"{int(feats[1]['done'][idx_of['k2']].sum())}/{len(base_cases)} ended; robot 3 added in {na}", flush=True)
                if i == n2:
                    feats[2] = snapshot()
                    npl = 0
                    if DYN:
                        nb = 0
                        nc = add_helper("k4", 1)
                    elif WD:
                        branch("k3", ["k3null", "k4", *WARMS])
                        nb = 0
                        nc = sum(add_helper(tw, 1) for tw in ("k4", *WARMS))
                    elif HOLD_TREE:
                        branch("k3", ["k3null", "k4", "k4h"])
                        nb = 0
                        nc = add_helper("k4", 1)
                        npl = add_helper("k4h", 1, hold=True)
                    elif a.place:
                        branch("k3", ["k3null", "k4"])
                        nb = 0
                        nc = add_helper("k4", 1)
                        branch("k4", ["k4p"])  # the same assignment, then only robot 4 moves
                        npl = place4("k4p")
                    else:
                        branch("k2", ["k2null", "k3b"])
                        branch("k3", ["k3null", "k4"])
                        nb = add_helper("k3b", 0)
                        nc = add_helper("k4", 1)
                    print(f"  [{mass:g} kg] t2 {t:.1f} s: robot 3 added in {nb} (k3b), robot 4 in {nc} (k4)"
                          + (f", placed at its stance in {npl} (k4p)" if a.place else "")
                          + (f", joined with incumbents held in {npl} (k4h)" if HOLD_TREE else ""), flush=True)
                if WD and i > n2:
                    w_ = (S["nh"] >= 2) & ~S["wd"] & ~S["done"] & (g.errors()[0] < rw)
                    if bool(w_.any()):
                        S["wd"] |= w_
                        S["t_wd"] = torch.where(w_, torch.full_like(S["t_wd"], t), S["t_wd"])
                        S["h_on1"] &= ~w_
                        S["nh"] = torch.where(w_, torch.ones_like(S["nh"]), S["nh"])
                        ctrls[1].reset(w_)
                        joint_decide(w_.nonzero().flatten(), 1)  # the trio re-plans at once
                for dt_ in DYN:
                    if i != int(round(dt_ / dt)):
                        continue
                    snap = snapshot()
                    nd_ = {}
                    for (dd_, root_), m_ in DYN_ARMS.items():
                        if dd_ != dt_:
                            continue
                        branch(root_, list(m_))
                        isrc = idx_of[root_]
                        for arm_ in m_:
                            ia = idx_of[arm_]
                            for kk_, v_ in (("pre_c0", g.c_idx[:, 0]), ("pre_c1", g.c_idx[:, 1]), ("pre_h0", S["h_idx0"]), ("pre_h1", S["h_idx1"])):
                                S[kk_][ia] = v_[ia].long()
                        for arm_, (x_, r_) in m_.items():
                            ia = idx_of[arm_]
                            S["t_dec"][ia] = t
                            S["rs_dec"][ia] = S["robot_s"][isrc]
                            for kk_ in ["live5", "touch5", "yawdef5", "nrep", "r4_disp"] + [f"{p_}{q}" for q in range(4) for p_ in ("fg5_", "tq5_", "np5_", "sw", "swW")]:
                                S[kk_][ia] = 0.0
                            for kk_, vv_ in snap.items():
                                if kk_ not in DF:
                                    DF[kk_] = torch.full((n,), float("nan"), device=dev)
                                DF[kk_][ia] = vv_[isrc].float()
                            S["d_t2"][ia] = snap["d"][isrc]
                            S["e_t2"][ia] = snap["e_deg"][isrc]
                            if x_ == "rec":
                                nd_[arm_] = add_helper(arm_, 0 if root_ == "k2" else 1)
                            elif x_ == "hold":
                                nd_[arm_] = add_helper(arm_, 1, hold=True)
                            elif x_ == "ghost":
                                nd_[arm_] = add_helper(arm_, 1, ghost=True)
                            elif x_ == "recwd":
                                nd_[arm_] = add_helper(arm_, 1)
                                S["wd_at"][ia] = t + a.recwd_after
                            elif x_ in SW_SCALE:
                                S["swk"][ia] = SW_SCALE[x_]
                                nd_[arm_] = add_helper(arm_, 1)
                            elif x_ in ("wd", "inst"):
                                nd_[arm_] = withdraw(arm_, 1 if root_ == "k4" else 0, instant=x_ == "inst")
                    for (dd_, root_), m_ in DYN_ARMS.items():
                        if dd_ == dt_:
                            for arm_ in m_:
                                ia = idx_of[arm_]
                                for kk_, v_ in (("call_c0", g.c_idx[:, 0]), ("call_c1", g.c_idx[:, 1]), ("call_h0", S["h_idx0"]), ("call_h1", S["h_idx1"])):
                                    S[kk_][ia] = v_[ia].long()
                    print(f"  [{mass:g} kg] decision {t:.1f} s: live roots " + ", ".join(
                        f"{r_} {int((~snap['done'][idx_of[r_]].bool()).sum())}" for r_ in ("k2", "k3", "k4"))
                          + "; " + ", ".join(f"{k_} {v_}" for k_, v_ in nd_.items() if k_.endswith(("0", "inst"))), flush=True)
                if DYN:  # recwd: robot 4, recruited at the decision, walks out --recwd-after s later if still in the team
                    due_ = (S["wd_at"] > 0) & ((S["wd_at"] - t).abs() < dt / 2) & ~S["done"] & (S["nh"] == 2) & ~S["ghost"]
                    if bool(due_.any()):
                        withdraw_lanes(due_.nonzero().flatten(), 1)
                live = ~S["done"]
                act = torch.cat([actors[ag](obs) for ag in PLAN], -1)
                _, e = g.errors()
                e = torch.where(g.symmetry() > 0, e, torch.zeros_like(e))
                acts = [act]
                for j, h in enumerate(HS):
                    hr = robots[2 + j]
                    hp = hr.data.root_link_pos_w[:, :2]
                    mates = torch.stack([robots[k].data.root_link_pos_w[:, :2] for k in range(4) if k != 2 + j], 1)
                    dm = torch.linalg.norm(mates - hp.unsqueeze(1), dim=-1)
                    near = mates[torch.arange(n, device=dev), dm.argmin(-1)]
                    act_h = S[f"h_on{j}"] & S[f"h_has{j}"] & live
                    tw_, ph = ctrls[j](hp, yaw_of(hr.data.root_link_quat_w), g.box_pos()[:, :2], g.contact_frame_yaw(), radius,
                                       S[f"h_p{j}"], S[f"h_n{j}"], g.c_cof, g.goal_xy, e, pre_obj=S[f"h_pre{j}"],
                                       partner_pos=near, active=act_h)
                    S[f"ph{j}"] = ph & act_h
                    a_h = torch.where(act_h.unsqueeze(-1), to_action(tw_), idle.expand(n, 3))
                    if (WD and j == 1) or DYN:  # withdrawn and not yet released: walk straight out, clear of teammates
                        ret = (S["wd0"] & ~S["rel0"] if j == 0 else S["wd"] & ~S["rel"]) & live
                        if bool(ret.any()):
                            out_ = hp - g.box_pos()[:, :2]
                            u_ = out_ / torch.linalg.norm(out_, dim=-1, keepdim=True).clamp(min=1e-3)
                            aw = hp - near
                            dn = torch.linalg.norm(aw, dim=-1, keepdim=True).clamp(min=1e-3)
                            v_w = 0.5 * u_ + torch.clamp(1.0 - dn / 1.2, min=0.0) * aw / dn
                            v_w = v_w * torch.clamp(0.6 / torch.linalg.norm(v_w, dim=-1, keepdim=True).clamp(min=1e-6), max=1.0)
                            yw4 = yaw_of(hr.data.root_link_quat_w)
                            c4, s4 = torch.cos(yw4), torch.sin(yw4)
                            tw_r = torch.stack([(c4 * v_w[:, 0] + s4 * v_w[:, 1]).clamp(*VX),
                                                (-s4 * v_w[:, 0] + c4 * v_w[:, 1]).clamp(*VY), torch.zeros_like(c4)], -1)
                            a_h = torch.where(ret.unsqueeze(-1), to_action(tw_r), a_h)
                    acts.append(a_h)
                for pb_ in (a.probe.split(",") if a.probe and npb <= i <= npb + 2 else ()):
                    psrc, pdst = (idx_of[x_] for x_ in pb_.split(":"))
                    lv = ~S["done"][psrc] & ~S["done"][pdst]
                    A_ = torch.cat(acts, -1)
                    da = (A_[pdst] - A_[psrc]).abs()[lv]
                    od = sorted(((float((v[pdst] - v[psrc]).abs().reshape(len(psrc), -1)[lv].max()), kk_) for kk_, v in obs.items()),
                                reverse=True)[:4]
                    print(f"  [probe {pb_} step {i - npb}] live pairs {int(lv.sum())}; action diff max: pair "
                          f"{float(da[:, :3 * len(PLAN)].max()):.3g}, helpers {float(da[:, 3 * len(PLAN):].max()):.3g}; "
                          f"largest obs diffs {[(k_, round(v_, 6)) for v_, k_ in od]}", flush=True)
                o_, _, _, _, _ = base.step(torch.cat(acts, -1))
                for pb_ in (a.probe.split(",") if a.probe and i - npb in (0, 1, 4, 49, 249, 499) else ()):
                    psrc, pdst = (idx_of[x_] for x_ in pb_.split(":"))
                    lv = ~S["done"][psrc] & ~S["done"][pdst]
                    q_ = lambda x: [round(float(v_), 6) for v_ in torch.quantile(x[lv], torch.tensor([0.5, 0.9, 1.0], device=dev))]  # noqa: E731
                    msg = [f"object {q_(torch.linalg.norm(g.box_pos()[pdst] - g.box_pos()[psrc], dim=-1))}"]
                    for k_, rb in enumerate(robots):
                        msg.append(f"r{k_ + 1} base {q_(torch.linalg.norm(rb.data.root_link_pos_w[pdst] - rb.data.root_link_pos_w[psrc], dim=-1))}"
                                   f" joints {q_((rb.data.joint_pos[pdst] - rb.data.joint_pos[psrc]).abs().max(-1).values)}")
                    print(f"  [probe {pb_} after step {i - npb + 1}] median/p90/max: " + "; ".join(msg), flush=True)
                cmon(i)
                obs = TensorDict({kk: v for kk, v in o_.items() if not kk.startswith("walker_")}, batch_size=[n])
                t = (i + 1) * dt
                pres, prs = present(), pressing()
                f_any = torch.zeros(n, dtype=torch.bool, device=dev)
                for k, ag in enumerate(AGENTS):
                    f_ = falls.fallen(base, asset_name=ag, nominal_height=SPECS[ag].nominal_height) & pres[k] & live
                    S[f"fell{k}"] |= f_
                    S[f"tf{k}"] = torch.where(f_ & torch.isnan(S[f"tf{k}"]), torch.full_like(S[f"tf{k}"], t), S[f"tf{k}"])
                    f_any |= f_
                tip = hb.box_tipped(base) & live & ~f_any
                lost = cm.box_lost(base) & live & ~f_any & ~tip
                d, e2 = g.errors()
                ok = live & ~f_any & ~tip & ~lost
                S["last_d"] = torch.where(ok, d, S["last_d"])
                S["last_e"] = torch.where(ok, e2.abs(), S["last_e"])
                inside = ok & (d < pt) & (e2.abs() < yt)
                S["hold"] = torch.where(inside, S["hold"] + dt, torch.zeros_like(S["hold"]))
                succ = ok & (S["hold"] >= 1.0)
                S["t_succ"] = torch.where(succ, torch.full_like(S["t_succ"], t), S["t_succ"])
                xy, yw_ = g.box_pos()[:, :2], g.contact_frame_yaw()
                al = dt / 2.0
                S["ema_v"] += al * (torch.linalg.norm(xy - S["prev_xy"], dim=-1) / dt - S["ema_v"])
                S["ema_w"] += al * (wrap(yw_ - S["prev_yaw"]).abs() / dt - S["ema_w"])
                S["ema_p"] += al * ((S["prev_d"] - d) / dt - S["ema_p"])
                fsum = sum(torch.linalg.norm(cm.object_force_from(base, ag), dim=-1) * pres[k].float()
                           for k, ag in enumerate(AGENTS))
                S["ema_f"] += al * (fsum - S["ema_f"])
                if i >= n_mech:
                    ug = g.goal_xy - xy
                    ug = ug / torch.linalg.norm(ug, dim=-1, keepdim=True).clamp(min=1e-6)
                    S["live2"] += ok.float() * dt
                    for k, ag in enumerate(AGENTS):
                        F_ = cm.object_force_from(base, ag)
                        w_ = (pres[k] & ok).float() * dt
                        S[f"fg{k}"] += w_ * (F_ * ug).sum(-1)
                        S[f"fa{k}"] += w_ * torch.linalg.norm(F_, dim=-1)
                    # mechanism metrics: corrective yaw torque about the object centre (sign of the remaining folded
                    # yaw error; only where the yaw goal is defined and > 1 deg off), time present without a productive
                    # push (not pressing, or goal-directed force <= 5 N), switches / force / torque / touching in the
                    # first --mech-window s after t2, progress over that window
                    tw_ = t - S["t_dec"]
                    inw = (tw_ >= -1e-9) & (tw_ <= a.mech_window + 1e-9)
                    wf = inw.float()
                    yawdef = (g.symmetry() > 0) & (e2.abs() > math.radians(1.0)) & ok
                    sgn = torch.sign(e2)
                    bpw = g.box_pos()[:, :2]
                    yw0 = g.contact_frame_yaw()
                    c0, s0 = torch.cos(yw0), torch.sin(yw0)
                    rot_ = lambda v: torch.stack([c0 * v[:, 0] - s0 * v[:, 1], s0 * v[:, 0] + c0 * v[:, 1]], -1)  # noqa: E731
                    cpts = [g.contact_world(0)[0], g.contact_world(1)[0], bpw + rot_(S["h_p0"]), bpw + rot_(S["h_p1"])]
                    S["yawdef2"] += yawdef.float() * dt
                    S["live5"] += wf * ok.float() * dt
                    S["touch5"] += wf * (cm.robots_touching(base) > 0).float() * ok.float() * dt
                    S["yawdef5"] += wf * yawdef.float() * dt
                    for k, ag in enumerate(AGENTS):
                        F_ = cm.object_force_from(base, ag)[:, :2]
                        r_ = cpts[k] - bpw
                        tz = r_[:, 0] * F_[:, 1] - r_[:, 1] * F_[:, 0]
                        w_ = (pres[k] & ok).float() * dt
                        fgk = (F_ * ug).sum(-1)
                        S[f"tq{k}"] += w_ * yawdef.float() * tz * sgn
                        idle_ = pres[k] & ok & ~(prs[k] & (fgk > 5.0))
                        S[f"np{k}"] += idle_.float() * dt
                        S[f"fg5_{k}"] += wf * w_ * fgk
                        S[f"tq5_{k}"] += wf * w_ * yawdef.float() * tz * sgn
                        S[f"np5_{k}"] += wf * idle_.float() * dt
                    if i == n2 and not DYN:
                        S["d_t2"], S["e_t2"] = d.clone(), torch.rad2deg(e2.abs())
                    hitw = (tw_ - a.mech_window).abs() < dt / 2
                    S["d_t2w"] = torch.where(hitw, torch.where(ok, d, S["last_d"]), S["d_t2w"])
                    S["e_t2w"] = torch.where(hitw, torch.where(ok, torch.rad2deg(e2.abs()), torch.rad2deg(S["last_e"])), S["e_t2w"])
                if i >= n_mech:
                    inw2 = (t >= S["t_dec"] - 1e-9) & (t - S["t_dec"] <= a.mech_window + 1e-9)
                    for q in range(4):  # switches from the decision to the end of the window
                        S[f"swW{q}"] = torch.where(inw2, S[f"sw{q}"], S[f"swW{q}"])
                prog_step = torch.where(ok, S["prev_d"] - d, torch.zeros_like(d))
                S["prev_xy"], S["prev_yaw"], S["prev_d"] = xy.clone(), yw_.clone(), d.clone()
                better = d < S["best_d"] - 0.05
                S["best_d"] = torch.where(better, d, S["best_d"])
                S["stall"] = torch.where(better, torch.zeros_like(S["stall"]), S["stall"] + dt)
                for j in range(2):
                    arr = S[f"ph{j}"] & ok
                    S[f"h_arr{j}"] = torch.where(arr & torch.isnan(S[f"h_arr{j}"]), torch.full_like(S[f"h_arr{j}"], t),
                                                 S[f"h_arr{j}"])
                for q in range(4):
                    S[f"pres_t{q}"] += (pres[q] & ok).float() * dt
                    S[f"press_t{q}"] += (prs[q] & pres[q] & ok).float() * dt
                S["touch_t"] += (cm.robots_touching(base) > 0).float() * ok.float() * dt
                rr_now = {}
                if a.rr_force:
                    inr_ = ((t - S["t_dec"]) >= -1e-9) & ((t - S["t_dec"]) <= a.mech_window + 1e-9) & (i >= n_mech)
                    for nm_, sn_ in base.scene.sensors.items():
                        mt_ = re.fullmatch(r"robots_touch_(\d)_(\d)", nm_)
                        if mt_ is None:
                            continue
                        qa_, qb_ = int(mt_.group(1)), int(mt_.group(2))
                        fnd_ = (sn_.data.found.view(n, -1) > 0).any(-1) & ok
                        fm_ = torch.linalg.norm(sn_.data.force.view(n, -1, 3).sum(1), dim=-1) * fnd_.float()
                        qa_, qb_ = min(qa_, qb_), max(qa_, qb_)
                        S[f"rr_t{qa_}{qb_}"] += fnd_.float() * dt
                        S[f"rr_J{qa_}{qb_}"] += fm_ * dt
                        S[f"rr_tw{qa_}{qb_}"] += (fnd_ & inr_).float() * dt
                        S[f"rr_Jw{qa_}{qb_}"] += fm_ * inr_.float() * dt
                        rr_now[(qa_, qb_)] = (fnd_, fm_)
                r4p_ = robots[3].data.root_link_pos_w[:, :2]
                first_ = (t - S["t_dec"]).abs() < dt / 2
                S["r4_ref"] = torch.where(first_.unsqueeze(-1), r4p_, S["r4_ref"])
                S["r4_disp"] = torch.where(t > S["t_dec"] + dt / 2,
                                           torch.maximum(S["r4_disp"], torch.linalg.norm(r4p_ - S["r4_ref"], dim=-1)), S["r4_disp"])
                if a.ts:
                    b_ = torch.full((n,), int(t / a.ts_bin + 1e-6), dtype=torch.long, device=dev)
                    inb_ = (b_ >= 0) & (b_ < NB) & ok
                    if bool(inb_.any()):
                        li_, bi_ = inb_.nonzero().flatten(), b_[inb_]
                        ugt = g.goal_xy - xy
                        ugt = ugt / torch.linalg.norm(ugt, dim=-1, keepdim=True).clamp(min=1e-6)
                        yd_ = ((g.symmetry() > 0) & (e2.abs() > math.radians(1.0))).float()
                        sg_ = torch.sign(e2)
                        yw0_ = g.contact_frame_yaw()
                        c0_, s0_ = torch.cos(yw0_), torch.sin(yw0_)
                        rot2 = lambda v: torch.stack([c0_ * v[:, 0] - s0_ * v[:, 1], s0_ * v[:, 0] + c0_ * v[:, 1]], -1)  # noqa: E731
                        cp_ = [g.contact_world(0)[0], g.contact_world(1)[0], xy + rot2(S["h_p0"]), xy + rot2(S["h_p1"])]
                        V_ = torch.zeros(n, len(TS_NAMES), device=dev)
                        V_[:, 0] = dt
                        for k, ag in enumerate(AGENTS):
                            F_ = cm.object_force_from(base, ag)[:, :2]
                            fgk_ = (F_ * ugt).sum(-1)
                            r_ = cp_[k] - xy
                            tz_ = r_[:, 0] * F_[:, 1] - r_[:, 1] * F_[:, 0]
                            w_ = (pres[k] & ok).float() * dt
                            V_[:, 1 + k] = w_ * fgk_
                            V_[:, 5 + k] = (prs[k] & pres[k] & ok & (fgk_ > 5.0)).float() * dt
                            V_[:, 9 + k] = S[f"swa{k}"] - S[f"swa_prev{k}"]
                            V_[:, 13 + k] = w_ * yd_ * tz_ * sg_
                            V_[:, 31 + k] = w_
                        V_[:, 17] = prog_step
                        V_[:, 18] = e2.abs() * dt
                        for p_, (qa_, qb_) in enumerate(RRP):
                            if (qa_, qb_) in rr_now:
                                V_[:, 19 + p_] = rr_now[(qa_, qb_)][0].float() * dt
                                V_[:, 25 + p_] = rr_now[(qa_, qb_)][1] * dt
                        TS.index_put_((li_, bi_), V_[li_], accumulate=True)
                for q_ in range(4):
                    S[f"swa_prev{q_}"] = S[f"swa{q_}"].clone()
                S["live_t"] += ok.float() * dt
                S["h4_s"] += (pres[3] & ok).float() * dt
                reg = ok & (d < a.region) & torch.isnan(S["t_reg"])
                S["t_reg"] = torch.where(reg, torch.full_like(S["t_reg"], t), S["t_reg"])
                for tt in D_AT:
                    if abs(t - tt) < dt / 2:
                        S[f"d{tt}"] = S["last_d"].clone()
                if WD:
                    dr = torch.linalg.norm(robots[3].data.root_link_pos_w[:, :2] - g.box_pos()[:, :2], dim=-1)
                    rl = S["wd"] & ~S["rel"] & ((dr >= radius + a.release_dist) | (t - S["t_wd"] >= 8.0) | S["done"])
                    S["rel"] |= rl
                    S["t_rel"] = torch.where(rl, torch.full_like(S["t_rel"], t), S["t_rel"])
                for j in (range(2) if DYN else ()):
                    wk, rk, twk = ("wd0", "rel0", "t_wd0") if j == 0 else ("wd", "rel", "t_wd")
                    dr = torch.linalg.norm(robots[2 + j].data.root_link_pos_w[:, :2] - g.box_pos()[:, :2], dim=-1)
                    release(j, S[wk] & ~S[rk] & ((dr >= radius + a.release_dist) | (t - S[twk] >= 8.0) | S["done"]))
                S["robot_s"] += ok.float() * dt * sum(p_.float() for p_ in pres)
                for j in f_any.nonzero().flatten().tolist():
                    how[j] = "fell_" + "+".join(ag for k, ag in enumerate(AGENTS) if bool(S[f"fell{k}"][j]))
                for j in tip.nonzero().flatten().tolist():
                    how[j] = "tipped"
                for j in lost.nonzero().flatten().tolist():
                    how[j] = "lost"
                for j in succ.nonzero().flatten().tolist():
                    how[j] = "success"
                end_ = (f_any | tip | lost | succ) & ~S["done"]
                S["t_end"] = torch.where(end_, torch.full_like(S["t_end"], t), S["t_end"])
                S["done"] |= f_any | tip | lost | succ
                if i % 1000 == 0:
                    print(f"  [{mass:g} kg] step {i}/{steps}: live {int((~S['done']).sum())}/{n} ({time.time() - t0:.0f} s)",
                          flush=True)
                if film is not None and (i + 1) % a.film_stride == 0 and t >= dm_ - 4.0 - 1e-6:
                    try:
                        film.record(t, S, pres, prs, [torch.linalg.norm(cm.object_force_from(base, ag), dim=-1)
                                                      for ag in AGENTS], cm.robots_touching(base))
                    except Exception as ex:  # noqa: BLE001  (films never cost the episode data)
                        print(f"  [film] recording off: {ex}", flush=True)
                        film = None
                if i > n2 and bool(S["done"].all()):
                    break
        if feats[2] is None:
            feats[2] = snapshot()
        plan_stats[f"{mass:g}"] = {str(q): {**v, "ms_per_env": 1e3 * v["sec"] / max(v["envs"], 1),
                                            "feasible_rate": v["feasible"] / max(v["envs"], 1)} for q, v in st_.items()}
        print(f"  [{mass:g} kg] joint search: " + "; ".join(
            f"{q} helper(s) {v['calls']} calls, {v['envs']} env-decisions, {1e3 * v['sec'] / max(v['envs'], 1):.2f} ms/env, "
            f"feasible {100 * v['feasible'] / max(v['envs'], 1):.0f}%" for q, v in st_.items()), flush=True)
        def rr_cols(j):
            if not a.rr_force:
                return {}
            return {**{f"rr_s{x + 1}{y + 1}": round(float(S[f"rr_t{x}{y}"][j]), 2) for x, y in RRP},
                    **{f"rr_Ns{x + 1}{y + 1}": round(float(S[f"rr_J{x}{y}"][j]), 1) for x, y in RRP},
                    **{f"rr_s_w{x + 1}{y + 1}": round(float(S[f"rr_tw{x}{y}"][j]), 2) for x, y in RRP},
                    **{f"rr_Ns_w{x + 1}{y + 1}": round(float(S[f"rr_Jw{x}{y}"][j]), 2) for x, y in RRP}}

        def dyn_cols(j, arm):
            if not DYN:
                return {}
            nr_ = lambda x: "" if math.isnan(float(x)) else round(float(x), 4)  # noqa: E731
            inf_ = DYN_INFO.get(arm)
            out_ = {"dec_t": inf_[0] if inf_ else "", "dec_root": inf_[1] if inf_ else arm,
                    "dec_action": inf_[2] if inf_ else "root", "dec_rep": inf_[3] if inf_ else "",
                    "t_withdraw3": nr_(S["t_wd0"][j]), "t_release3": nr_(S["t_rel0"][j]),
                    "robot_s_at_dec": round(float(S["rs_dec"][j]), 2)}
            out_.update({f"x_{k_}": nr_(v_[j]) for k_, v_ in DF.items()})
            return out_

        cms = {**cmon.summary(), "mass": mass, "per_arm_contacts_mean": {
            tw: round(float(cmon.per[idx_of[tw]].mean()) / max(cmon.samples, 1), 2) for tw in ARMS},
            "per_arm_njmax_frac": {tw: round(float(cmon.hits[idx_of[tw]].mean()) / max(cmon.samples, 1), 4) for tw in ARMS}}
        print(f"  [{mass:g} kg] contact pool: {cms}", flush=True)
        with open(out / "contact_monitor.jsonl", "a") as fh_:
            fh_.write(json.dumps(cms) + "\n")
        for j, (arm, o, s, r, k) in enumerate(cases):
            fv = lambda q, key: round(float(feats[q][key][j]), 4)  # noqa: E731
            nanr = lambda x: "" if math.isnan(float(x)) else round(float(x), 2)  # noqa: E731
            rows.append({**cmon.lane(j), **dyn_cols(j, arm), "nconmax": a.nconmax, "walker_noise": a.walker_noise, "lane_rng": a.lane_rng, "arm": arm, "object": o, "mass": mass, "scenario": SCENARIOS[s][0], "rep": r, "task": k,
                         "success": int(how[j] == "success"), "outcome": how[j] or "horizon",
                         "t_success": nanr(S["t_succ"][j]), "t_end": nanr(S["t_end"][j]), "final_pos_err": round(float(S["last_d"][j]), 3),
                         "robots": ROBOTS_OF[arm], "robot_s": round(float(S["robot_s"][j]), 1),
                         "t_add3": nanr(S["t_add3"][j]), "t_add4": nanr(S["t_add4"][j]),
                         "arrive3": nanr(S["h_arr0"][j]), "arrive4": nanr(S["h_arr1"][j]),
                         **{f"pres_s{q + 1}": round(float(S[f"pres_t{q}"][j]), 2) for q in range(4)},
                         **{f"press_frac{q + 1}": (round(float(S[f"press_t{q}"][j] / S[f"pres_t{q}"][j]), 3)
                                                   if float(S[f"pres_t{q}"][j]) > 0 else "") for q in range(4)},
                         **{f"fell_{ag}": int(bool(S[f"fell{q}"][j])) for q, ag in enumerate(AGENTS)},
                         **{f"switches{q + 1}": int(S[f"sw{q}"][j]) for q in range(4)},
                         **{f"t_fall_{ag}": nanr(S[f"tf{q}"][j]) for q, ag in enumerate(AGENTS)},
                         "robots_touch_frac": round(float(S["touch_t"][j] / S["live_t"][j].clamp(min=1e-6)), 3),
                         "scale": a.scale, "obj_radius": round(float(radius[j]), 3), "obj_mass_sim": round(float(obj_mass[j]), 2),
                         "obj_izz": round(float(obj_izz[j]), 3),
                         "t_region": nanr(S["t_reg"][j]), "helper4_s": round(float(S["h4_s"][j]), 1),
                         "live2_s": round(float(S["live2"][j]), 1),
                         **{f"fgoal{q + 1}": round(float(S[f"fg{q}"][j] / S["live2"][j].clamp(min=1e-6)), 1) for q in range(4)},
                         **{f"fabs{q + 1}": round(float(S[f"fa{q}"][j] / S["live2"][j].clamp(min=1e-6)), 1) for q in range(4)},
                         "fgoal_inc": round(float(sum(S[f"fg{q}"][j] for q in range(3)) / S["live2"][j].clamp(min=1e-6)), 1),
                         "place_ok": "" if int(S["pl"][j]) < 0 else int(S["pl"][j]),
                         "place_clear_obj": nanr(S["pl_obj"][j]), "place_clear_robot": nanr(S["pl_rob"][j]),
                         "place_clear_target": nanr(S["pl_tgt"][j]),
                         "place_nearest": "" if int(S["pl"][j]) < 0 else int(S["pl_who"][j]),
                         "t_withdraw": nanr(S["t_wd"][j]), "t_release": nanr(S["t_rel"][j]),
                         "hold_s": a.hold_s if arm == "k4h" or (DYN_INFO.get(arm, (0, 0, ""))[2] == "hold") else "",
                         **{kk_: int(S[kk_][j]) for kk_ in ("pre_c0", "pre_c1", "pre_h0", "pre_h1", "call_c0", "call_c1", "call_h0", "call_h1")},
                         "n_replans_after": int(S["nrep"][j]), "r4_disp_max": round(float(S["r4_disp"][j]), 3),
                         "recwd_at": nanr(S["wd_at"][j]) if float(S["wd_at"][j]) > 0 else "",
                         "ghost": int(bool(S["ghost"][j])), "stop_weight_scale": round(float(S["swk"][j]), 2),
                         "call4": int(bool(S["call4"][j])),
                         **rr_cols(j),
                         "r4_infeasible": int(bool(S["call4"][j]) and not bool(S["h_has1"][j])),
                         **{f"ctq{q + 1}": round(float(S[f"tq{q}"][j] / S["yawdef2"][j].clamp(min=1e-6)), 2) for q in range(4)},
                         **{f"nonprod_s{q + 1}": round(float(S[f"np{q}"][j]), 2) for q in range(4)},
                         "mech_window_s": a.mech_window, "live_w_s": round(float(S["live5"][j]), 2),
                         "touch_frac_w": round(float(S["touch5"][j] / S["live5"][j].clamp(min=1e-6)), 3),
                         **{f"fgoal_w{q + 1}": round(float(S[f"fg5_{q}"][j] / S["live5"][j].clamp(min=1e-6)), 1) for q in range(4)},
                         **{f"ctq_w{q + 1}": round(float(S[f"tq5_{q}"][j] / S["yawdef5"][j].clamp(min=1e-6)), 2) for q in range(4)},
                         **{f"nonprod_w{q + 1}": round(float(S[f"np5_{q}"][j]), 2) for q in range(4)},
                         **{f"switches_w{q + 1}": int(S[f"swW{q}"][j]) for q in range(4)},
                         "d_t2": nanr(S["d_t2"][j]), "d_t2w": nanr(S["d_t2w"][j]),
                         "yawerr_t2": nanr(S["e_t2"][j]), "yawerr_t2w": nanr(S["e_t2w"][j]),
                         **{f"d{tt}": nanr(S[f"d{tt}"][j]) for tt in D_AT},
                         "ended_t1": int(bool(feats[1]["done"][j])), "ended_t2": int(bool(feats[2]["done"][j])),
                         **{f"f1_{key}": fv(1, key) for key in BLIND + INV + AWARE},
                         **{f"f2_{key}": fv(2, key) for key in BLIND + INV + AWARE}})
        if a.ts:
            np.savez_compressed(out / f"timeseries_{mass:g}.npz", ts=TS.cpu().numpy().astype(np.float32),
                                metrics=np.array(TS_NAMES), arm=np.array([c[0] for c in cases]),
                                task=np.array([c[4] for c in cases]), object=np.array([c[1] for c in cases]),
                                scenario=np.array([SCENARIOS[c[2]][0] for c in cases]), rep=np.array([c[3] for c in cases]),
                                t_dec=S["t_dec"].cpu().numpy(), bin_s=a.ts_bin, start_s=0.0, mass=mass)
        sel = [x for x in rows if x["mass"] == mass]
        print(f"[{mass:g} kg] " + "  ".join(f"{arm} {sum(x['success'] for x in sel if x['arm'] == arm)}/"
                                          f"{sum(1 for x in sel if x['arm'] == arm)}" for arm in ARMS)
              + f"  ({time.time() - t_start:.0f} s)", flush=True)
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

    def dump():
        with open(out / "episodes.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        (out / "planner.json").write_text(json.dumps(plan_stats, indent=1))

    for mass in masses:
        run_mass(mass)
        gc.collect()
        torch.cuda.empty_cache()
        dump()  # after every mass, so a later failure keeps the finished masses
        free, total = torch.cuda.mem_get_info()
        print(f"[{mass:g} kg] GPU after release: {(total - free) / 2**30:.1f} of {total / 2**30:.0f} GiB in use", flush=True)

    brng = np.random.default_rng(0)
    key = lambda r_: (r_["object"], r_["mass"], r_["scenario"], r_["rep"])  # noqa: E731
    by = {tw: {key(r_): r_ for r_ in rows if r_["arm"] == tw} for tw in ARMS}

    def ci(v):
        v = np.asarray(v, dtype=float)
        bs = v[brng.integers(0, len(v), (2000, len(v)))].mean(1)
        return 100 * v.mean(), 100 * np.percentile(bs, 2.5), 100 * np.percentile(bs, 97.5)
    PAIRS = ([("k3", "k2"), ("k4", "k3")] if DYN else
             [("k4", "k3"), ("k4h", "k3"), ("k4h", "k4"), ("k3null", "k3")] if HOLD_TREE else
             [("k4", "k3"), *((w, "k3") for w in WARMS), ("k3null", "k3")] if WD else
             [("k4", "k3"), ("k4p", "k3"), ("k4p", "k4"), ("k3null", "k3")] if a.place else
             [("k3b", "k2"), ("k2null", "k2"), ("k4", "k3"), ("k3null", "k3")])
    md = [f"# 2 -> 3 and 3 -> 4 tree: {a.prefix}", "",
          f"Seed {a.seed}, {len(base_cases)} tasks per mass; robot 3 at {a.t1:g} s (k3) or {a.t2:g} s (k3b); robot 4 at "
          f"{a.t2:g} s after robot 3 at {a.t1:g} s (k4). Success over all starts. Nets in pp, 95% paired bootstrap.", "",
          "| mass | " + " | ".join(LEAVES) + " | " + " | ".join(f"{x}-{b}" for x, b in PAIRS)
          + " | press frac robot 3 / 4 (k4) | falls (k4) |",
          "|---|" + "---|" * (len(LEAVES) + len(PAIRS) + 2)]
    summ = {"seed": a.seed, "t1": a.t1, "t2": a.t2, "planner": plan_stats, "by_mass": {}}
    for m in masses + ["all"]:
        ks = [k_ for k_, r_ in by["k2"].items() if m == "all" or r_["mass"] == m]
        y = {tw: np.array([by[tw][k_]["success"] for k_ in ks], dtype=float) for tw in ARMS}
        diffs = {f"{x}-{b}": ci(y[x] - y[b]) for x, b in PAIRS}
        pf = [np.mean([float(by["k4"][k_][f"press_frac{q}"]) for k_ in ks if by["k4"][k_][f"press_frac{q}"] != ""] or [np.nan])
              for q in (3, 4)]
        fl = np.mean([any(by["k4"][k_][f"fell_{ag}"] for ag in AGENTS) for k_ in ks])
        summ["by_mass"][str(m)] = {"success": {tw: 100 * float(y[tw].mean()) for tw in ARMS},
                                   "net": {k_: list(v) for k_, v in diffs.items()}, "press_frac": pf, "falls_k4": float(fl)}
        md.append(f"| {m if m == 'all' else f'{m:g}'} | " + " | ".join(f"{100 * y[tw].mean():.0f}%" for tw in LEAVES) + " | "
                  + " | ".join(f"{v[0]:+.1f} [{v[1]:+.0f}, {v[2]:+.0f}]" for v in diffs.values())
                  + f" | {pf[0]:.2f} / {pf[1]:.2f} | {100 * fl:.0f}% |")
    if a.place:  # entry: requests, joins, clear stances, arrivals, incumbent force; k4p over the clear stances
        md += ["", f"Scale {a.scale:g}. Robot 4 requested in every live k4 / k4p env at t2. joined: the joint search found "
               "a feasible assignment; placed: its stance was clear (k4p); assignment overlaps: R4's stance also overlaps an incumbent's assigned stance, not just where it stands now; arrived: robot 4 pushing (s after t2, median); "
               "incumbent force: robots 1-3, mean goal-directed N from t2 on.", "",
               "| mass | requests | joined | placed (of joined) | not placed: assignment overlaps | arrived k4 / k4p | t arrive k4 / k4p | incumbent force k3 / k4 / k4p "
               "| robot 4 force k4 / k4p | clear stances: k3 / k4 / k4p | k4p-k3 (clear) | k4-k3 (clear) |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for m in masses + ["all"]:
            ks = [k_ for k_, r_ in by["k4"].items() if (m == "all" or r_["mass"] == m) and not r_["ended_t2"]]
            if not ks:
                continue
            f_ = lambda tw, c: np.nanmean([float(by[tw][k_][c]) if by[tw][k_][c] != "" else np.nan for k_ in ks])  # noqa: E731
            jo = [k_ for k_ in ks if by["k4"][k_]["t_add4"] != ""]
            pl = [k_ for k_ in jo if by["k4p"][k_]["place_ok"] == 1]
            npl = [k_ for k_ in jo if by["k4p"][k_]["place_ok"] == 0]
            ov = sum(by["k4p"][k_]["place_clear_target"] != "" and float(by["k4p"][k_]["place_clear_target"]) < 0.05 for k_ in npl)
            ar = {tw: [float(by[tw][k_]["arrive4"]) - a.t2 for k_ in jo if by[tw][k_]["arrive4"] != ""] for tw in ("k4", "k4p")}
            yc = {tw: np.array([by[tw][k_]["success"] for k_ in pl], dtype=float) for tw in LEAVES}
            cl = (ci(yc["k4p"] - yc["k3"]), ci(yc["k4"] - yc["k3"])) if pl else ((np.nan,) * 3,) * 2
            md.append(f"| {m if m == 'all' else f'{m:g}'} | {len(ks)} | {len(jo)} | {len(pl)} | {ov} of {len(npl)} | "
                      f"{len(ar['k4'])} / {len(ar['k4p'])} | {np.median(ar['k4']) if ar['k4'] else np.nan:.1f} / "
                      f"{np.median(ar['k4p']) if ar['k4p'] else np.nan:.1f} | "
                      + " / ".join(f"{f_(tw, 'fgoal_inc'):.0f}" for tw in LEAVES) + " | "
                      + f"{f_('k4', 'fgoal4'):.0f} / {f_('k4p', 'fgoal4'):.0f} | "
                      + " / ".join(f"{100 * yc[tw].mean():.0f}%" if pl else "-" for tw in LEAVES) + " | "
                      + " | ".join(f"{v[0]:+.1f} [{v[1]:+.0f}, {v[2]:+.0f}]" for v in cl) + " |")
    (out / "summary.md").write_text("\n".join(md) + "\n")
    (out / "summary.json").write_text(json.dumps(summ, indent=1))
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
