"""IROS 2027 step 02 (part 2): replay_audit.csv from tree23.py audit runs.

    python iros27/scripts/p02_replay_analyze.py --runs logs/evals/qc-p02-dbg-* --out iros27/outputs/p02/replay_audit.csv

Per run (lane_rng, branch order, lane shuffle) x comparison x mass:
  outcome comparisons over eligible tasks (src still running at t2):
    src vs stay0     uninterrupted vs restore-and-stay, same random stream
    stay0 vs stay0b  two restores on the same stream (restore + GPU noise only)
    stay0 vs stay1   two restores on different streams (a genuine repeat)
    rec0 vs rec1     recruit / recruit repeat
    stay_r vs rec_r  the treatment comparison, per repeat (for scale)
  -> decisions, flips each way, disagreement, net difference, median |time-to-goal difference| when both succeed
  state checks for each copy vs its src lane (stay copies on the src stream): max obs difference right after the copy,
  first-step action difference, object drift at 1 step / 0.1 / 1 / 5 / 10 s, share diverged (> 1e-5 m) by 1 step and
  by 1 s, planner-assignment mismatch within 1 s.
"""
from __future__ import annotations

import argparse
import csv
import glob
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
COMPS = (("src", "stay0"), ("stay0", "stay0b"), ("stay0", "stay1"), ("rec0", "rec0b"), ("rec0", "rec1"), ("stay0", "rec0"),
         ("stay1", "rec1"))


def f(x):
    return float(x) if x not in ("", None) else np.nan


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    dirs = sorted({d for pat in a.runs for d in glob.glob(str(ROOT / pat) if not Path(pat).is_absolute() else pat)})
    out = []
    for d in dirs:
        p = Path(d) / "episodes.csv"
        if not p.exists():
            print(f"skip {d}: no episodes.csv")
            continue
        rows = list(csv.DictReader(open(p)))
        cfg = {k: rows[0].get(k, "") for k in ("seed", "lane_rng", "branch_order", "shuffle_lanes")}
        tw = defaultdict(dict)
        for r in rows:
            tw[(r["mass"], r["task"])][r["arm"]] = r
        arms = {r["arm"] for r in rows}
        masses = sorted({r["mass"] for r in rows}, key=float)
        for m in masses + ["all"]:
            T = [t for (mm, _), t in tw.items() if (m == "all" or mm == m) and t["src"]["ended_t2"] == "0"]
            base = {"run": Path(d).name, **cfg, "mass": m, "eligible": len(T)}
            for x, y in COMPS:
                if x not in arms or y not in arms or not T:
                    continue
                ya = np.array([int(t[x]["success"]) for t in T])
                yb = np.array([int(t[y]["success"]) for t in T])
                both = (ya == 1) & (yb == 1)
                dt = np.abs(np.array([f(t[y]["t_success"]) - f(t[x]["t_success"]) for t in T]))[both]
                out.append({**base, "kind": "outcome", "comparison": f"{x} vs {y}",
                            "flip_1to0": int(((ya == 1) & (yb == 0)).sum()), "flip_0to1": int(((ya == 0) & (yb == 1)).sum()),
                            "disagreement_pct": round(100 * (ya != yb).mean(), 2), "net_pp": round(100 * (yb - ya).mean(), 2),
                            "median_abs_dt_success_s": round(float(np.median(dt)), 3) if len(dt) else ""})
            for arm in sorted(arms - {"src"}):
                C = [t[arm] for t in T]
                if not C:
                    continue
                col = lambda k: np.array([f(c.get(k)) for c in C])  # noqa: E731
                od1, tdiv = col("obj_dev_1step"), col("t_div_s")
                rec = {**base, "kind": "state", "comparison": f"src vs {arm}",
                       "max_obs_dev0": float(np.nanmax(col("obs_dev0"))), "max_act_dev1": float(np.nanmax(col("act_dev1"))),
                       "share_diverged_1step_pct": round(100 * float(np.mean(od1 > 1e-5)), 2),
                       "share_diverged_1s_pct": round(100 * float(np.mean(tdiv <= 1.0 + 1e-9)), 2),
                       "assign_mismatch_1s_pct": round(100 * float(np.nanmean(col("assign_mm_1s"))), 2),
                       "t1_same_task_lanes_differ_pct": round(100 * float(np.nanmean(col("t1_obj_dev") > 0)), 2)
                       if "t1_obj_dev" in C[0] else "",
                       "t1_same_task_obj_dev_median_m": float(np.nanmedian(col("t1_obj_dev"))) if "t1_obj_dev" in C[0] else ""}
                for nm in ("1step", "0p1s", "1s", "5s", "10s"):
                    v = col(f"obj_dev_{nm}")
                    rec[f"obj_dev_{nm}_median_m"] = float(np.nanmedian(v)) if np.isfinite(v).any() else ""
                    rec[f"obj_dev_{nm}_p90_m"] = float(np.nanpercentile(v, 90)) if np.isfinite(v).any() else ""
                out.append(rec)
    keys = []
    for r in out:
        keys += [k for k in r if k not in keys]
    p = ROOT / a.out
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(out)
    for r in out:
        if r["mass"] == "all":
            print({k: v for k, v in r.items() if v not in ("", None)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
