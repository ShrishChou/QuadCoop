"""Controlled recruitment / release interventions: the pre-specified analysis (analysis_plan.md v2, section C).

    python iros27/scripts/pc_analysis.py --runs 'logs/evals/qc-pc-dev-s100*' --out iros27/outputs/pc_dev
    python iros27/scripts/pc_analysis.py --runs 'logs/evals/qc-pc-conf-s874*' --out iros27/outputs/pc_conf   # after the freeze

Input: chain4_branch.py --dyn-plan trees ("C1" arms at 20 s from the pair k2 and the trio k3, "C2" arms at 30 s from the
quartet k4). A decision = (seed, object, goal scenario, placement, mass) x root team x decision time.

Eligible decision: the root lane has not ended at the decision and its team is complete (k2: 2 robots, k3: 3, k4: 4
present). Recruitment arms are analysed as assigned (intention to treat): a call with no feasible assignment leaves the
team as it was, in every recruitment arm alike. Per decision and arm, the outcome is the mean over the restored repeats
(dec_rep); a contrast is the per-decision difference of those means. Estimate = mean over eligible decisions; 95% CI =
percentile bootstrap over clusters (seed x object x scenario x placement: all masses of one placement together),
B = 10000; two-sided p = cluster sign-flip permutation (10000). Primary: alpha 0.05. Key secondaries (S1, S2): Holm at
0.05. Everything else: estimates with 95% CIs, no test claims.

Contrasts
  P1  k3 @20 s: rec  - stay   standard fourth-robot recruitment vs keeping the trio             (primary)
  S1  k3 @20 s: hold - rec    contact preservation vs standard recruitment                      (key secondary)
  S2  k4 @30 s: wd   - stay   physical withdrawal of robot 4 vs keeping it                      (key secondary)
  S3  k3 @20 s: ghost - stay  intervention B: incumbents re-plan for robot 4 that never comes  (supporting)
  S3b k3 @20 s: rec  - ghost  robot 4's physical participation, given the re-plan                (supporting)
  S4  k2 @20 s: rec  - stay   2 -> 3 recruitment (marginal contribution of robot 3)             (supporting)
  S5  k3 @20 s: wd   - stay   3 -> 2 withdrawal (robot 3 removed)                               (supporting)
Outcomes: success (primary measure); restricted time to success from the decision (horizon 80 s); robot-seconds after
the decision; any fall after the decision; and over the 10 s mechanism window after the decision: incumbents'
goal-directed force, total goal-directed force, incumbents' contact switches, object progress (m), robot-robot contact
time (s) and impulse (N s) of the incumbents and of the whole team. Pre-specified subgroups: mass (20 / 60 / 100 kg).

Withdrawal accounting (S2, S5): eligibility counts, disengagement time (release - withdrawal start), incumbent force
recovery, interference change, and robot-seconds saved split into the removed robot's own seconds and the remaining
robots' seconds (earlier completion), which sum to the total.

Also: replay noise (stay/stay disagreement per root, uninterrupted root vs restored stay), feasibility of the call.
"""
from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
H = 80.0
B = 10000
SEED = 20261217
TEAM = {"k2": 2, "k3": 3, "k4": 4}
CONTRASTS = [  # id, decision time, root, arm, reference, role
    ("P1", 20.0, "k3", "rec", "stay", "primary"),
    ("S1", 20.0, "k3", "hold", "rec", "key secondary"),
    ("S2", 30.0, "k4", "wd", "stay", "key secondary"),
    ("S3", 20.0, "k3", "ghost", "stay", "supporting"),
    ("S3b", 20.0, "k3", "rec", "ghost", "supporting"),
    ("S4", 20.0, "k2", "rec", "stay", "supporting"),
    ("S5", 20.0, "k3", "wd", "stay", "supporting"),
]
SW = {"sw0": 0.0, "sw05": 0.5, "rec": 1.0, "sw2": 2.0, "sw4": 4.0}  # stop-weight sweep arms (development)


def load(pats):
    dirs = sorted({d for p in pats for d in glob.glob(str(ROOT / p))})
    ds = [pd.read_csv(Path(d) / "episodes.csv", low_memory=False).assign(run=Path(d).name)
          for d in dirs if (Path(d) / "episodes.csv").exists()]
    df = pd.concat(ds, ignore_index=True).copy()
    seed = df.run.str.extract(r"-s(\d{4})(?:-|$)")[0].fillna(df.run)  # shards of one seed share clusters
    df["cluster"] = seed + "|" + df.object + "|" + df.scenario + "|" + df.rep.astype(str)
    df["decision"] = df.cluster + "|" + df.mass.astype(str)
    return df


