"""Dynamic team composition, development analysis (chain4_branch.py --dyn trees). Development seeds only.

    python iros27/scripts/pd_dyn_analysis.py --runs 'logs/evals/qc-pd-dev-*' --out iros27/outputs/pd

A decision = (run, mass, object, goal, placement, decision time, root team). Root teams: k2 (pair), k3 (trio, robot 3
since 8 s), k4 (quartet, robot 4 since 20 s). Eligible: the root team has not ended at the decision. Actions are
restored copies of the root's state: stay (the matched restore control), rec (recruit the next robot), wd (the newest
robot withdraws physically), inst (the newest robot vanishes; diagnostic). Removal and recruitment from k3 need robot 3
to have joined (team size 3 at the decision).

Outputs:
  actions.csv     per root x decision time x mass (and phase): action - stay on success, time to success, robot-seconds
                  after the decision, falls after the decision, window force / switches / contact share / progress,
                  transition times; paired placement-cluster CIs
  noise.csv       stay vs stay disagreement and uninterrupted root vs restored stay (restore check), per root x time
  policies.csv    payoff per eligible decision of fixed and simple rules vs the noise-aware oracle, per root x time
  predict.csv     does phase / physical state predict the removal (and recruit) effect beyond mass + shape + goal?
  report.md
Payoff: success - c_r * robot-seconds after the decision / horizon (c_r = 0, 0.1, 0.3), so a removal that keeps success
and saves robot time scores higher.
"""
from __future__ import annotations

import argparse
import glob
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
H = 80.0
B = 2000
rng = np.random.default_rng(20261216)
PHASES = ("early push", "transport", "rotation", "final alignment")


def phase(x_d, x_d0, x_e):
    """Task phase from the root state at the decision: final alignment (< 0.5 m), rotation (< 1 m and yaw error > 15
    deg), early push (< 25% of the start distance covered), else transport."""
    if x_d < 0.5:
        return "final alignment"
    if x_d < 1.0 and x_e > 15.0:
        return "rotation"
    if x_d > 0.75 * x_d0:
        return "early push"
    return "transport"


def load(pats):
    dirs = sorted({d for p in pats for d in glob.glob(str(ROOT / p))})
    ds = []
    for d in dirs:
        f = Path(d) / "episodes.csv"
        if f.exists():
            ds.append(pd.read_csv(f, low_memory=False).assign(run=Path(d).name))
    df = pd.concat(ds, ignore_index=True)
    df["place"] = df.run + "|" + df.object + "|" + df.scenario + "|" + df.rep.astype(str)
    df["task"] = df.place + "|" + df.mass.astype(str)
    return df


def per_lane(df):
    """Outcomes counted from the decision on."""
    t_dec = pd.to_numeric(df.dec_t, errors="coerce")
    ts = pd.to_numeric(df.t_success, errors="coerce")
    df["succ"] = df.success.astype(float)
    df["t_goal"] = np.where(df.succ > 0, ts - t_dec, H - t_dec)  # restricted time to success from the decision
    df["rs_after"] = df.robot_s - df.robot_s_at_dec
    falls = np.zeros(len(df), bool)
    for c in [c for c in df.columns if c.startswith("t_fall_")]:
        tf = pd.to_numeric(df[c], errors="coerce")
        falls |= (tf >= t_dec - 1e-6).fillna(False).values
    df["fall_after"] = falls.astype(float)
    df["force_w"] = df[[f"fgoal_w{q}" for q in range(1, 5)]].sum(axis=1)
    df["switch_w"] = df[[f"switches_w{q}" for q in range(1, 5)]].sum(axis=1)
    df["prog_w"] = pd.to_numeric(df.d_t2, errors="coerce") - pd.to_numeric(df.d_t2w, errors="coerce")
    df["t_trans"] = np.nan
    for root, col in (("k3", "t_withdraw3"), ("k4", "t_withdraw")):
        m = (df.dec_root == root) & df.dec_action.isin(["wd", "inst"])
        rel = "t_release3" if root == "k3" else "t_release"
        df.loc[m, "t_trans"] = pd.to_numeric(df.loc[m, rel], errors="coerce") - pd.to_numeric(df.loc[m, col], errors="coerce")
    for root, col in (("k2", "arrive3"), ("k3", "arrive4")):
        m = (df.dec_root == root) & (df.dec_action == "rec")
        df.loc[m, "t_trans"] = pd.to_numeric(df.loc[m, col], errors="coerce") - t_dec[m]
    return df


