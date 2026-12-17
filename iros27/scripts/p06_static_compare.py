"""IROS 2027: static vs dynamic dispatchers at the 2 -> 3 decision on the v1 kc trees (CPU).

Identical splits for every predictor: fit on seeds 1001-1003 (train), choose hyperparameters and thresholds on 7100 +
7900 (dev), evaluate once on 8101-8106 (the v1 confirmation seeds, already inspected in v1, so this is a
re-analysis, not a fresh confirmation).

Predictors (every learned one is the same T-learner: two L2 logistic regressions, P(success | x, stay) and
P(success | x, recruit), standardised on train, C in {0.01, 0.1, 1, 10} chosen on dev payoff at cost 0.1;
delta = difference):
  mass only            mass one-hot + log mass
  mass + object        + object one-hot + mass x object
  strong static        + goal one-hot + initial configuration (robot bearings and gaps, recomputed from the seeded
                         placement draw) + mass x goal, object x goal
  stall rule           no model: recruit iff a stall statistic exceeds a threshold (rho = time needed at the current
                         progress rate / time left, or seconds since the last 5 cm); statistic + threshold on dev
  dynamic only         the response features (motion, progress, contact force), no mass or object
  v1 frozen            frozen/k_confirm_2to3.json as published (mass + object + response)
  static + motion      strong static + motion / progress features (no force)
  static + dynamic     strong static + motion / progress + contact force  (the combined predictor)

Metrics on the evaluation seeds (eligible decisions only):
  cost-adjusted        payoff = success - c x calls with the calibrated rule "recruit iff delta > c", c in
                       {0, 0.05, 0.1, 0.2}; also with a threshold tuned on dev
  equal budget         net deliveries per 100 decisions when the top K% by delta recruit (K = 10, 25, 50, 75), fixed
                       hash tie-break, top-K recomputed inside every resample
  within-mass ranking  top-half minus bottom-half recruit gain within each mass (v1 endpoint B)
  prediction           held-out log loss of each arm model
  placebo              every payoff difference recomputed with the restored stay copy in place of recruit
Paired 95% intervals: placement-cluster bootstrap (seed x object x goal x rep, all masses together), 10,000 resamples.

    python iros27/scripts/p06_static_compare.py   ->  iros27/outputs/p06/
"""
from __future__ import annotations

import csv
import json
import math
import random
import sys
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from k_confirm import Model, tasks_of  # noqa: E402
from k_dispatch import BLIND, rho  # noqa: E402

TEN = "cube,long,sphere,cylinder,arch,dumbbell,t_shape,l_shape,u_channel,plus".split(",")
SC = ["A_straight", "B_left", "C_backright", "D_far_turn"]
MASSES = [20.0, 40.0, 60.0, 80.0, 100.0]
TRAIN, DEV, TEST = (1001, 1002, 1003), (7100, 7900), tuple(range(8101, 8107))
COSTS = (0.0, 0.05, 0.1, 0.2)
BUDGETS = (0.10, 0.25, 0.50, 0.75)
CGRID = (0.01, 0.1, 1.0, 10.0)
NB = 10000
SEED = 20261216
OUT = ROOT / "iros27/outputs/p06"
MOTION = ("t", "d", "e_deg", "d0", "speed", "yawrate", "prog_rate", "stall_s", "on1", "on2")


def placements(seed):
    """The robots' initial bearings / gaps per task index, exactly as scripts/chain_branch.py draws them."""
    full = [(o, s, r) for o in TEN for s in range(4) for r in range(3)]
    rng = random.Random(f"{seed}-coop2")
    jit = [[rng.uniform(-10, 10) for _ in range(2)] for _ in full]
    gap = [[rng.uniform(0.3, 0.6) for _ in range(2)] for _ in full]
    hr = random.Random(f"{seed}-helper")
    jh = [hr.uniform(-10, 10) for _ in full]
    return {(o, SC[s], r): jit[k] + gap[k] + [jh[k]] for k, (o, s, r) in enumerate(full)}


PL = {}


