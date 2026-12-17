"""IROS 2027 step 07: intervention C development analysis (chain4_branch.py --hold-s, seeds 1001-1003).

    python iros27/scripts/p07_dev_analysis.py

Arms at 20 s (trio = learned pair + robot 3 since 8 s):
    k3      stay at three (uninterrupted lane)       k3null  restored copy of k3 (sham)
    k4      robot 4 joins, joint re-planning          k4h     robot 4 joins, incumbents' contacts held 10 s
k4, k4h and k3null are all restored copies; k3 is not. Contrasts are reported against k3null (like for like) and k3.
Eligible: trio not ended by 20 s (call4 == 1 in k4). Paired placement-cluster bootstrap (seed x object x goal x rep,
shared across masses), 5000 resamples. Mechanism over the 10 s window after the call, over eligible trios.
Writes iros27/outputs/p07/dev_outcomes.csv, dev_mechanism.csv, dev_report.md.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "iros27/outputs/p07"
RUNS = [f"qc-p07-dev-hold-s{s}" for s in (1001, 1002, 1003)]
B = 5000
rng = np.random.default_rng(20261216)


def mdt(df):
    cols = list(df.columns)
    return "\n".join(["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
                     + ["| " + " | ".join(str(v) for v in r) + " |" for r in df.itertuples(index=False)])


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    d = pd.concat([pd.read_csv(ROOT / "logs/evals" / r / "episodes.csv").assign(run=r) for r in RUNS])
    d["task"] = d["run"] + "|" + d["mass"].astype(str) + "|" + d["object"] + "|" + d["scenario"] + "|" + d["rep"].astype(str)
    d["clus"] = d["run"] + "|" + d["object"] + "|" + d["scenario"] + "|" + d["rep"].astype(str)
    elig = set(d[(d.arm == "k4") & (d.call4 == 1)].task)
    d = d[d.task.isin(elig)]
    W = d.pivot_table(index="task", columns="arm", values="success")
    meta = d[d.arm == "k4"].set_index("task")[["mass", "clus", "r4_infeasible"]].loc[W.index]
    cl = pd.factorize(meta.clus)[0]
    members = [np.flatnonzero(cl == c) for c in range(cl.max() + 1)]
    picks = [np.concatenate([members[c] for c in rng.integers(0, len(members), len(members))]) for _ in range(B)]

    def ci(x, ix):
        x = x[ix]
        if len(x) == 0:
            return np.nan, np.nan, np.nan
        pos = {v: i for i, v in enumerate(ix)}
        sub = [np.array([pos[j] for j in p if j in pos]) for p in picks]
        bs = [x[s].mean() for s in sub if len(s)]
        return 100 * x.mean(), 100 * np.percentile(bs, 2.5), 100 * np.percentile(bs, 97.5)

    rows = []
    C = [("k4", "k3null"), ("k4h", "k3null"), ("k4h", "k4"), ("k4", "k3"), ("k4h", "k3"), ("k3null", "k3")]
    for m in ["20.0", "60.0", "100.0", "all"]:
        for sub_name, mask in (("all eligible", np.ones(len(W), bool)), ("robot 4 feasible", meta.r4_infeasible.values == 0)):
            ix = np.flatnonzero(mask & ((meta.mass.astype(str).values == m) | (m == "all")))
            r = {"mass": m, "subset": sub_name, "n": len(ix)}
            for a in ("k3", "k3null", "k4", "k4h"):
                r[f"succ_{a}"] = round(100 * W[a].values[ix].mean(), 1)
            for a, b in C:
                e, lo, hi = ci((W[a] - W[b]).values, ix)
                r[f"{a}-{b}"] = f"{e:+.1f} [{lo:+.1f}, {hi:+.1f}]"
            rows.append(r)
    out = pd.DataFrame(rows)
    out.to_csv(OUT / "dev_outcomes.csv", index=False)

    # mechanism: means over eligible trios, window after the call (robot 4 feasible only for robot-4 columns)
    mech_cols = (["switches_w1", "switches_w2", "switches_w3", "switches_w4", "fgoal_w1", "fgoal_w2", "fgoal_w3", "fgoal_w4",
                  "ctq_w1", "ctq_w2", "ctq_w3", "ctq_w4", "nonprod_w1", "nonprod_w2", "nonprod_w3", "nonprod_w4",
                  "touch_frac_w", "fell_anymal1", "fell_anymal2", "fell_anymal3", "fell_anymal4"])
    d["prog_w"] = d["d_t2"] - d["d_t2w"]
    d["yawprog_w"] = d["yawerr_t2"] - d["yawerr_t2w"]
    d["inc_switches_w"] = d[["switches_w1", "switches_w2", "switches_w3"]].sum(axis=1)
    d["inc_force_w"] = d[["fgoal_w1", "fgoal_w2", "fgoal_w3"]].sum(axis=1)
    d["team_force_w"] = d[["fgoal_w1", "fgoal_w2", "fgoal_w3", "fgoal_w4"]].sum(axis=1)
    d["inc_nonprod_w"] = d[["nonprod_w1", "nonprod_w2", "nonprod_w3"]].sum(axis=1)
    d["team_ctq_w"] = d[["ctq_w1", "ctq_w2", "ctq_w3", "ctq_w4"]].sum(axis=1)
    d = d.merge(meta[["r4_infeasible"]].rename(columns={"r4_infeasible": "r4inf"}), left_on="task", right_index=True)
    keys = ["inc_switches_w", "inc_force_w", "team_force_w", "inc_nonprod_w", "nonprod_w4", "team_ctq_w", "ctq_w4",
            "touch_frac_w", "prog_w", "yawprog_w", "fell_anymal1", "fell_anymal2", "fell_anymal3", "fell_anymal4"]
    mech = []
    for sub_name, dd in (("all eligible", d), ("robot 4 feasible", d[d.r4inf == 0])):
        for m in ["20.0", "60.0", "100.0", "all"]:
            x = dd if m == "all" else dd[dd.mass.astype(str) == m]
            g = x[x.arm.isin(["k3", "k3null", "k4", "k4h"])].groupby("arm")[keys].mean().round(3)
            for arm, rr in g.iterrows():
                mech.append({"subset": sub_name, "mass": m, "arm": arm, "n": int((x.arm == arm).sum()), **rr.to_dict()})
    M = pd.DataFrame(mech)
    M.to_csv(OUT / "dev_mechanism.csv", index=False)
    md = ["# Intervention C, development seeds 1001-1003 (20, 60, 100 kg)\n", "## Success contrasts (pp, 95% cluster CI)\n",
          mdt(out), "\n## Mechanism, 10 s window after the call (means per eligible trio)\n",
          mdt(M[M["mass"] == "all"])]
    (OUT / "dev_report.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
