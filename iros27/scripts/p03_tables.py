"""IROS 2027 step 03: the analysis tables (decisions / observations / outcomes / predictions .parquet).

One builder for both sources:
  --source v1     the committed kc trees (evals/kc-s*): one repeat per action (stay = k2a, recruit = k3) plus the
                  stay sham (k2null, repeat_id 1 of "stay", flagged sham=1 because it is a restore of the same action).
  --source tree23 iros27/scripts/tree23.py runs: stay_r / rec_r repeats (salt r) and the uninterrupted src lane
                  (action "uninterrupted", audit only; never used for inference).

    python iros27/scripts/p03_tables.py --source v1 --out ~/orcd/scratch/quadcoop/tables/v1
    python iros27/scripts/p03_tables.py --source tree23 --runs logs/evals/qc-p03-* --cohort iros27-primary --out ...

Keys
  root_id      seed|object|goal|rep            the placement cluster (shared by all masses of a seed)
  decision_id  root_id|mass|t20|k2             one per (task, decision time, team size)
  parent_path  history of earlier actions: "k1@0>add2@8" for the kc design

Observations: long format; latest_time <= t_decision is asserted. The v1 features are 2 s EMAs (earliest_time 0:
an EMA carries the whole history with exponential weight), instantaneous contact flags, and the static task inputs.
No branch output, post-call trace, final outcome or intervention choice is ever written to observations.
"""
from __future__ import annotations

import argparse
import csv
import glob
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SPLIT_V1 = {1001: "v1-train", 1002: "v1-train", 1003: "v1-train", 7100: "v1-dev", 7900: "v1-dev",
            **{s: "v1-confirm" for s in range(8101, 8107)}}
# PROVISIONAL geometry families for the transfer folds (step 05): confirm with the authors before freezing
FAMILY = {"cube": "box", "long": "box", "sphere": "round", "cylinder": "round", "arch": "arch", "dumbbell": "dumbbell",
          "t_shape": "polyomino", "l_shape": "polyomino", "u_channel": "polyomino", "plus": "polyomino"}
RESPONSE = {"d": ("m", "object pose (sim state)", "inst"), "e_deg": ("deg", "object pose (sim state)", "inst"),
            "speed": ("m/s", "object velocity, 2 s EMA (sim state)", "ema"),
            "yawrate": ("rad/s", "object yaw rate, 2 s EMA (sim state)", "ema"),
            "prog_rate": ("m/s", "distance progress rate, 2 s EMA (sim state)", "ema"),
            "force": ("N", "summed robot->object contact force, 2 s EMA (SIMULATOR; needs a force sensor)", "ema"),
            "stall_s": ("s", "time since last 5 cm of progress (sim state)", "since"),
            "on1": ("bool", "robot 1 on its contact (planner state)", "inst"),
            "on2": ("bool", "robot 2 on its contact (planner state)", "inst"),
            "d0": ("m", "initial goal distance (task)", "static"), "t": ("s", "decision time", "static")}
STATIC = {"mass": ("kg", "task mass (declared input; privileged)", "static")}


def _h(*xs):
    return hashlib.sha1("|".join(map(str, xs)).encode()).hexdigest()[:12]


def outcome_cols(r):
    o = r["outcome"]
    return {"success": int(r["success"]), "timeout": int(o == "horizon"), "fall": int(o.startswith("fell")),
            "other_terminal": o if o in ("tipped", "lost") else "",
            "finish_time": float(r["t_success"]) if r["t_success"] != "" else np.nan,
            "helper_called": int(r.get("t_add3", "") != ""),
            "helper_arrived": int(r.get("helper_arrive_s", "") != ""),
            "arrival_time": float(r["helper_arrive_s"]) if r.get("helper_arrive_s", "") != "" else np.nan,
            "active_robot_seconds": float(r["robot_s"]), "final_position_error": float(r["final_pos_err"]),
            "final_yaw_error": np.nan, "robots_touch_frac": float(r["robots_touch_frac"])}


