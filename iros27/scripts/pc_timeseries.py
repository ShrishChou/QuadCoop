"""Time-resolved mechanism analysis of the controlled interventions (analysis_plan.md v2, section C.10).

    python iros27/scripts/pc_timeseries.py --runs 'logs/evals/qc-pc-dev-*' --out iros27/outputs/pc_dev

Input: chain4_branch.py --ts 1 runs (timeseries_<mass>.npz: per lane, 0.5 s bins of absolute time; copied with the lane
at every branch, so an arm's bins before its decision are its root's history) and their episodes.csv.

Per lane and bin: incumbents' goal-directed force, the newcomer's goal-directed force (robot 3 for k2 -> 3, robot 4 for
k3 -> 4; for a withdrawal, the robot that leaves), incumbents' contact switches, object progress (m per bin), incumbents'
corrective yaw torque, robot-robot contact time and impulse among incumbents and with the newcomer. Rates are per live
second in the bin.

Pairing and termination: treatment repeat r is paired with control repeat r of the same decision (same planner stream).
A bin enters a paired difference only where both lanes are live in it (ended lanes drop out; their outcome is in the
success analysis, not here). Active pair counts are reported for every bin. Sensitivity: the balanced panel of pairs
live through +10 s.

Phases after the decision (per pair, from the treated lane): immediate re-planning [0, 1) s; helper approach [1 s, the
newcomer's first productive contact: pressing with > 5 N toward the goal); sustained pushing [first productive contact,
+10 s). Pairs whose newcomer never reaches productive contact by +25 s are reported separately ("no contact").
The question "does incumbent degradation begin before the newcomer reaches productive contact" is answered by the
incumbent-force difference in the approach phase among pairs that do reach contact.

Estimates: per decision mean over its pairs, then mean over decisions; 95% CI = cluster bootstrap (seed x object x goal x
placement), B = 10000.
"""
from __future__ import annotations

import argparse
import glob
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
B = 10000
SEED = 20261218
PAIRS = [  # id, decision time, root, treated arm, control arm, incumbents (robot numbers), newcomer
    ("P1", 20.0, "k3", "rec", "stay", (1, 2, 3), 4),
    ("S1", 20.0, "k3", "hold", "rec", (1, 2, 3), 4),
    ("S1c", 20.0, "k3", "hold", "stay", (1, 2, 3), 4),
    ("S3", 20.0, "k3", "ghost", "stay", (1, 2, 3), 4),
    ("T2", 20.0, "k3", "recwd", "rec", (1, 2, 3), 4),
    ("S4", 20.0, "k2", "rec", "stay", (1, 2), 3),
    ("S2", 30.0, "k4", "wd", "stay", (1, 2, 3), 4),
    ("S5", 20.0, "k3", "wd", "stay", (1, 2), 3),
]
PRE, POST = 5.0, 25.0


def load(pats):
    dirs = sorted({d for p in pats for d in glob.glob(str(ROOT / p))})
    lanes, arrays = [], []
    for d in dirs:
        ep = Path(d) / "episodes.csv"
        if not ep.exists():
            continue
        E = pd.read_csv(ep, low_memory=False)
        E["run"] = Path(d).name
        for f in sorted(Path(d).glob("timeseries_*.npz")):
            z = np.load(f, allow_pickle=False)
            mass = float(z["mass"])
            L = pd.DataFrame({"arm": z["arm"], "task": z["task"].astype(int)})
            L["mass"] = mass
            L = L.merge(E[E.mass == mass], on=["arm", "task", "mass"], how="left", validate="1:1")
            L["ts_idx"] = np.arange(len(L)) + sum(len(a) for a in arrays)
            lanes.append(L)
            arrays.append(z["ts"])
            names, bin_s = list(z["metrics"]), float(z["bin_s"])
    L = pd.concat(lanes, ignore_index=True)
    seed = L.run.str.extract(r"-s(\d{4})(?:-|$)")[0].fillna(L.run)
    L["cluster"] = seed + "|" + L.object + "|" + L.scenario + "|" + L.rep.astype(str)
    L["decision"] = L.cluster + "|" + L.mass.astype(str)
    return L, np.concatenate(arrays, 0), names, bin_s