def outcomes(df):
    num = lambda c: pd.to_numeric(df[c], errors="coerce") if c in df else pd.Series(np.nan, index=df.index)  # noqa: E731
    t_dec = num("dec_t")
    ts = num("t_success")
    o = pd.DataFrame(index=df.index)
    o["succ"] = df.success.astype(float)
    o["t_goal"] = np.where(o.succ > 0, ts - t_dec, H - t_dec)
    o["rs_after"] = df.robot_s - num("robot_s_at_dec")
    falls = np.zeros(len(df), bool)
    for c in [c for c in df.columns if c.startswith("t_fall_")]:
        falls |= (num(c) >= t_dec - 1e-6).fillna(False).values
    o["fall_after"] = falls.astype(float)
    # incumbents: the robots of the root team that stay (k2: robots 1-2; k3 and k4: robots 1-3)
    k2_ = (df.dec_root == "k2").values
    inc_sum = lambda pre: np.where(k2_, sum(num(f"{pre}{q}") for q in "12"), sum(num(f"{pre}{q}") for q in "123"))  # noqa: E731
    o["force_inc"] = inc_sum("fgoal_w")
    o["force_all"] = sum(num(f"fgoal_w{q}") for q in ("1", "2", "3", "4"))
    # the same from the decision to the end of the episode (live time; a held robot 4 arrives ~8 s after the call, so
    # the 10 s window sees little of its pushing)
    o["force_inc_post"] = inc_sum("fgoal")
    o["force_all_post"] = sum(num(f"fgoal{q}") for q in ("1", "2", "3", "4"))
    o["switch_inc"] = inc_sum("switches_w")
    o["progress"] = num("d_t2") - num("d_t2w")
    # robot-robot contact (per pair, mechanism window): among the incumbents, and every pair of the team
    pr_ = lambda pre, qs: sum(num(f"{pre}{x}{y}") for x in qs for y in qs if x < y)  # noqa: E731
    if "rr_s_w12" in df:
        o["rr_s_inc"] = np.where(k2_, pr_("rr_s_w", "12"), pr_("rr_s_w", "123"))
        o["rr_Ns_inc"] = np.where(k2_, pr_("rr_Ns_w", "12"), pr_("rr_Ns_w", "123"))
        o["rr_s_all"], o["rr_Ns_all"] = pr_("rr_s_w", "1234"), pr_("rr_Ns_w", "1234")
    else:
        o["rr_s_inc"] = o["rr_Ns_inc"] = o["rr_s_all"] = o["rr_Ns_all"] = np.nan
    o["touch_frac"] = num("touch_frac_w")
    for q in ("1", "2", "3", "4"):
        o[f"pres{q}"] = num(f"pres_s{q}")
    o["infeasible"] = num("r4_infeasible")
    o["t_disengage"] = np.where(df.dec_root == "k4", num("t_release") - num("t_withdraw"),
                                num("t_release3") - num("t_withdraw3"))
    return o


OUT = ["succ", "t_goal", "rs_after", "fall_after", "force_inc", "force_all", "force_inc_post", "force_all_post",
       "switch_inc", "progress", "rr_s_inc",
       "rr_Ns_inc", "rr_s_all", "rr_Ns_all", "touch_frac"]
SCALE = {"succ": 100, "fall_after": 100}
# robot-robot contact time sums the pairs: two pairs touching at once count twice


def boot(d, clus, rng):
    d, clus = np.asarray(d, float), np.asarray(clus)
    ok = np.isfinite(d)
    d, clus = d[ok], clus[ok]
    if len(d) < 3:
        return np.nan, np.nan, np.nan, np.nan, len(d)
    codes, uc = pd.factorize(clus)
    S = np.bincount(codes, weights=d)
    N = np.bincount(codes).astype(float)
    k = len(uc)
    idx = rng.integers(0, k, (B, k))
    bs = S[idx].sum(1) / N[idx].sum(1)
    flips = rng.choice([-1.0, 1.0], (B, k))
    perm = (flips * S).sum(1) / N.sum()
    est = S.sum() / N.sum()
    p = (np.sum(np.abs(perm) >= abs(est) - 1e-12) + 1) / (B + 1)
    return est, np.percentile(bs, 2.5), np.percentile(bs, 97.5), p, len(d)


