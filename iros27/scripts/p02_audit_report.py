"""IROS 2027 step 02 (corrected audit) + step 04 (noise share of headroom, corrected simulator).

    python iros27/scripts/p02_audit_report.py

Reads the tree23.py audit runs (seed 9002, 40 placements x 5 masses, R = 2 plus one same-stream restore per action):
    with fix     logs/evals/qc-p02-aud-lr1-mA, -mB   (per-lane planner stream, lane_rng = 1)
    without fix  logs/evals/qc-p02-aud-lr0-mA, -mB   (global torch RNG, lane_rng = 0)
Both configurations run identical placements. The -mA/-mB halves are pooled.

Outputs (iros27/outputs/p02/):
  replay_audit.csv     every comparison x configuration x mass: flips each way, disagreement, net, cluster CIs
  noise_headroom.csv   hindsight headroom at cost 0.1 vs noise-only and cross-replicate (reproducible) headroom
  audit_report.md      the tables quoted in the decision report

Definitions
  eligible        src still running at t2 = 20 s (as in v1)
  stay draws      stay0, stay1, stay0b (restored copies of the pair, no robot 3); src = the uninterrupted lane
  recruit draws   rec0, rec1, rec0b (restored copies + robot 3 at 20 s)
  heterogeneity   with independent Bernoulli draws, P(stay != rec) - [P(stay != stay') + P(rec != rec')] / 2
                  = mean over tasks of (p_stay - p_rec)^2, the mean squared *true* per-task effect. Estimated from the
                  restored draws; its square root is the RMS true effect.
  cross-replicate oracle   pick stay/recruit per task from replicate i, score on an independent replicate j (all
                  ordered pairs of {0, 1, 0b}). Unbiased value of knowing one realisation in hindsight; its excess over
                  the best simple rule is the headroom that survives a replay.
Bootstrap: 2000 resamples of the 40 placements (object x goal; shared across masses), seed 20261216.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from itertools import combinations, permutations
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "iros27/outputs/p02"
GROUPS = {"with fix (lane_rng=1)": ["qc-p02-aud-lr1-mA", "qc-p02-aud-lr1-mB"],
          "without fix (lane_rng=0)": ["qc-p02-aud-lr0-mA", "qc-p02-aud-lr0-mB"],
          "walker noise off (lane_rng=1)": ["qc-p02-aud-nf-mA", "qc-p02-aud-nf-mB"]}
STAY, REC, REPS = ("stay0", "stay1", "stay0b"), ("rec0", "rec1", "rec0b"), ("0", "1", "0b")
COMPS = [("stay/stay", "src", "stay0", "uninterrupted vs restored stay (the v1 sham)"),
         ("stay/stay", "stay0", "stay0b", "two restores, same planner stream"),
         ("stay/stay", "stay0", "stay1", "two restores, different streams"),
         ("rec/rec", "rec0", "rec0b", "two restores, same stream"),
         ("rec/rec", "rec0", "rec1", "two restores, different streams"),
         ("stay/rec", "stay0", "rec0", "treatment, replicate 0"),
         ("stay/rec", "stay1", "rec1", "treatment, replicate 1"),
         ("stay/rec", "stay0b", "rec0b", "treatment, replicate 0b"),
         ("stay/rec", "src", "rec0", "v1-style: uninterrupted stay vs restored recruit")]
V1 = {"20": 25.37, "40": 16.89, "60": 19.29, "80": 11.08, "100": 1.62, "all": 14.82}  # v1 confirm k2a vs k2null
COST, B = 0.10, 2000
rng = np.random.default_rng(20261216)


def load(names):
    tw = defaultdict(dict)
    for n in names:
        for r in csv.DictReader(open(ROOT / "logs/evals" / n / "episodes.csv")):
            m = str(int(float(r["mass"])))
            tw[(m, r["object"], r["scenario"], r["rep"])][r["arm"]] = r
    keys = sorted(k for k, t in tw.items() if t["src"]["ended_t2"] == "0")
    mass = np.array([k[0] for k in keys])
    clus_names = sorted({k[1:] for k in keys})
    clus = np.array([clus_names.index(k[1:]) for k in keys])
    Y = {a: np.array([int(tw[k][a]["success"]) for k in keys]) for a in ("src",) + STAY + REC}
    return mass, clus, len(clus_names), Y


def boot(stat, clus, nc):
    """stat(idx) over task indices; resample placement clusters."""
    members = [np.flatnonzero(clus == c) for c in range(nc)]
    vals = []
    for _ in range(B):
        pick = rng.integers(0, nc, nc)
        idx = np.concatenate([members[c] for c in pick])
        vals.append(stat(idx))
    return np.percentile(vals, [2.5, 97.5])


def disagree(Y, pairs, ix):
    return 100 * np.mean([np.mean(Y[a][ix] != Y[b][ix]) for a, b in pairs])


def hetero(Y, ix):
    ss = disagree(Y, list(combinations(STAY, 2)), ix)
    rr = disagree(Y, list(combinations(REC, 2)), ix)
    sr = disagree(Y, [(s, r) for s in STAY for r in REC], ix)
    return sr - (ss + rr) / 2, ss, rr, sr


def payoffs(Y, ix):
    ys = {r: Y["stay" + r][ix].astype(float) for r in REPS}
    yr = {r: Y["rec" + r][ix] - COST for r in REPS}
    return ys, yr


def headroom(Y, mass, ix):
    ys, yr = payoffs(Y, ix)
    m = mass[ix]
    Ys = np.mean([ys[r] for r in REPS], 0)
    Yr = np.mean([yr[r] for r in REPS], 0)
    never, always = Ys.mean(), Yr.mean()
    # best per-mass fixed action, chosen and scored on the replicate-averaged outcomes (in-sample; favours simple rules)
    per_mass = np.where(np.isin(m, [mm for mm in set(m) if Yr[m == mm].mean() > Ys[m == mm].mean()]), Yr, Ys).mean()
    simple = max(never, always, per_mass)
    single = np.mean([np.maximum(ys[r], yr[r]).mean() for r in REPS])            # hindsight on one realisation
    noise = np.mean([np.maximum(ys[a], ys[b]).mean() - ys[a].mean() for a, b in permutations(REPS, 2)])
    noise_v1 = np.maximum(Y["src"][ix], ys["0"]).mean() - Y["src"][ix].mean()  # v1 definition: max(src, sham) - src
    cross = np.mean([np.where(yr[i] > ys[i], yr[j], ys[j]).mean() for i, j in permutations(REPS, 2)])
    avg2 = np.mean([np.where(yr[a] + yr[b] > ys[a] + ys[b], yr[j], ys[j]).mean()
                    for j in REPS for a, b in [tuple(x for x in REPS if x != j)]])
    return {"never call": never, "always call": always, "best per-mass fixed rule": per_mass, "best simple": simple,
            "hindsight ceiling (one realisation)": single, "hindsight headroom": single - simple,
            "noise-only ceiling gain: best of two stay draws": noise, "noise-only gain, v1 definition (src vs sham)": noise_v1,
            "cross-replicate oracle (decide on i, score on j)": cross, "reproducible headroom (cross - best simple)": cross - simple,
            "oracle on mean of 2 replicates, scored on 3rd": avg2, "reproducible headroom, 2-replicate oracle": avg2 - simple}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rows, hrows, md = [], [], []
    data = {g: load(n) for g, n in GROUPS.items()
            if all((ROOT / "logs/evals" / x / "episodes.csv").exists() for x in n)}
    for g, (mass, clus, nc, Y) in data.items():
        for m in ["20", "40", "60", "80", "100", "all"]:
            ix0 = np.arange(len(mass)) if m == "all" else np.flatnonzero(mass == m)
            sub = lambda idx, ix0=ix0: np.intersect1d(idx, ix0) if m != "all" else idx  # noqa: E731
            bootm = lambda f: boot(lambda idx: f(sub(idx)), clus, nc)  # noqa: E731
            base = {"configuration": g, "mass": m, "eligible": len(ix0)}
            for fam, a, b, what in COMPS:
                ya, yb = Y[a][ix0], Y[b][ix0]
                lo, hi = bootm(lambda idx, a=a, b=b: 100 * np.mean(Y[a][idx] != Y[b][idx]))
                nlo, nhi = bootm(lambda idx, a=a, b=b: 100 * np.mean(Y[b][idx] - Y[a][idx]))
                rows.append({**base, "family": fam, "comparison": f"{a} vs {b}", "what": what,
                             "first_success_second_fail": int(((ya == 1) & (yb == 0)).sum()),
                             "first_fail_second_success": int(((ya == 0) & (yb == 1)).sum()),
                             "disagreement_pct": round(100 * np.mean(ya != yb), 2), "dis_lo": round(lo, 2), "dis_hi": round(hi, 2),
                             "net_second_minus_first_pp": round(100 * np.mean(yb - ya), 2), "net_lo": round(nlo, 2), "net_hi": round(nhi, 2),
                             "v1_confirm_sham_pct": V1[m] if (a, b) == ("src", "stay0") else ""})
            h, ss, rr, sr = hetero(Y, ix0)
            hlo, hhi = bootm(lambda idx: hetero(Y, idx)[0])
            rows.append({**base, "family": "summary", "comparison": "mean over all draw pairs", "what":
                         "stay/stay, rec/rec, stay/rec mean disagreement; heterogeneity = sr - (ss+rr)/2 = mean (p_stay-p_rec)^2",
                         "stay_stay_pct": round(ss, 2), "rec_rec_pct": round(rr, 2), "stay_rec_pct": round(sr, 2),
                         "heterogeneity_pct": round(h, 2), "het_lo": round(hlo, 2), "het_hi": round(hhi, 2),
                         "rms_true_effect_pp": round(100 * np.sqrt(max(h, 0) / 100), 1),
                         "noise_share_of_stay_rec_discordance_pct": round(100 * (ss + rr) / 2 / sr, 1) if sr else ""})
            H = headroom(Y, mass, ix0)
            for k, v in H.items():
                lo, hi = bootm(lambda idx, k=k: headroom(Y, mass, idx)[k])
                hrows.append({**base, "cost": COST, "quantity": k, "value_pp_or_payoff": round(100 * v, 2) if
                              ("headroom" in k or "gain" in k) else round(v, 4),
                              "lo": round(100 * lo if ("headroom" in k or "gain" in k) else lo, 3),
                              "hi": round(100 * hi if ("headroom" in k or "gain" in k) else hi, 3)})
    for p, R in (("replay_audit.csv", rows), ("noise_headroom.csv", hrows)):
        keys = []
        for r in R:
            keys += [k for k in r if k not in keys]
        with open(OUT / p, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=keys)
            w.writeheader()
            w.writerows(R)

    # ---- markdown summary
    md.append("# Corrected replay audit (seed 9002, 40 placements x 5 masses, 95% placement-cluster CIs)\n")
    md.append("## 1. How much of the v1 14.8% remains (uninterrupted stay vs restored stay)\n")
    G2 = "walker noise off (lane_rng=1)"
    have2 = G2 in data
    md.append("| mass | v1 confirm | without fix | with fix | with fix: two restores, same stream | with fix: different streams |"
              + (" noise off: v1 sham | noise off: same stream | noise off: different streams |" if have2 else ""))
    md.append("|---|---|---|---|---|---|" + ("---|---|---|" if have2 else ""))
    get = lambda g, m, c: next(r for r in rows if r["configuration"] == g and r["mass"] == m and r["comparison"] == c)  # noqa: E731
    G1, G0 = list(GROUPS)[:2]
    fmt = lambda r: f"{r['disagreement_pct']:.1f} [{r['dis_lo']:.1f}, {r['dis_hi']:.1f}]"  # noqa: E731
    for m in ["20", "40", "60", "80", "100", "all"]:
        md.append(f"| {m} | {V1[m]:.1f} | {fmt(get(G0, m, 'src vs stay0'))} | {fmt(get(G1, m, 'src vs stay0'))} | "
                  f"{fmt(get(G1, m, 'stay0 vs stay0b'))} | {fmt(get(G1, m, 'stay0 vs stay1'))} |"
                  + (f" {fmt(get(G2, m, 'src vs stay0'))} | {fmt(get(G2, m, 'stay0 vs stay0b'))} | {fmt(get(G2, m, 'stay0 vs stay1'))} |"
                     if have2 else ""))
    for g in data:
        md.append(f"\n## 2. Disagreement by family and direction: {g}\n")
        md.append("| mass | family | comparison | n | 1->0 | 0->1 | disagree % [CI] | net pp [CI] |")
        md.append("|---|---|---|---|---|---|---|---|")
        for m in ["20", "40", "60", "80", "100", "all"]:
            for r in rows:
                if r["configuration"] == g and r["mass"] == m and r["family"] != "summary":
                    md.append(f"| {m} | {r['family']} | {r['comparison']} | {r['eligible']} | {r['first_success_second_fail']} | "
                              f"{r['first_fail_second_success']} | {fmt(r)} | {r['net_second_minus_first_pp']:+.1f} "
                              f"[{r['net_lo']:+.1f}, {r['net_hi']:+.1f}] |")
        md.append(f"\n### Noise vs real heterogeneity ({g})\n")
        md.append("| mass | stay/stay % | rec/rec % | stay/rec % | heterogeneity E[(p_s-p_r)^2] % [CI] | RMS true effect pp | noise share of stay/rec discordance |")
        md.append("|---|---|---|---|---|---|---|")
        for m in ["20", "40", "60", "80", "100", "all"]:
            r = next(r for r in rows if r["configuration"] == g and r["mass"] == m and r["family"] == "summary")
            md.append(f"| {m} | {r['stay_stay_pct']:.1f} | {r['rec_rec_pct']:.1f} | {r['stay_rec_pct']:.1f} | {r['heterogeneity_pct']:.1f} "
                      f"[{r['het_lo']:.1f}, {r['het_hi']:.1f}] | {r['rms_true_effect_pp']} | {r['noise_share_of_stay_rec_discordance_pct']}% |")
        md.append(f"\n### Headroom at cost 0.1 ({g}; payoffs in success units, headroom in pp)\n")
        qs = ["best simple", "hindsight headroom", "noise-only ceiling gain: best of two stay draws",
              "reproducible headroom (cross - best simple)", "reproducible headroom, 2-replicate oracle"]
        md.append("| mass | " + " | ".join(qs) + " |")
        md.append("|---" * (len(qs) + 1) + "|")
        for m in ["20", "40", "60", "80", "100", "all"]:
            cells = []
            for q in qs:
                r = next(r for r in hrows if r["configuration"] == g and r["mass"] == m and r["quantity"] == q)
                cells.append(f"{r['value_pp_or_payoff']} [{r['lo']:.2f}, {r['hi']:.2f}]")
            md.append(f"| {m} | " + " | ".join(cells) + " |")
    (OUT / "audit_report.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
