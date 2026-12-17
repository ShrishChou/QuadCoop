"""IROS 2027 plan, step 01: reproduce every number the paper / docs derive from the committed kc trees.

CPU only, reads evals/kc-s*/episodes.csv (committed) and frozen/k_confirm_2to3.json. Nothing is refitted.

    python iros27/scripts/p01_reproduce.py --out iros27/outputs/p01

Writes
  reproduction.csv      one row per reported claim: reported value, recomputed unrounded value, numerator,
                        denominator, resampling unit, match flag
  kc_counts.csv         starts / eligible / pre-decision terminal reason per seed x mass (the 3,600 / 3,388 / 212)
  kc_cluster_ci.csv     Table V endpoints with the original i.i.d. task bootstrap (4,000) next to a placement-cluster
                        bootstrap (10,000, cluster = seed x object x goal x rep, which is shared by all five masses),
                        per-seed estimates and leave-one-seed-out
  kc_decisions.csv      one row per eligible confirmation decision (paired outcomes, frozen scores), for later steps
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from k_confirm import PRIMARY, Model, alloc, tasks_of, within_gap  # noqa: E402

TRAIN = [f"logs/evals/kc-s{s}" for s in (1001, 1002, 1003)]
VAL = [f"logs/evals/kc-s{s}" for s in (7100, 7900)]
TEST = [f"logs/evals/kc-s{s}" for s in (8101, 8102, 8103, 8104, 8105, 8106)]
FROZEN = ROOT / "frozen/k_confirm_2to3.json"
FROZEN_SHA = "55451fd2121ba87811457b8b5d2088cfa24d08cf387159a842d4d83333fa12c4"
ANALYSIS_SEED = 20261215


def rows_of(d):
    return list(csv.DictReader(open(ROOT / d / "episodes.csv")))


def seed_of(key):
    return int(str(key[4]).rsplit("-s", 1)[1])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="iros27/outputs/p01")
    a = ap.parse_args()
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    rep: list[dict] = []

    def claim(cid, source, what, reported, value, num="", den="", unit="", tol=0.0501, note=""):
        if reported in ("", None):
            match = ""
        elif isinstance(value, str):
            match = "yes" if str(reported) == value else "NO"
        else:
            match = "yes" if abs(float(reported) - float(value)) <= tol else "NO"
        rep.append({"claim_id": cid, "source": source, "quantity": what, "reported": reported,
                    "recomputed": f"{value:.6g}" if isinstance(value, float) else value,
                    "numerator": num, "denominator": den, "resampling_unit": unit, "match": match, "note": note})

    # ---- provenance of the frozen dispatcher
    sha = hashlib.sha256(FROZEN.read_bytes()).hexdigest()
    claim("F1", "commit ec5dfd3 message", "sha256 of frozen/k_confirm_2to3.json", FROZEN_SHA[:12], sha[:12], note="re-running k_confirm.py freeze on the committed train/val trees regenerates this file byte for byte")
    rep[-1]["match"] = "yes" if sha == FROZEN_SHA else "NO"
    spec = json.loads(FROZEN.read_text())
    m = Model(spec)

    # ---- counts (3,600 starts, 3,388 eligible, 212 other by terminal reason)
    cnt = []
    reasons = Counter()
    for d in TEST:
        for r in rows_of(d):
            if r["arm"] != "k2a":
                continue
            why = "eligible" if r["ended_t2"] == "0" else ("delivered_before_t2" if r["outcome"] == "success"
                                                          else f"fall_before_t2:{r['outcome'].replace('fell_', '')}")
            reasons[(d.rsplit("-s", 1)[1], r["mass"], why)] += 1
    for (s, mass, why), v in sorted(reasons.items()):
        cnt.append({"seed": s, "mass": mass, "status": why, "n": v})
    with open(out / "kc_counts.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["seed", "mass", "status", "n"])
        w.writeheader()
        w.writerows(cnt)
    tot = Counter()
    for (_, _, why), v in reasons.items():
        tot[why.split(":")[0]] += v
    nstart = sum(tot.values())
    claim("N1", "paper VIII-E", "starts on six fresh seeds", 3600, nstart, tol=0)
    claim("N2", "paper VIII-E", "eligible pair decisions at 20 s", 3388, tot["eligible"], tol=0)
    claim("N3", "derived", "other starts (3600 - 3388)", 212, nstart - tot["eligible"], tol=0,
          note=f"delivered before 20 s: {tot['delivered_before_t2']}; fall before 20 s: {tot['fall_before_t2']}")

    # ---- the confirmation decisions
    allt = tasks_of(TEST)
    te = [t for t in allt if t["elig"]]
    n = len(te)
    rng = np.random.default_rng(1)
    S, delta, pk = m.scores(te, rng)
    keep, add, nul = (np.array([t[k] for t in te]) for k in ("keep", "add", "nul"))
    u = add - keep
    masses = np.array([t["mass"] for t in te])
    seeds = np.array([seed_of(t["key"]) for t in te])
    clus = np.array([hash((seed_of(t["key"]), t["key"][0], t["key"][2], t["key"][3])) for t in te])
    base = spec["baseline"]

    # paired outcome classes
    resc, disr = int(((keep == 0) & (add == 1)).sum()), int(((keep == 1) & (add == 0)).sum())
    both, neither = int(((keep == 1) & (add == 1)).sum()), int(((keep == 0) & (add == 0)).sum())
    claim("P1", "plan step 03 check", "rescue + disruption + both + neither = eligible", n, resc + disr + both + neither,
          tol=0, note=f"rescue {resc}, disruption {disr}, both succeed {both}, both fail {neither}")
    claim("P2", "plan step 03 check", "mean(recruit - stay) = rescue rate - disruption rate (pp)",
          f"{100 * (resc - disr) / n:.6f}", 100 * u.mean(), resc - disr, n, tol=1e-5)
    claim("P3", "docs k_dispatch (phantom helper)", "eligible k3 leaves where robot 3 never activated", 144,
          int(sum(1 for d in TEST for r in rows_of(d) if r["arm"] == "k3" and r["ended_t2"] == "0" and r["t_add3"] == "")),
          tol=0)

    # ---- Table V and the VIII-E text
    W = {k: alloc(S[k], spec["budget"]) for k in S}
    calls = W[PRIMARY].sum()
    dA = (W[PRIMARY] - W[base]) * u * n / calls
    gB = within_gap(delta, u, masses, spec["masses"])
    mt = np.array([spec["mass_uplift"][f"{t['mass']:g}"] > spec["cost"] for t in te], dtype=float)
    ask = (delta > spec["tau"]).astype(float)
    pay = lambda Wk: keep + Wk * u - spec["cost"] * Wk  # noqa: E731
    dC = pay(ask) - pay(mt)
    claim("T5a", "paper Table V row 1 / docs endpoint A", "extra deliveries per 100 requests vs mass+object, 10% budget",
          3.1, 100 * dA.mean(), f"{(W[PRIMARY] * u).sum() - (W[base] * u).sum():.4f}", f"{calls:.4f} calls",
          "task (i.i.d.)", note="numerator = net deliveries primary - baseline; boundary ties share weight")
    claim("T5b", "paper Table V row 2 / docs endpoint B", "within-mass top-half minus bottom-half helper gain (pp)",
          11.9, 100 * gB, "", n, "task within mass (i.i.d.)",
          note="split is within MASS only (not mass x shape); delta itself uses object identity and mass as inputs; "
               "top half = delta >= within-mass median (ties go to top)")
    claim("T5c", "paper Table V row 3 / docs endpoint C", "payoff vs mass rule per 100 decisions, cost 0.1",
          1.5, 100 * dC.mean(), f"{dC.sum():.4f}", n, "task (i.i.d.)")
    claim("E1", "paper VIII-E", "ask-rule call rate (%)", 49, 100 * ask.mean(), int(ask.sum()), n, tol=0.5)
    claim("E2", "paper VIII-E", "mass-rule call rate (%)", 80, 100 * mt.mean(), int(mt.sum()), n, tol=0.5)
    sa, sm = keep + ask * u, keep + mt * u
    claim("E3", "paper VIII-E", "success, eligible, ask rule (%)", 63.4, 100 * sa.mean(), int(sa.sum()), n)
    claim("E4", "paper VIII-E", "success, eligible, mass rule (%)", 65.0, 100 * sm.mean(), int(sm.sum()), n)
    claim("E5", "docs k_dispatch", "net deliveries per 100 calls, ask rule", 20.2, 100 * (ask * u).sum() / ask.sum(),
          int((ask * u).sum()), int(ask.sum()))
    claim("E6", "docs k_dispatch", "net deliveries per 100 calls, mass rule", 14.3, 100 * (mt * u).sum() / mt.sum(),
          int((mt * u).sum()), int(mt.sum()))
    claim("E7", "docs k_dispatch", "payoff: always recruit minus ask rule (pp)", -3.3,
          100 * (pay(np.ones(n)) - pay(ask)).mean(), "", n)
    claim("E8", "docs k_dispatch", "payoff: always stay minus ask rule (pp)", -5.0,
          100 * (pay(np.zeros(n)) - pay(ask)).mean(), "", n)
    Wf, Wr = W["most likely to fail"], W["random"]
    claim("E9", "docs k_dispatch", "most likely to fail: net per 100 calls at 10%", 8.0, 100 * (Wf * u).sum() / Wf.sum(),
          f"{(Wf * u).sum():.3f}", f"{Wf.sum():.1f}")
    claim("E10", "docs k_dispatch", "random: net per 100 calls at 10%", 11.7, 100 * (Wr * u).sum() / Wr.sum(),
          f"{(Wr * u).sum():.3f}", f"{Wr.sum():.1f}")
    claim("E11", "docs k_dispatch", "most likely to fail: rescues among its calls", 27, float((Wf * (u > 0)).sum()),
          tol=0.5)
    claim("E12", "docs k_dispatch", "robot 3 for every eligible pair: mean gain (pp)", "", 100 * u.mean(), resc - disr, n)
    claim("E13", "docs k_dispatch", "k2null placebo of always-recruit (pp)", "", 100 * (nul - keep).mean(),
          int((nul - keep).sum()), n, note="stay-vs-restored-stay sham, see step 02")


    # phantom-helper decisions (robot 3 called, no feasible assignment, never activated; team counted as three)
    phk = {(r["object"], float(r["mass"]), r["scenario"], int(r["rep"]), d) for d in TEST for r in rows_of(d)
           if r["arm"] == "k3" and r["ended_t2"] == "0" and r["t_add3"] == ""}
    ph = np.array([t["key"] in phk for t in te])
    claim("P4", "docs k_dispatch correction", "robot 3 effect in phantom decisions (pp)", 5.6, 100 * u[ph].mean(),
          int(u[ph].sum()), int(ph.sum()), note="these 144 recruit leaves never had a third robot")
    claim("P5", "derived", "robot 3 effect excluding phantom decisions (pp)", "", 100 * u[~ph].mean(), int(u[~ph].sum()),
          int((~ph).sum()))
    # development tree table (docs k_dispatch 'The tree', test seeds 7100 + 7900, success over all starts)
    dev = tasks_of(VAL)
    for mass, rv in ((20, 9.6), (40, 5.0), (60, 2.9), (80, 24.6), (100, 8.8)):
        ys = np.array([t["y"] for t in dev if t["mass"] == mass])
        claim(f"D{mass}", "docs k_dispatch 'The tree'", f"k3 - k2a at {mass} kg, seeds 7100+7900, all starts (pp)", rv,
              100 * (ys[:, 3] - ys[:, 2]).mean(), int((ys[:, 3] - ys[:, 2]).sum()), len(ys), "task")

    # ---- placement-cluster bootstrap, per-seed, leave-one-seed-out (sensitivity; not in v1)
    B = 10000
    r2 = np.random.default_rng(ANALYSIS_SEED)
    uc = np.unique(clus)
    members = {c: np.flatnonzero(clus == c) for c in uc}

    def stats(idx):
        Wp, Wb = alloc(S[PRIMARY][idx], spec["budget"]), alloc(S[base][idx], spec["budget"])
        a_ = ((Wp - Wb) * u[idx]).sum() / max(Wp.sum(), 1e-9)
        # B is recomputed with the within-mass split on the resample, as in the original
        b_ = within_gap(delta[idx], u[idx], masses[idx], spec["masses"])
        c_ = dC[idx].mean()
        return 100 * a_, 100 * b_, 100 * c_

    point = stats(np.arange(n))
    bs = []
    for _ in range(B):
        pick = r2.choice(uc, len(uc), replace=True)
        bs.append(stats(np.concatenate([members[c] for c in pick])))
    bs = np.array(bs)
    rows = []
    for j, ep in enumerate(("A", "B", "C")):
        lo, hi = np.percentile(bs[:, j], [2.5, 97.5])
        per_seed = {int(s): stats(np.flatnonzero(seeds == s))[j] for s in np.unique(seeds)}
        loso = {int(s): stats(np.flatnonzero(seeds != s))[j] for s in np.unique(seeds)}
        rows.append({"endpoint": ep, "estimate": round(float(point[j]), 4), "cluster_lo": round(float(lo), 4), "cluster_hi": round(float(hi), 4),
                     "n_clusters": len(uc), "n_resamples": B, "analysis_seed": ANALYSIS_SEED,
                     "per_seed": json.dumps({k: round(float(v), 3) for k, v in per_seed.items()}),
                     "leave_one_seed_out_min": round(float(min(loso.values())), 3),
                     "leave_one_seed_out_max": round(float(max(loso.values())), 3)})
    with open(out / "kc_cluster_ci.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    # ---- one row per eligible decision (for steps 03-04)
    with open(out / "kc_decisions.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["decision_id", "seed", "object", "mass", "goal", "rep", "stay", "recruit", "stay_sham", "delta",
                    "p_stay", "rank_mass", "rank_mass_object", "ask", "mass_rule"])
        for i, t in enumerate(te):
            o, mass, g, r_, _ = t["key"]
            w.writerow([f"kc-s{seeds[i]}|{o}|{mass:g}|{g}|{r_}|t20|k2", seeds[i], o, f"{mass:g}", g, r_, int(keep[i]),
                        int(add[i]), int(nul[i]), f"{delta[i]:.6f}", f"{pk[i]:.6f}", S["mass"][i], S["mass + object"][i],
                        int(ask[i]), int(mt[i])])

    with open(out / "reproduction.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rep[0]))
        w.writeheader()
        w.writerows(rep)
    for r in rep:
        print(f"{r['claim_id']:5} {r['match']:3} reported {str(r['reported']):>10}  recomputed {r['recomputed']:>12}  "
              f"{r['numerator']}/{r['denominator']}  {r['quantity']}")
    print()
    for r in rows:
        print(r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