def build(source, dirs, cohort):
    D, O, Y = [], [], []
    for d in dirs:
        rows = list(csv.DictReader(open(Path(d) / "episodes.csv")))
        tw = {}
        for r in rows:
            seed = int(r.get("seed") or str(d).rsplit("-s", 1)[1])
            tw.setdefault((seed, r["object"], r["scenario"], r["rep"], float(r["mass"])), {})[r["arm"]] = r
        for (seed, o, g, rep, m), arms in tw.items():
            root = f"s{seed}|{o}|{g}|r{rep}"
            did = f"{root}|{m:g}kg|t20|k2"
            src = arms["k2a"] if source == "v1" else arms["src"]
            elig = src["ended_t2"] == "0"
            pre = "" if elig else ("delivered" if src["outcome"] == "success" else src["outcome"])
            D.append({"root_id": root, "decision_id": did, "parent_path": "k1@0>add2@8", "cohort": cohort,
                      "split": SPLIT_V1.get(seed, "unassigned"), "shape_family": FAMILY[o], "shape": o, "scale": 1.0,
                      "mass": m, "goal": g, "seed": seed, "placement": f"r{rep}", "team_size": 2, "t_decision": 20.0,
                      "eligible": int(elig), "terminal_reason_before_decision": pre,
                      "snapshot_hash": _h(did, *(src[f"f2_{k}"] for k in RESPONSE))})
            if not elig:
                continue
            for k, (unit, why, kind) in RESPONSE.items():
                O.append({"decision_id": did, "feature_name": k, "value": float(src[f"f2_{k}"]), "unit": unit,
                          "sensor_or_source": why, "earliest_time": 0.0 if kind in ("ema", "static", "since") else 20.0,
                          "latest_time": 20.0, "missing_flag": 0})
            for k, (unit, why, kind) in STATIC.items():
                O.append({"decision_id": did, "feature_name": k, "value": m, "unit": unit, "sensor_or_source": why,
                          "earliest_time": 0.0, "latest_time": 0.0, "missing_flag": 0})
            O.append({"decision_id": did, "feature_name": "object_id", "value": float(sorted(FAMILY).index(o)), "unit": "id",
                      "sensor_or_source": f"object identity ({o}; declared input)", "earliest_time": 0.0,
                      "latest_time": 0.0, "missing_flag": 0})
            if source == "v1":
                acts = [("stay", 0, 0, arms["k2a"]), ("recruit", 0, 0, arms["k3"]), ("stay", 1, 1, arms["k2null"])]
            else:
                acts = [("uninterrupted", 0, 0, arms["src"])]
                acts += [("stay", int(a[4:].rstrip("b") or 0) + (100 if a.endswith("b") else 0), 0, r)
                         for a, r in arms.items() if a.startswith("stay")]
                acts += [("recruit", int(a[3:]), 0, r) for a, r in arms.items() if a.startswith("rec")]
            for act, rid, sham, r in acts:
                Y.append({"decision_id": did, "action": act, "repeat_id": rid, "sham_copy": sham, **outcome_cols(r),
                          "trace_path": str(Path(d) / "episodes.csv")})
    D, O, Y = pd.DataFrame(D), pd.DataFrame(O), pd.DataFrame(Y)
    assert (O["latest_time"] <= 20.0 + 1e-9).all(), "an observation postdates the decision"
    assert not O["feature_name"].str.contains("success|outcome|t_add3|helper|switch").any()
    return D, O, Y


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=("v1", "tree23"), required=True)
    ap.add_argument("--runs", nargs="*", default=[])
    ap.add_argument("--cohort", default="")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.source == "v1":
        dirs = [ROOT / f"evals/kc-s{s}" for s in sorted(SPLIT_V1)]
        cohort = a.cohort or "v1-kc"
    else:
        dirs = sorted({Path(x) for p in a.runs for x in glob.glob(str(ROOT / p) if not Path(p).is_absolute() else p)})
        cohort = a.cohort
    D, O, Y = build(a.source, dirs, cohort)
    out = Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    for name, df in (("decisions", D), ("observations", O), ("outcomes", Y)):
        df.to_parquet(out / f"{name}.parquet", index=False)
    pd.DataFrame(columns=["decision_id", "model_id", "fit_split", "score_stay", "score_recruit", "delta", "cost",
                          "decision"]).to_parquet(out / "predictions.parquet", index=False)
    # paired-row identity check (step 03): one row per eligible decision after averaging repeats per action
    E = D[D.eligible == 1]
    Ym = Y[(Y.action.isin(["stay", "recruit"])) & (Y.sham_copy == 0)].groupby(["decision_id", "action"]).success.mean().unstack()
    Ym = Ym.loc[E.decision_id]
    u = Ym["recruit"] - Ym["stay"]
    det = ((Ym % 1) == 0).all(axis=1)
    cls = {"rescue": int(((Ym.stay == 0) & (Ym.recruit == 1)).sum()), "disruption": int(((Ym.stay == 1) & (Ym.recruit == 0)).sum()),
           "both_succeed": int(((Ym.stay == 1) & (Ym.recruit == 1)).sum()), "both_fail": int(((Ym.stay == 0) & (Ym.recruit == 0)).sum())}
    if det.all():
        assert sum(cls.values()) == len(E)
        assert abs(u.mean() - (cls["rescue"] - cls["disruption"]) / len(E)) < 1e-12
    print(f"{len(D)} decisions ({len(E)} eligible), {len(O)} observation rows, {len(Y)} outcome rows -> {out}")
    print(cls, f"mean(recruit - stay) = {100 * u.mean():.3f} pp")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