def per_bin(TS, names, inc, new):
    ix = {k: i for i, k in enumerate(names)}
    live = TS[..., ix["live_s"]]
    safe = np.where(live > 0, live, np.nan)
    pairs = [(x, y) for x in range(1, 5) for y in range(x + 1, 5)]
    out = {
        "live": live > 0,
        "force_inc": sum(TS[..., ix[f"fgoal_x_s{q}"]] for q in inc) / safe,
        "force_new": TS[..., ix[f"fgoal_x_s{new}"]] / safe,
        "switch_inc": np.where(live > 0, sum(TS[..., ix[f"switch{q}"]] for q in inc), np.nan),
        "progress_mm": np.where(live > 0, 1000 * TS[..., ix["progress_m"]], np.nan),
        "ctq_inc": sum(TS[..., ix[f"ctq_x_s{q}"]] for q in inc) / safe,
        "rr_inc_s": np.where(live > 0, sum(TS[..., ix[f"rr_s{x}{y}"]] for x, y in pairs if x in inc and y in inc), np.nan),
        "rr_new_s": np.where(live > 0, sum(TS[..., ix[f"rr_s{x}{y}"]] for x, y in pairs if new in (x, y)), np.nan),
        "rr_new_Ns": np.where(live > 0, sum(TS[..., ix[f"rr_Ns{x}{y}"]] for x, y in pairs if new in (x, y)), np.nan),
        "prod_new": TS[..., ix[f"prod_s{new}"]] > 0,
    }
    return out


METRICS = ["force_inc", "force_new", "switch_inc", "progress_mm", "ctq_inc", "rr_inc_s", "rr_new_s", "rr_new_Ns"]


