"""IROS 2027 plan, step 02 (part 1, CPU): what the committed kc trees already say about restore-and-stay shams.

Every kc tree carries two shams: k1null = k1 copied at t1 = 8 s, k2null = k2a copied at t2 = 20 s. The source lane
(k1 / k2a) continues uninterrupted; the copy is a restore into another batch lane. Both then run the same policy, so
any disagreement is simulator / restore variability. Recruit/recruit shams do not exist in these trees (step 02
part 2 runs them).

    python iros27/scripts/p02_sham_existing.py   ->  iros27/outputs/p02/replay_audit_existing.csv

Per transition x seed group x mass: decisions; both-succeed / both-fail; flips 1->0 and 0->1 (source -> sham);
outcome disagreement; net difference; mean |time-to-goal difference| where both succeed; mean |final position
error difference|. Paired 95% interval of the net difference by placement-cluster bootstrap (10,000).
"""
from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
GROUPS = {"train": (1001, 1002, 1003), "dev": (7100, 7900), "confirm": (8101, 8102, 8103, 8104, 8105, 8106)}
PAIRS = {"t1_solo_stay (k1 vs k1null)": ("k1", "k1null", "ended_t1"),
         "t2_pair_stay (k2a vs k2null)": ("k2a", "k2null", "ended_t2")}


def f(x):
    return float(x) if x not in ("", None) else np.nan


def main() -> int:
    rows_out = []
    rng = np.random.default_rng(20261215)
    for gname, seeds in GROUPS.items():
        tw = defaultdict(dict)
        for s in seeds:
            for r in csv.DictReader(open(ROOT / f"evals/kc-s{s}/episodes.csv")):
                tw[(s, r["object"], r["mass"], r["scenario"], r["rep"])][r["arm"]] = r
        for tname, (src, sham, endcol) in PAIRS.items():
            recs = []
            for k, t in tw.items():
                if src not in t or sham not in t or t[src][endcol] != "0":
                    continue
                a, b = t[src], t[sham]
                recs.append(dict(seed=k[0], cl=(k[0], k[1], k[3], k[4]), mass=float(k[2]), ya=int(a["success"]),
                                 yb=int(b["success"]), ta=f(a["t_success"]), tb=f(b["t_success"]),
                                 ea=f(a["final_pos_err"]), eb=f(b["final_pos_err"]),
                                 fa=a["outcome"].startswith("fell"), fb=b["outcome"].startswith("fell")))
            for mass in ["all"] + sorted({r["mass"] for r in recs}):
                R = [r for r in recs if mass == "all" or r["mass"] == mass]
                ya, yb = np.array([r["ya"] for r in R]), np.array([r["yb"] for r in R])
                n = len(R)
                d = yb - ya
                bothok = (ya == 1) & (yb == 1)
                dt = np.abs(np.array([r["tb"] - r["ta"] for r in R]))[bothok]
                de = np.abs(np.array([r["eb"] - r["ea"] for r in R]))
                fall_dis = np.mean([r["fa"] != r["fb"] for r in R])
                cl = np.array([hash(r["cl"]) for r in R])
                uc = np.unique(cl)
                mem = {c: np.flatnonzero(cl == c) for c in uc}
                bs = [d[np.concatenate([mem[c] for c in rng.choice(uc, len(uc))])].mean() for _ in range(10000)]
                lo, hi = np.percentile(bs, [2.5, 97.5])
                rows_out.append({
                    "transition": tname, "seeds": gname, "mass": mass, "decisions": n,
                    "both_succeed": int(bothok.sum()), "both_fail": int(((ya == 0) & (yb == 0)).sum()),
                    "flip_src1_sham0": int(((ya == 1) & (yb == 0)).sum()), "flip_src0_sham1": int(((ya == 0) & (yb == 1)).sum()),
                    "disagreement_pct": round(100 * (ya != yb).mean(), 2), "net_sham_minus_src_pp": round(100 * d.mean(), 2),
                    "net_ci_lo": round(100 * lo, 2), "net_ci_hi": round(100 * hi, 2),
                    "fall_status_disagreement_pct": round(100 * fall_dis, 2),
                    "median_abs_time_to_goal_diff_s_both_succeed": round(float(np.median(dt)), 2) if len(dt) else "",
                    "p90_abs_time_to_goal_diff_s": round(float(np.percentile(dt, 90)), 2) if len(dt) else "",
                    "median_abs_final_pos_err_diff_m": round(float(np.nanmedian(de)), 4),
                    "n_clusters": len(uc)})
    out = ROOT / "iros27/outputs/p02/replay_audit_existing.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows_out[0]))
        w.writeheader()
        w.writerows(rows_out)
    for r in rows_out:
        if r["mass"] == "all" or r["seeds"] == "confirm":
            print({k: r[k] for k in ("transition", "seeds", "mass", "decisions", "flip_src1_sham0", "flip_src0_sham1",
                                     "disagreement_pct", "net_sham_minus_src_pp", "net_ci_lo", "net_ci_hi",
                                     "median_abs_time_to_goal_diff_s_both_succeed")})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