def boot_ci(v, clus):
    v = np.asarray(v, float)
    ok = np.isfinite(v)
    v, clus = v[ok], np.asarray(clus)[ok]
    if len(v) < 3:
        return np.nan, np.nan, np.nan
    codes, uc = pd.factorize(clus)
    mem = [np.flatnonzero(codes == c) for c in range(len(uc))]
    bs = [v[np.concatenate([mem[c] for c in rng.integers(0, len(mem), len(mem))])].mean() for _ in range(B)]
    return v.mean(), np.percentile(bs, 2.5), np.percentile(bs, 97.5)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--out", default="iros27/outputs/pd")
    a = ap.parse_args()
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    df = per_lane(load(a.runs))
    roots = df[df.dec_action == "root"].set_index(["task", "dec_root"])
    dec = df[df.dec_action != "root"].copy()
    dec["dec_t"] = dec.dec_t.astype(float)
    dec["key"] = dec.task + "|" + dec.dec_t.map("{:g}".format) + "|" + dec.dec_root
    # eligibility and phase from the root features copied at the decision
    dec["elig"] = (dec.x_done.astype(float) == 0)
    team_needed = {"k2": 2, "k3": 3, "k4": 4}
    dec["full"] = dec.x_k.astype(float) >= dec.dec_root.map(team_needed)
    dec["phase"] = [phase(d, d0, e) for d, d0, e in zip(dec.x_d.astype(float), dec.x_d0.astype(float), dec.x_e_deg.astype(float))]
    E = dec[dec.elig & dec.full]
    metrics = ["succ", "t_goal", "rs_after", "fall_after", "force_w", "switch_w", "touch_frac_w", "prog_w"]
    A = E.groupby(["key", "dec_action"])[metrics + ["t_trans"]].mean().unstack("dec_action")
    info = E.groupby("key")[["mass", "dec_t", "dec_root", "phase", "place", "object", "scenario", "x_d", "x_e_deg",
                             "x_stall_s", "x_speed", "x_prog_rate", "x_force", "x_force_per", "x_frac_press", "x_d0"]].first()

    # ---- action effects vs stay
    rows = []
    for (root, t_), g in info.groupby(["dec_root", "dec_t"]):
        for grp_name, sel in [("all", np.ones(len(g), bool))] + [(f"mass {m:g}", (g.mass == m).values) for m in sorted(g.mass.unique())] \
                + [(f"phase {p}", (g.phase == p).values) for p in PHASES]:
            keys = g.index[sel]
            if len(keys) == 0:
                continue
            for act in ("rec", "wd", "inst"):
                if ("succ", act) not in A.columns or A.loc[keys, ("succ", act)].isna().all():
                    continue
                r = {"root": root, "dec_t": t_, "group": grp_name, "action": act, "n": int(A.loc[keys, ("succ", act)].notna().sum()),
                     "succ_stay": round(100 * A.loc[keys, ("succ", "stay")].mean(), 1),
                     "succ_act": round(100 * A.loc[keys, ("succ", act)].mean(), 1)}
                for m_ in metrics:
                    e_, lo, hi = boot_ci(A.loc[keys, (m_, act)] - A.loc[keys, (m_, "stay")], info.loc[keys, "place"])
                    sc = 100 if m_ in ("succ", "fall_after") else 1
                    r[f"d_{m_}"] = f"{sc * e_:+.2f} [{sc * lo:+.2f}, {sc * hi:+.2f}]" if np.isfinite(e_) else ""
                r["transition_s"] = round(float(A.loc[keys, ("t_trans", act)].mean()), 2)
                rows.append(r)
    pd.DataFrame(rows).to_csv(out / "actions.csv", index=False)

    # ---- noise: stay0 vs stay1, uninterrupted root vs stay0
    nz = []
    S0 = E[(E.dec_action == "stay") & (E.dec_rep == 0)].set_index("key")
    S1 = E[(E.dec_action == "stay") & (E.dec_rep == 1)].set_index("key")
    kk = S0.index.intersection(S1.index)
    for (root, t_), g in info.loc[kk].groupby(["dec_root", "dec_t"]):
        k_ = g.index
        rt = np.array([roots.loc[(info.loc[x, "place"] + "|" + str(info.loc[x, "mass"]), root), "succ"]
                       if (info.loc[x, "place"] + "|" + str(info.loc[x, "mass"]), root) in roots.index else np.nan for x in k_], float)
        s0, s1 = S0.loc[k_, "succ"].values, S1.loc[k_, "succ"].values
        e_, lo, hi = boot_ci(s0 - rt, info.loc[k_, "place"])
        nz.append({"root": root, "dec_t": t_, "n": len(k_), "stay_vs_stay_disagree_pct": round(100 * np.mean(s0 != s1), 1),
                   "root_vs_stay0_disagree_pct": round(100 * np.nanmean(s0 != rt), 1),
                   "restored_minus_uninterrupted_pp": f"{100 * e_:+.1f} [{100 * lo:+.1f}, {100 * hi:+.1f}]"})
    pd.DataFrame(nz).to_csv(out / "noise.csv", index=False)

    # ---- policies at each root x time: payoff = success - c * robot-seconds after / H
    pol = []
    R = E.pivot_table(index=["key", "dec_action"], columns="dec_rep", values=["succ", "rs_after"])
    for c in (0.0, 0.1, 0.3):
        pay = E.assign(pay=E.succ - c * E.rs_after / H)
        P = pay.groupby(["key", "dec_action"]).pay.mean().unstack()
        Pr = pay.pivot_table(index="key", columns=["dec_action", "dec_rep"], values="pay")
        for (root, t_), g in info.groupby(["dec_root", "dec_t"]):
            k_ = g.index.intersection(P.index)
            acts = [x for x in ("stay", "rec", "wd") if x in P.columns and P.loc[k_, x].notna().all()]
            if len(acts) < 2:
                continue
            res = {f"always {x}": P.loc[k_, x].mean() for x in acts}
            # best action per mass (in-sample: favours the simple rule)
            mr = sum(P.loc[k_[(g.loc[k_, "mass"] == m).values], acts].mean().max() * (g.loc[k_, "mass"] == m).sum()
                     for m in g.mass.unique()) / len(k_)
            res["best action per mass (in-sample)"] = mr
            if "wd" in acts:
                res["withdraw iff d < 0.75 m"] = np.where(g.loc[k_, "x_d"].astype(float) < 0.75, P.loc[k_, "wd"], P.loc[k_, "stay"]).mean()
            if "rec" in acts:
                res["recruit iff stalled > 2 s"] = np.where(g.loc[k_, "x_stall_s"].astype(float) > 2.0, P.loc[k_, "rec"], P.loc[k_, "stay"]).mean()
            # hindsight on one replicate vs cross-replicate oracle (decide on rep i, score on rep j)
            reps = sorted({r_ for (_, r_) in Pr.columns})
            if len(reps) >= 2:
                hs, cx = [], []
                for i_ in reps:
                    Mi = np.stack([Pr.loc[k_, (x, i_)].values for x in acts], 1)
                    hs.append(np.nanmax(Mi, 1).mean())
                    for j_ in reps:
                        if j_ != i_:
                            Mj = np.stack([Pr.loc[k_, (x, j_)].values for x in acts], 1)
                            cx.append(Mj[np.arange(len(k_)), np.nanargmax(Mi, 1)].mean())
                res["hindsight (one replicate)"] = np.mean(hs)
                res["cross-replicate oracle"] = np.mean(cx)
            best_simple = max(v for k2_, v in res.items() if k2_.startswith(("always", "best action")))
            for k2_, v in res.items():
                pol.append({"root": root, "dec_t": t_, "cost_robot_s": c, "n": len(k_), "policy": k2_, "payoff": round(v, 4),
                            "vs_best_simple_pp": round(100 * (v - best_simple), 2)})
    pd.DataFrame(pol).to_csv(out / "policies.csv", index=False)

    # ---- prediction of the removal / recruit effect: static vs static + phase/physical (leave-one-placement-out ridge)
    prd = []
    for act in ("wd", "rec"):
        if ("succ", act) not in A.columns:
            continue
        y = (A[("succ", act)] - A[("succ", "stay")]).dropna()
        X0 = pd.get_dummies(info.loc[y.index, ["object", "scenario", "dec_root"]].astype(str)).astype(float)
        X0["mass"] = info.loc[y.index, "mass"].astype(float) / 100
        X0["t"] = info.loc[y.index, "dec_t"].astype(float) / H
        dyn = info.loc[y.index, ["x_d", "x_e_deg", "x_stall_s", "x_speed", "x_prog_rate", "x_force_per", "x_frac_press"]].astype(float)
        dyn = (dyn - dyn.mean()) / dyn.std().replace(0, 1)
        X1 = pd.concat([X0, dyn.fillna(0), pd.get_dummies(info.loc[y.index, "phase"]).astype(float)], axis=1)
        pl = info.loc[y.index, "place"].values
        for name, X in (("static (mass, shape, goal, time, team)", X0), ("static + phase + physical state", X1)):
            pred = np.zeros(len(y))
            for p_ in np.unique(pl):
                tr, te = pl != p_, pl == p_
                Xt, yt = X.values[tr], y.values[tr]
                w = np.linalg.solve(Xt.T @ Xt + 1.0 * np.eye(X.shape[1]), Xt.T @ (yt - yt.mean()))
                pred[te] = X.values[te] @ w + yt.mean()
            mse = np.mean((y.values - pred) ** 2)
            prd.append({"action": act, "model": name, "n": len(y), "cv_mse": round(mse, 4),
                        "cv_r2": round(1 - mse / np.var(y.values), 3)})
    pd.DataFrame(prd).to_csv(out / "predict.csv", index=False)

    md = ["# Dynamic team composition: development results\n"]
    for nm in ("noise", "actions", "policies", "predict"):
        t_ = pd.read_csv(out / f"{nm}.csv")
        md += [f"## {nm}\n", "| " + " | ".join(t_.columns) + " |", "|" + "---|" * len(t_.columns)]
        md += ["| " + " | ".join(str(v) for v in r) + " |" for r in t_.itertuples(index=False)]
        md.append("")
    (out / "report.md").write_text("\n".join(md))
    print("\n".join(md)[:6000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