def load(seeds):
    ts = [t for t in tasks_of([f"logs/evals/kc-s{s}" for s in seeds]) if t["elig"]]
    for t in ts:
        sd = int(str(t["key"][4]).rsplit("-s", 1)[1])
        if sd not in PL:
            PL[sd] = placements(sd)
        t["seed"] = sd
        t["init"] = PL[sd][(t["object"], t["key"][2], t["key"][3])]
    return ts


def oh(v, levels):
    return [float(v == x) for x in levels]


def feats(t, kind):
    m, o, g = oh(t["mass"], MASSES), oh(t["object"], TEN), oh(t["key"][2], SC)
    mass = m + [math.log(t["mass"])]
    x = t["x2"][2]
    motion = [x[f] for f in MOTION] + [x["d"] / max(x["d0"], 1e-3), math.log(rho(x))]
    force = [x["force"], x["force"] / (x["speed"] + 0.05), math.log(x["force"] + 1.0)]
    mo = list(np.outer(m, o).ravel())
    strong = mass + o + g + t["init"] + mo + list(np.outer(m, g).ravel()) + list(np.outer(o, g).ravel())
    return {"mass only": mass, "mass + object": mass + o + mo, "strong static": strong,
            "dynamic only": motion + force, "static + motion": strong + motion,
            "static + dynamic": strong + motion + force}[kind]


LEARNED = ("mass only", "mass + object", "strong static", "dynamic only", "static + motion", "static + dynamic")


class TLearner:
    def __init__(self, C):
        self.C = C

    def fit(self, X, y0, y1):
        self.sc = StandardScaler().fit(X)
        Z = self.sc.transform(X)
        self.m = [LogisticRegression(C=self.C, max_iter=5000).fit(Z, y) for y in (y0, y1)]
        return self

    def proba(self, X):
        Z = self.sc.transform(X)
        return [m.predict_proba(Z)[:, 1] for m in self.m]


def arrays(ts):
    return (np.array([t["keep"] for t in ts]), np.array([t["add"] for t in ts]), np.array([t["nul"] for t in ts]))


def pay(y0, y1, a, c):
    return (1 - a) * y0 + a * y1 - c * a


def topk(score, h, frac, idx=None):
    """0/1 allocation of the top frac of idx by score (hash tie-break)."""
    idx = np.arange(len(score)) if idx is None else idx
    k = int(round(frac * len(idx)))
    o = np.lexsort((h[idx], -score[idx]))[:k]
    w = np.zeros(len(idx))
    w[o] = 1.0
    return w


def logloss(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())


