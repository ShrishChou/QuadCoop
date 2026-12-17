"""IROS 2027 step 01: a v1 kc tree re-run in the rebuilt environment against the committed tree of the same seed.

    python iros27/scripts/p01_compare_rerun.py --committed evals/kc-s8101 --rerun logs/evals/qc-p01-rerun-kc-s8101 \
        --out iros27/outputs/p01/rerun_vs_committed_s8101.csv

Per arm and mass: success in each run, task-level agreement, and the two key paired effects (k3 - k2a over eligible
pairs; k2null - k2a). Bitwise equality is not expected (GPU solver); agreement up to t2 is (identical code and seeds),
and the eligible sets should nearly coincide.
"""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def load(d):
    rows = defaultdict(dict)
    for r in csv.DictReader(open(ROOT / d / "episodes.csv")):
        rows[(r["object"], float(r["mass"]), r["scenario"], int(r["rep"]))][r["arm"]] = r
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--committed", required=True)
    ap.add_argument("--rerun", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    A, B = load(a.committed), load(a.rerun)
    keys = sorted(set(A) & set(B))
    out = []
    masses = sorted({k[1] for k in keys})
    for m in masses + ["all"]:
        ks = [k for k in keys if m == "all" or k[1] == m]
        for arm in ("k1", "k2a", "k2null", "k3", "k1null", "k2b"):
            ya = np.array([int(A[k][arm]["success"]) for k in ks])
            yb = np.array([int(B[k][arm]["success"]) for k in ks])
            out.append({"mass": m, "quantity": f"success {arm}", "committed": round(100 * ya.mean(), 2),
                        "rerun": round(100 * yb.mean(), 2), "n": len(ks), "task_agreement_pct": round(100 * (ya == yb).mean(), 2)})
        ea = np.array([A[k]["k2a"]["ended_t2"] == "0" for k in ks])
        eb = np.array([B[k]["k2a"]["ended_t2"] == "0" for k in ks])
        e1a = np.array([A[k]["k1"]["ended_t1"] == "0" for k in ks])
        e1b = np.array([B[k]["k1"]["ended_t1"] == "0" for k in ks])
        out.append({"mass": m, "quantity": "eligible at t1 (k1 running)", "committed": int(e1a.sum()), "rerun": int(e1b.sum()),
                    "n": len(ks), "task_agreement_pct": round(100 * (e1a == e1b).mean(), 2)})
        out.append({"mass": m, "quantity": "eligible at t2 (k2a running)", "committed": int(ea.sum()), "rerun": int(eb.sum()),
                    "n": len(ks), "task_agreement_pct": round(100 * (ea == eb).mean(), 2)})
        for x, base in (("k3", "k2a"), ("k2null", "k2a")):
            va = np.array([int(A[k][x]["success"]) - int(A[k][base]["success"]) for k, e in zip(ks, ea) if e])
            vb = np.array([int(B[k][x]["success"]) - int(B[k][base]["success"]) for k, e in zip(ks, eb) if e])
            out.append({"mass": m, "quantity": f"{x} - {base} over eligible (pp)", "committed": round(100 * va.mean(), 2),
                        "rerun": round(100 * vb.mean(), 2), "n": f"{len(va)} / {len(vb)}", "task_agreement_pct": ""})
        # how early do the two runs part: feature agreement at t1 and t2 for k1 / k2a
        for col in ("f1_d", "f2_d"):
            arm = "k1" if col == "f1_d" else "k2a"
            da = np.array([float(A[k][arm][col]) for k in ks])
            db = np.array([float(B[k][arm][col]) for k in ks])
            out.append({"mass": m, "quantity": f"|{col} committed - rerun| median (m), {arm}",
                        "committed": "", "rerun": round(float(np.median(np.abs(da - db))), 5), "n": len(ks),
                        "task_agreement_pct": round(100 * (np.abs(da - db) < 1e-3).mean(), 2)})
    p = ROOT / a.out
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    for r in out:
        if r["mass"] == "all":
            print(r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