def holm(ps):
    order = np.argsort(ps)
    adj = np.empty(len(ps))
    run = 0.0
    for r, i in enumerate(order):
        run = max(run, (len(ps) - r) * ps[i])
        adj[i] = min(1.0, run)
    return adj


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    df = load(a.runs)
    df = pd.concat([df, outcomes(df)], axis=1)
    arms = df[df.dec_action != "root"].copy()
    arms["dec_t"] = arms.dec_t.astype(float)
    arms["elig"] = (pd.to_numeric(arms.x_done, errors="coerce") == 0) & \
                   (pd.to_numeric(arms.x_k, errors="coerce") >= arms.dec_root.map(TEAM))
    E = arms[arms.elig]
    M = E.groupby(["dec_t", "dec_root", "decision", "dec_action"])[OUT + ["pres1", "pres2", "pres3", "pres4", "infeasible", "t_disengage"]].mean()
    clus_of = E.groupby("decision").cluster.first()
    mass_of = E.groupby("decision").mass.first()

    # eligibility
    el = arms.groupby(["dec_t", "dec_root", "mass"]).apply(
        lambda g: pd.Series({"decisions": g.decision.nunique(), "eligible": g[g.elig].decision.nunique()}),
        include_groups=False).reset_index()
    el.to_csv(out / "eligibility.csv", index=False)

    rows = []
    for cid, t_, root, arm, ref, role in CONTRASTS:
        if (t_, root) not in M.index.droplevel([2, 3]).unique():
            continue
        sub = M.loc[(t_, root)]
        acts = sub.index.get_level_values("dec_action").unique()
        if arm not in acts or ref not in acts:
            continue
        A_, R_ = sub.xs(arm, level="dec_action"), sub.xs(ref, level="dec_action")
        keys = A_.index.intersection(R_.index)
        for grp, sel in [("all", np.ones(len(keys), bool))] + [(f"{m:g} kg", (mass_of[keys] == m).values)
                                                               for m in sorted(mass_of[keys].unique())]:
            k_ = keys[sel]
            r = {"id": cid, "role": role, "dec_t": t_, "root": root, "contrast": f"{arm} - {ref}", "group": grp,
                 "n_decisions": len(k_), "n_clusters": clus_of[k_].nunique(),
                 f"succ_{ref}": round(100 * R_.loc[k_, "succ"].mean(), 1), f"succ_{arm}": round(100 * A_.loc[k_, "succ"].mean(), 1)}
            for o in OUT:
                est, lo, hi, p, nn = boot(A_.loc[k_, o] - R_.loc[k_, o], clus_of[k_], rng)
                sc = SCALE.get(o, 1)
                r[o] = f"{sc * est:+.2f} [{sc * lo:+.2f}, {sc * hi:+.2f}]" if np.isfinite(est) else ""
                if o == "succ":
                    r["est_pp"], r["lo_pp"], r["hi_pp"], r["p"] = sc * est, sc * lo, sc * hi, p
            r["call_infeasible_pct"] = round(100 * A_.loc[k_, "infeasible"].mean(), 1) if arm in ("rec", "hold", "ghost") else ""
            rows.append(r)
    C = pd.DataFrame(rows)
    if len(C):
        key = (C.group == "all") & C.id.isin(["S1", "S2"])
        C["p_holm"] = np.nan
        C.loc[key, "p_holm"] = holm(C.loc[key, "p"].values)
    C.to_csv(out / "contrasts.csv", index=False)

    # withdrawal accounting
    wrows = []
    for cid, t_, root, removed in (("S2", 30.0, "k4", "4"), ("S5", 20.0, "k3", "3")):
        if (t_, root) not in M.index.droplevel([2, 3]).unique():
            continue
        sub = M.loc[(t_, root)]
        if "wd" not in sub.index.get_level_values("dec_action"):
            continue
        W_, S_ = sub.xs("wd", level="dec_action"), sub.xs("stay", level="dec_action")
        k_ = W_.index.intersection(S_.index)
        others = [q for q in ("1", "2", "3", "4") if q != removed and int(q) <= TEAM[root]]
        d_rm = W_.loc[k_, f"pres{removed}"] - S_.loc[k_, f"pres{removed}"]
        d_ot = sum(W_.loc[k_, f"pres{q}"] - S_.loc[k_, f"pres{q}"] for q in others)
        r = {"id": cid, "dec_t": t_, "root": root, "removed_robot": removed, "eligible": len(k_),
             "disengage_s_median": round(float(np.nanmedian(W_.loc[k_, "t_disengage"])), 2),
             "disengage_s_p90": round(float(np.nanpercentile(W_.loc[k_, "t_disengage"], 90)), 2)}
        for nm, d in (("robot_s_saved_total", -(d_rm + d_ot)), ("saved_removed_robot", -d_rm), ("saved_earlier_completion", -d_ot),
                      ("incumbent_force_recovery_N", W_.loc[k_, "force_inc"] - S_.loc[k_, "force_inc"]),
                      ("incumbent_switch_change", W_.loc[k_, "switch_inc"] - S_.loc[k_, "switch_inc"]),
                      ("rr_contact_s_change", W_.loc[k_, "rr_s_all"] - S_.loc[k_, "rr_s_all"]),
                      ("rr_impulse_Ns_change", W_.loc[k_, "rr_Ns_all"] - S_.loc[k_, "rr_Ns_all"])):
            est, lo, hi, _, _ = boot(d, clus_of[k_], rng)
            r[nm] = f"{est:+.2f} [{lo:+.2f}, {hi:+.2f}]" if np.isfinite(est) else ""
        wrows.append(r)
    pd.DataFrame(wrows).to_csv(out / "withdrawal.csv", index=False)

    # stop-weight sweep (development arms, if present)
    srows = []
    for (t_, root), sub in M.groupby(level=[0, 1]):
        acts = sub.index.get_level_values("dec_action").unique()
        if not any(x.startswith("sw") for x in acts):
            continue
        S_ = sub.loc[(t_, root)].xs("stay", level="dec_action")
        for x in [x for x in ("sw0", "sw05", "rec", "sw2", "sw4", "hold") if x in acts]:
            A_ = sub.loc[(t_, root)].xs(x, level="dec_action")
            k_ = A_.index.intersection(S_.index)
            r = {"dec_t": t_, "root": root, "arm": x, "stop_weight_x": SW.get(x, "hold"), "n": len(k_)}
            for o in ("succ", "switch_inc", "force_inc", "progress"):
                est, lo, hi, _, _ = boot(A_.loc[k_, o] - S_.loc[k_, o], clus_of[k_], rng)
                sc = SCALE.get(o, 1)
                r[f"d_{o}_vs_stay"] = f"{sc * est:+.2f} [{sc * lo:+.2f}, {sc * hi:+.2f}]"
            srows.append(r)
    pd.DataFrame(srows).to_csv(out / "stop_weight_sweep.csv", index=False)

    # replay noise and restore check
    nrows = []
    roots = df[df.dec_action == "root"].set_index(["decision", "arm"]).succ
    for (t_, root), g in E[E.dec_action == "stay"].groupby(["dec_t", "dec_root"]):
        P = g.pivot_table(index="decision", columns="dec_rep", values="succ")
        reps = list(P.columns)
        dis = [np.mean(P[x] != P[y]) for i_, x in enumerate(reps) for y in reps[i_ + 1:]]
        rt = np.array([roots.get((d_, root), np.nan) for d_ in P.index], float)
        est, lo, hi, _, _ = boot(P.mean(1).values - rt, clus_of[P.index], rng)
        nrows.append({"dec_t": t_, "root": root, "n": len(P), "reps": len(reps),
                      "stay_stay_disagree_pct": round(100 * float(np.mean(dis)), 1) if dis else "",
                      "restored_mean_minus_uninterrupted_pp": f"{100 * est:+.1f} [{100 * lo:+.1f}, {100 * hi:+.1f}]"})
    pd.DataFrame(nrows).to_csv(out / "noise.csv", index=False)

    def md(d):
        if not len(d):
            return "(none)\n"
        d = d.astype(str)
        return "\n".join(["| " + " | ".join(d.columns) + " |", "|" + "---|" * len(d.columns)]
                         + ["| " + " | ".join(r) + " |" for r in d.values]) + "\n"
    show = ["id", "role", "dec_t", "root", "contrast", "group", "n_decisions", "n_clusters", "succ", "p", "p_holm",
            "t_goal", "rs_after", "fall_after", "force_inc", "force_all", "force_inc_post", "force_all_post", "switch_inc", "progress", "rr_s_inc", "rr_Ns_inc",
            "call_infeasible_pct"]
    Cs = C[[c for c in show if c in C.columns]].copy() if len(C) else C
    if len(Cs):
        Cs["p"] = Cs.p.map(lambda x: f"{x:.4f}")
        Cs["p_holm"] = Cs.p_holm.map(lambda x: "" if pd.isna(x) else f"{x:.4f}")
    txt = ["# Controlled recruitment / release interventions", "",
           f"Runs: {', '.join(sorted(df.run.unique()))}", "",
           "## Contrasts (success in pp; window metrics over the 10 s after the decision)", "", md(Cs),
           "## Eligibility", "", md(el), "## Withdrawal accounting", "", md(pd.DataFrame(wrows)),
           "## Stop-weight sweep (development)", "", md(pd.DataFrame(srows)),
           "## Replay noise", "", md(pd.DataFrame(nrows))]
    (out / "report.md").write_text("\n".join(txt))
    (out / "meta.json").write_text(json.dumps({"runs": sorted(df.run.unique()), "B": B, "seed": SEED}, indent=1))
    print("\n".join(txt))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