def within_gap(delta, u, masses):
    gs = []
    for m in MASSES:
        ix = np.flatnonzero(masses == m)
        if len(ix) < 10:
            continue
        top = delta[ix] >= np.median(delta[ix])
        if top.all() or not top.any():
            continue
        gs.append(u[ix][top].mean() - u[ix][~top].mean())
    return float(np.mean(gs))


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    tr, dv, te = load(TRAIN), load(DEV), load(TEST)
    y0r, y1r, _ = arrays(tr)
    y0d, y1d, _ = arrays(dv)
    y0, y1, yn = arrays(te)
    n = len(te)
    u, un = y1 - y0, yn - y0
    masses = np.array([t["mass"] for t in te])
    h = np.array([hash(str(t["key"])) % 1_000_003 for t in te], dtype=float)
    clus = np.array([hash((t["seed"], t["object"], t["key"][2], t["key"][3])) for t in te])
    print(f"train {len(tr)}, dev {len(dv)}, test {n} eligible decisions")

    delta, meta = {}, {}
    for kind in LEARNED:
        Xr, Xd, Xt = (np.array([feats(t, kind) for t in s]) for s in (tr, dv, te))
        best = None
        for C in CGRID:
            p0, p1 = TLearner(C).fit(Xr, y0r, y1r).proba(Xd)
            v = pay(y0d, y1d, (p1 - p0 > 0.1).astype(float), 0.1).mean()
            if best is None or v > best[0] + 1e-12:
                best = (v, C)
        mdl = TLearner(best[1]).fit(Xr, y0r, y1r)
        p0, p1 = mdl.proba(Xt)
        d0_, d1_ = mdl.proba(Xd)
        delta[kind] = p1 - p0
        meta[kind] = {"C": best[1], "n_features": Xr.shape[1], "dev_payoff_c0.1": round(best[0], 5),
                      "test_logloss_stay": round(logloss(p0, y0), 4), "test_logloss_recruit": round(logloss(p1, y1), 4),
                      "dev_delta": d1_ - d0_}
    # v1 frozen, as published
    spec = json.loads((ROOT / "frozen/k_confirm_2to3.json").read_text())
    fm = Model(spec)
    _, dfz, pkz = fm.scores(te, np.random.default_rng(1))
    _, dfz_d, _ = fm.scores(dv, np.random.default_rng(1))
    delta["v1 frozen"] = dfz
    pa = pkz + dfz
    meta["v1 frozen"] = {"C": "frozen (l2 10)", "n_features": 31, "test_logloss_stay": round(logloss(pkz, y0), 4),
                         "test_logloss_recruit": round(logloss(pa, y1), 4), "dev_delta": dfz_d}
    # stall rule: statistic and threshold on dev, per cost; ranking score = the chosen statistic
    stat = {"rho": lambda t: math.log(rho(t["x2"][2])), "stall_s": lambda t: t["x2"][2]["stall_s"]}
    best = None
    for nm, f in stat.items():
        sd = np.array([f(t) for t in dv])
        for c in (0.1,):
            for thr in np.unique(sd):
                v = pay(y0d, y1d, (sd > thr).astype(float), c).mean()
                if best is None or v > best[0]:
                    best = (v, nm, thr)
    st_name = best[1]
    stall_test = np.array([stat[st_name](t) for t in te])
    stall_dev = np.array([stat[st_name](t) for t in dv])
    meta["stall rule"] = {"statistic": st_name, "n_features": 1}
    delta["stall rule"] = stall_test  # a ranking score, not a probability difference
    order = ["mass only", "mass + object", "strong static", "stall rule", "dynamic only", "v1 frozen", "static + motion",
             "static + dynamic"]

    # decisions per model and cost: calibrated rule (delta > c) and dev-tuned threshold
    def thr_on_dev(dd, c):
        cand = np.r_[-np.inf, np.unique(dd), np.inf]
        return cand[int(np.argmax([pay(y0d, y1d, (dd > x).astype(float), c).mean() for x in cand]))]

    A = {}
    for k in order:
        for c in COSTS:
            if k == "stall rule":
                tau = thr_on_dev(stall_dev, c)
                A[(k, "dev-tuned", c)] = (stall_test > tau).astype(float)
                A[(k, "calibrated", c)] = A[(k, "dev-tuned", c)]
            else:
                A[(k, "calibrated", c)] = (delta[k] > c).astype(float)
                A[(k, "dev-tuned", c)] = (delta[k] > thr_on_dev(meta[k]["dev_delta"], c)).astype(float)

    # bootstrap index sets (placement clusters)
    rng = np.random.default_rng(SEED)
    uc = np.unique(clus)
    mem = [np.flatnonzero(clus == c) for c in uc]
    BS = [np.concatenate([mem[j] for j in rng.integers(0, len(uc), len(uc))]) for _ in range(NB)]

    def ci(fn):
        v = np.array([fn(ix) for ix in BS])
        return float(fn(np.arange(n))), float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))

    REF = "strong static"
    rows = []
    for rule in ("calibrated", "dev-tuned"):
        for c in COSTS:
            ref = pay(y0, y1, A[(REF, rule, c)], c)
            for k in order:
                a = A[(k, rule, c)]
                p = pay(y0, y1, a, c)
                d = p - ref
                # placebo: the success part only, with the restored stay copy in place of recruit (the request cost
                # does not cancel when call rates differ, so it is left out of the placebo)
                dn = (a - A[(REF, rule, c)]) * (yn - y0)
                e, lo, hi = ci(lambda ix: 100 * d[ix].mean())
                ep, lop, hip = ci(lambda ix: 100 * dn[ix].mean()) if k != REF else (0.0, 0.0, 0.0)
                rows.append({"metric": f"payoff ({rule} rule)", "cost": c, "predictor": k,
                             "payoff": round(float(p.mean()), 5), "call_rate_pct": round(100 * a.mean(), 2),
                             "success_pct": round(100 * float(((1 - a) * y0 + a * y1).mean()), 2),
                             "rescues": int((a * (u > 0)).sum()), "disruptions": int((a * (u < 0)).sum()),
                             "vs_strong_static_pp": round(e, 3), "ci_lo": round(lo, 3), "ci_hi": round(hi, 3),
                             "placebo_vs_strong_static_pp": round(ep, 3), "placebo_lo": round(lop, 3),
                             "placebo_hi": round(hip, 3), "note": "placebo = success part only, sham in place of recruit"})
    # equal budget: top-K recomputed inside each resample
    for b in BUDGETS:
        for k in order:
            def net(ix, k=k, which=u):
                return 100 * (topk(delta[k], h, b, ix) * which[ix]).sum() / len(ix)

            def diff(ix, k=k, which=u):
                return net(ix, k, which) - net(ix, REF, which)

            e0 = net(np.arange(n))
            e, lo, hi = ci(diff) if k != REF else (0.0, 0.0, 0.0)
            ep, lop, hip = ci(lambda ix: diff(ix, k, un)) if k != REF else (0.0, 0.0, 0.0)
            rows.append({"metric": "equal budget: net deliveries per 100 decisions", "cost": f"top {int(100 * b)}%",
                         "predictor": k, "payoff": round(e0, 3), "call_rate_pct": round(100 * b, 1),
                         "vs_strong_static_pp": round(e, 3), "ci_lo": round(lo, 3), "ci_hi": round(hi, 3),
                         "placebo_vs_strong_static_pp": round(ep, 3), "placebo_lo": round(lop, 3), "placebo_hi": round(hip, 3)})
    # within-mass ranking gap (each predictor, own CI) and vs strong static
    for k in order:
        e, lo, hi = ci(lambda ix, k=k: 100 * within_gap(delta[k][ix], u[ix], masses[ix]))
        d_, dlo, dhi = ci(lambda ix, k=k: 100 * (within_gap(delta[k][ix], u[ix], masses[ix])
                                                - within_gap(delta[REF][ix], u[ix], masses[ix]))) if k != REF else (0, 0, 0)
        ep, lop, hip = ci(lambda ix, k=k: 100 * within_gap(delta[k][ix], un[ix], masses[ix]))
        rows.append({"metric": "within-mass top-half minus bottom-half recruit gain (pp)", "cost": "", "predictor": k,
                     "payoff": round(e, 3), "ci_lo": round(lo, 3), "ci_hi": round(hi, 3),
                     "vs_strong_static_pp": round(d_, 3), "placebo_vs_strong_static_pp": round(ep, 3),
                     "placebo_lo": round(lop, 3), "placebo_hi": round(hip, 3),
                     "note": f"own CI in ci_lo/ci_hi; difference vs strong static CI [{dlo:.2f}, {dhi:.2f}]; placebo = own gap with sham"})
    keys = []
    for r in rows:
        keys += [k_ for k_ in r if k_ not in keys]
    with open(OUT / "static_vs_dynamic.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    with open(OUT / "models.json", "w") as f:
        json.dump({k: {kk: vv for kk, vv in v.items() if kk != "dev_delta"} for k, v in meta.items()}, f, indent=1, default=str)
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "dev_delta"} for k, v in meta.items()}, indent=0, default=str))
    for r in rows:
        if r["cost"] in (0.1, "top 10%", "top 25%", "") or r["metric"].startswith("within"):
            if r["metric"].startswith("payoff (dev"):
                continue
            print(f"{r['metric'][:22]:22} {str(r['cost']):8} {r['predictor']:17} {r['payoff']:>9} calls {r.get('call_rate_pct', '')!s:>6} "
                  f"vs SS {r['vs_strong_static_pp']:+.2f} [{r['ci_lo']:+.2f}, {r['ci_hi']:+.2f}]  placebo {r['placebo_vs_strong_static_pp']:+.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