def boot(v, clus, rng):
    v, clus = np.asarray(v, float), np.asarray(clus)
    ok = np.isfinite(v)
    v, clus = v[ok], clus[ok]
    if len(v) < 3:
        return np.nan, np.nan, np.nan, len(v)
    codes, uc = pd.factorize(clus)
    S, N = np.bincount(codes, weights=v), np.bincount(codes).astype(float)
    idx = rng.integers(0, len(uc), (B, len(uc)))
    bs = S[idx].sum(1) / N[idx].sum(1)
    return S.sum() / N.sum(), np.percentile(bs, 2.5), np.percentile(bs, 97.5), len(v)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    L, TS, names, bin_s = load(a.runs)
    nb_pre, nb_post = int(round(PRE / bin_s)), int(round(POST / bin_s))
    L["elig"] = (pd.to_numeric(L.x_done, errors="coerce") == 0) & (
        pd.to_numeric(L.x_k, errors="coerce") >= L.dec_root.map({"k2": 2, "k3": 3, "k4": 4}))
    curves, phases, events, counts = [], [], [], []
    for cid, t_, root, arm, ref, inc, new in PAIRS:
        sel = L[(L.dec_t.astype(str) == str(t_)) | (pd.to_numeric(L.dec_t, errors="coerce") == t_)]
        sel = sel[(sel.dec_root == root) & sel.elig & sel.dec_action.isin([arm, ref])]
        if not {arm, ref} <= set(sel.dec_action):
            continue
        Tl = sel[sel.dec_action == arm].set_index(["decision", "dec_rep"])
        Rl = sel[sel.dec_action == ref].set_index(["decision", "dec_rep"])
        kk = Tl.index.intersection(Rl.index)
        b0 = int(round(t_ / bin_s))
        w0, w1 = max(b0 - nb_pre, 0), min(b0 + nb_post, TS.shape[1])  # clipped to the recorded horizon
        win = slice(w0, w1)
        rel_ = (np.arange(w0, w1) - b0) * bin_s
        XT = per_bin(TS[Tl.loc[kk, "ts_idx"].values][:, win], names, inc, new)
        XR = per_bin(TS[Rl.loc[kk, "ts_idx"].values][:, win], names, inc, new)
        both = XT["live"] & XR["live"]
        dec = kk.get_level_values(0)
        clus = Tl.loc[kk, "cluster"].values
        # curves: mean paired difference per bin over decisions (mean of the decision's live pairs)
        for m in METRICS:
            D = np.where(both, np.nan_to_num(XT[m]) - np.nan_to_num(XR[m]), np.nan)
            Dd = pd.DataFrame(D).groupby(dec).mean()
            for b_, r_ in enumerate(rel_):
                curves.append({"id": cid, "metric": m, "t_rel_s": r_, "diff": round(float(np.nanmean(Dd[b_])), 4),
                               "treated": round(float(np.nanmean(np.where(both[:, b_], XT[m][:, b_], np.nan))), 4),
                               "control": round(float(np.nanmean(np.where(both[:, b_], XR[m][:, b_], np.nan))), 4),
                               "active_pairs": int(both[:, b_].sum())})
        for b_, r_ in enumerate(rel_):
            counts.append({"id": cid, "t_rel_s": r_, "pairs": len(kk), "treated_live": int(XT["live"][:, b_].sum()),
                           "control_live": int(XR["live"][:, b_].sum()), "both_live": int(both[:, b_].sum())})
        # phases
        post0 = b0 - w0
        first = np.full(len(kk), np.nan)
        pn = XT["prod_new"][:, post0:]
        has = pn.any(1)
        first[has] = pn[has].argmax(1)
        # pairs without newcomer contact: did the treated lane end first, or stay live to +25 s without contact?
        live_end = XT["live"][:, -1]
        ended_first = ~has & ~live_end
        no_contact_live = ~has & live_end
        b1 = post0 + int(round(1.0 / bin_s))
        balanced = both[:, post0:post0 + int(round(10.0 / bin_s))].all(1)
        windows = {"pre-decision [-5, 0) s": lambda i: (0, post0),
                   "immediate re-planning [0, 1) s": lambda i: (post0, b1),
                   "approach [1 s, first productive contact)": lambda i: (b1, post0 + int(first[i])) if has[i] else None,
                   "sustained pushing [contact, +10 s)": lambda i: (post0 + int(first[i]), post0 + int(first[i]) + int(round(10 / bin_s))) if has[i] else None,
                   "no newcomer contact, live to +25 s: [1, 10) s": lambda i: (b1, post0 + int(round(10 / bin_s))) if no_contact_live[i] else None,
                   "treated lane ended before newcomer contact: [1, end)": lambda i: (b1, post0 + int(round(10 / bin_s))) if ended_first[i] else None}
        if arm == "recwd":  # temporary recruitment: identical to rec until robot 4 walks out at +recwd s; anchor there
            wb = post0 + int(round((float(np.nanmedian(pd.to_numeric(Tl.loc[kk, "recwd_at"], errors="coerce"))) - t_) / bin_s))
            windows = {"before withdrawal [-5, 0) s": lambda i: (wb - int(round(5 / bin_s)), wb),
                       "withdrawal [0, 1) s": lambda i: (wb, wb + int(round(1 / bin_s))),
                       "after withdrawal [1, 5) s": lambda i: (wb + int(round(1 / bin_s)), wb + int(round(5 / bin_s))),
                       "after withdrawal [5, 10) s": lambda i: (wb + int(round(5 / bin_s)), wb + int(round(10 / bin_s)))}
        elif arm in ("wd", "ghost", "stay"):
            windows = {"pre-decision [-5, 0) s": windows["pre-decision [-5, 0) s"],
                       "immediate [0, 1) s": lambda i: (post0, b1),
                       "[1, 5) s": lambda i: (b1, post0 + int(round(5 / bin_s))),
                       "[5, 10) s": lambda i: (post0 + int(round(5 / bin_s)), post0 + int(round(10 / bin_s))),
                       "[10, 20) s": lambda i: (post0 + int(round(10 / bin_s)), post0 + int(round(20 / bin_s)))}
        for wname, wf in windows.items():
            for panel in ("all live pairs", "balanced panel (both live to +10 s)"):
                for m in METRICS:
                    vals = np.full(len(kk), np.nan)
                    for i in range(len(kk)):
                        if panel.startswith("balanced") and not balanced[i]:
                            continue
                        w = wf(i)
                        if w is None or w[1] <= w[0]:
                            continue
                        bb = both[i, w[0]:w[1]]
                        if not bb.any():
                            continue
                        vals[i] = np.mean(np.nan_to_num(XT[m][i, w[0]:w[1]][bb]) - np.nan_to_num(XR[m][i, w[0]:w[1]][bb]))
                    v_ = pd.Series(vals).groupby(np.asarray(dec)).mean()
                    c_ = pd.Series(clus).groupby(np.asarray(dec)).first()
                    e_, lo, hi, nn = boot(v_.values, c_.loc[v_.index].values, rng)
                    phases.append({"id": cid, "phase": wname, "panel": panel, "metric": m, "decisions": nn,
                                   "pairs": int(np.isfinite(vals).sum()),
                                   "diff": f"{e_:+.3f} [{lo:+.3f}, {hi:+.3f}]" if np.isfinite(e_) else ""})
        # event-aligned to the newcomer's first productive contact
        if has.any() and arm in ("rec", "hold"):
            for off in range(-int(round(6 / bin_s)), int(round(6 / bin_s)) + 1):
                for m in ("force_inc", "force_new", "switch_inc", "progress_mm"):
                    vals = []
                    for i in np.flatnonzero(has):
                        b_ = post0 + int(first[i]) + off
                        if 0 <= b_ < both.shape[1] and both[i, b_]:
                            vals.append(np.nan_to_num(XT[m][i, b_]) - np.nan_to_num(XR[m][i, b_]))
                    events.append({"id": cid, "metric": m, "t_from_contact_s": off * bin_s,
                                   "diff": round(float(np.mean(vals)), 4) if vals else np.nan, "active_pairs": len(vals)})
        for lab, m_ in (("newcomer reached productive contact by +25 s", has),
                        ("treated lane ended before newcomer contact", ended_first),
                        ("no newcomer contact, treated lane live to +25 s", no_contact_live)):
            phases.append({"id": cid, "phase": lab, "panel": "", "metric": "share of pairs",
                           "decisions": len(set(dec)), "pairs": len(kk), "diff": f"{100 * m_.mean():.1f}%"})
    pd.DataFrame(curves).to_csv(out / "ts_curves.csv", index=False)
    pd.DataFrame(phases).to_csv(out / "ts_phases.csv", index=False)
    pd.DataFrame(events).to_csv(out / "ts_event_aligned.csv", index=False)
    pd.DataFrame(counts).to_csv(out / "ts_active_counts.csv", index=False)

    def md(d):
        if not len(d):
            return "(none)\n"
        d = d.map(lambda x: "" if (isinstance(x, float) and x != x) else str(x))
        return "\n".join(["| " + " | ".join(d.columns) + " |", "|" + "---|" * len(d.columns)]
                         + ["| " + " | ".join(r) + " |" for r in d.values]) + "\n"
    P = pd.DataFrame(phases)
    key = P[(P.panel != "balanced panel (both live to +10 s)") & P.metric.isin(["force_inc", "force_new", "switch_inc", "progress_mm", "rr_new_s", "share of pairs"])]
    C = pd.DataFrame(counts)
    txt = ["# Time-resolved mechanisms", "", "Treated minus control, paired by repeat; per live second unless noted "
           "(switches: count per bin; progress: mm per 0.5 s bin; robot-robot contact: s per 0.5 s bin).", "",
           "## Phases (all live pairs)", "", md(key),
           "## Active pairs at selected times", "", md(C[C.t_rel_s.isin([-1.0, 0.0, 1.0, 5.0, 10.0, 15.0, 20.0])])]
    (out / "ts_report.md").write_text("\n".join(txt))
    print("\n".join(txt))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
