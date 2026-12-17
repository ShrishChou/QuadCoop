"""IROS 2027 step 04: how much improvement is available at the 2 -> 3 decision (development logs only).

All v1 kc trees are development data now (plan step 05). The mass threshold is fitted on seeds 1001-1003 and every
quantity is reported on 7100 + 7900 (v1 dev) and 8101-8106 (v1 confirmation, inspected in v1 = historical).

    python iros27/scripts/p04_headroom.py   ->  iros27/outputs/p04/{classes.csv, headroom.csv, budget_ceiling.csv, *.png}

Payoff at cost c of action a in {0 stay, 1 recruit}: Y(a) - c a. A dispatcher's payoff uses the realised outcome of
the action it chose. The hindsight ceiling picks the better realised branch per decision; it is optimistic under
simulator noise. The noise ceiling picks the better of stay and its restored copy (k2null) with no cost: the gain an
"oracle" gets from replay noise alone.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from k_confirm import tasks_of  # noqa: E402

GROUPS = {"train": (1001, 1002, 1003), "dev": (7100, 7900), "confirm": (8101, 8102, 8103, 8104, 8105, 8106)}
COSTS = (0.0, 0.05, 0.1, 0.2)
BUDGETS = (0.10, 0.25, 0.50, 0.75)
OUT = ROOT / "iros27/outputs/p04"


def payoff(y_stay, y_rec, a, c):
    """Realised payoff of choosing a (0/1, may be fractional for tied allocations) at cost c per request."""
    return (1 - a) * y_stay + a * y_rec - c * a


def _selftest():
    # both succeed: recruiting only costs
    assert payoff(1, 1, 1, 0.1) == 0.9 and payoff(1, 1, 0, 0.1) == 1.0
    # rescue: recruit gains 1 - c
    assert payoff(0, 1, 1, 0.1) == 0.9 and payoff(0, 1, 0, 0.1) == 0.0
    # disruption and both-fail
    assert payoff(1, 0, 1, 0.1) == -0.1 + 0.0 and payoff(0, 0, 1, 0.2) == -0.2
    y0, y1 = np.array([1, 0, 1, 0]), np.array([1, 1, 0, 0])
    orac = np.maximum(payoff(y0, y1, 0, 0.1), payoff(y0, y1, 1, 0.1))
    assert np.allclose(orac, [1.0, 0.9, 1.0, 0.0])


def load(seeds):
    ts = [t for t in tasks_of([f"logs/evals/kc-s{s}" for s in seeds]) if t["elig"]]
    y0 = np.array([t["keep"] for t in ts])
    y1 = np.array([t["add"] for t in ts])
    yn = np.array([t["nul"] for t in ts])
    return ts, y0, y1, yn


def main() -> int:
    _selftest()
    OUT.mkdir(parents=True, exist_ok=True)
    tr, t0, t1, _ = load(GROUPS["train"])
    masses = sorted({t["mass"] for t in tr})
    uplift = {m: float(np.mean([b - a for t, a, b in zip(tr, t0, t1) if t["mass"] == m])) for m in masses}

    # ---- class counts by mass, goal, shape (all groups)
    cls_rows = []
    for g, seeds in GROUPS.items():
        ts, y0, y1, yn = load(seeds)
        dims = {"mass": [f"{t['mass']:g} kg" for t in ts], "goal": [t["key"][2] for t in ts],
                "shape": [t["object"] for t in ts]}
        for dim, lab in dims.items():
            lab = np.array(lab)
            for v in ["all"] + sorted(set(lab), key=lambda s: (len(s), s)):
                ix = np.ones(len(ts), bool) if v == "all" else lab == v
                a, b, n_ = y0[ix], y1[ix], yn[ix]
                cls_rows.append({"seeds": g, "dim": dim, "level": v, "decisions": int(ix.sum()),
                                 "rescue": int(((a == 0) & (b == 1)).sum()), "disruption": int(((a == 1) & (b == 0)).sum()),
                                 "both_succeed": int(((a == 1) & (b == 1)).sum()), "both_fail": int(((a == 0) & (b == 0)).sum()),
                                 "stay_vs_sham_disagree": int((a != n_).sum()),
                                 "baseline_success_pct": round(100 * a.mean(), 2),
                                 "recruit_gain_pp": round(100 * (b - a).mean(), 2)})
    with open(OUT / "classes.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(cls_rows[0]))
        w.writeheader()
        w.writerows(cls_rows)

    # ---- payoff headroom at each cost
    head = []
    for g in ("dev", "confirm"):
        ts, y0, y1, yn = load(GROUPS[g])
        n = len(ts)
        mrule = lambda c: np.array([float(uplift[t["mass"]] > c) for t in ts])  # noqa: E731
        for c in COSTS:
            pol = {"never call": np.zeros(n), "always call": np.ones(n), "mass threshold (train uplift > c)": mrule(c)}
            P = {k: payoff(y0, y1, a, c) for k, a in pol.items()}
            ceil = np.maximum(payoff(y0, y1, 0, c), payoff(y0, y1, 1, c))
            noise = np.maximum(y0, yn)  # best of two copies of the same action, no cost
            best_simple = max(P, key=lambda k: P[k].mean())
            for k, v in P.items():
                head.append({"seeds": g, "cost": c, "policy": k, "payoff": round(v.mean(), 5),
                             "request_rate_pct": round(100 * pol[k].mean(), 2), "success_pct": round(100 * ((1 - pol[k]) * y0 + pol[k] * y1).mean(), 2),
                             "decisions": n})
            head.append({"seeds": g, "cost": c, "policy": "hindsight ceiling (best realised branch)", "payoff": round(ceil.mean(), 5),
                         "request_rate_pct": round(100 * float(((payoff(y0, y1, 1, c) > payoff(y0, y1, 0, c))).mean()), 2),
                         "success_pct": "", "decisions": n})
            head.append({"seeds": g, "cost": c, "policy": "ceiling minus best simple (pp)",
                         "payoff": round(100 * (ceil.mean() - P[best_simple].mean()), 3), "request_rate_pct": "",
                         "success_pct": "", "decisions": n, "note": f"best simple = {best_simple}"})
            head.append({"seeds": g, "cost": c, "policy": "noise ceiling: max(stay, stay copy) - stay (pp)",
                         "payoff": round(100 * (noise.mean() - y0.mean()), 3), "request_rate_pct": "", "success_pct": "",
                         "decisions": n, "note": "what an oracle over two copies of the SAME action gains"})
    keys = []
    for r in head:
        keys += [k for k in r if k not in keys]
    with open(OUT / "headroom.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(head)

    # ---- budget ceiling: up to K positive-gain decisions, and exactly K (ties broken by a fixed hash)
    bud = []
    for g in ("dev", "confirm"):
        ts, y0, y1, yn = load(GROUPS[g])
        n = len(ts)
        u = y1 - y0
        h = np.array([hash(str(t["key"])) % 1_000_003 for t in ts])
        order = np.lexsort((h, -u))  # best gain first, fixed hash among ties
        noise_u = yn - y0
        nord = np.lexsort((h, -noise_u))
        for b in BUDGETS:
            K = int(round(b * n))
            top = order[:K]
            upto = u[top][u[top] > 0].sum()
            exact = u[top].sum()
            mass_ord = np.lexsort((h, -np.array([uplift[t["mass"]] for t in ts])))[:K]
            bud.append({"seeds": g, "budget_pct": int(100 * b), "K": K, "decisions": n,
                        "ceiling_up_to_K_net": int(upto), "ceiling_exactly_K_net": int(exact),
                        "noise_ceiling_exactly_K_net": int(noise_u[nord[:K]].sum()),
                        "mass_rule_K_net": int(u[mass_ord].sum()), "random_K_net_expected": round(u.mean() * K, 1)})
    with open(OUT / "budget_ceiling.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(bud[0]))
        w.writeheader()
        w.writerows(bud)

    _plots(cls_rows)
    for r in head:
        if r["cost"] == 0.1:
            print(r)
    for r in bud:
        print(r)
    return 0


def _plots(rows):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    INK, INK2, GRID = "#191919", "#666666", "#e7e7e7"
    CLS = (("rescue", "Rescue (only recruit succeeds)", "#257de0"), ("disruption", "Disruption (only stay succeeds)", "#f47230"),
           ("both_succeed", "Both succeed", "#00b894"), ("both_fail", "Both fail", "#f2a600"))
    plt.rcParams.update({"font.size": 9, "axes.edgecolor": INK2, "axes.labelcolor": INK2, "xtick.color": INK2,
                         "ytick.color": INK2, "text.color": INK})
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.6), gridspec_kw={"width_ratios": [5, 4, 10]})
    for ax, dim, title in zip(axes, ("mass", "goal", "shape"), ("By mass", "By goal", "By shape")):
        R = [r for r in rows if r["seeds"] == "confirm" and r["dim"] == dim and r["level"] != "all"]
        labs = [r["level"] for r in R]
        x = np.arange(len(R))
        bottom = np.zeros(len(R))
        for k, lab, col in CLS:
            v = np.array([100 * r[k] / r["decisions"] for r in R])
            ax.bar(x, v - 0.6, bottom=bottom + 0.3, color=col, width=0.72, label=lab, linewidth=0)
            bottom += v
        sham = np.array([100 * r["stay_vs_sham_disagree"] / r["decisions"] for r in R])
        ax.scatter(x, 100 - sham, marker="_", s=260, color=INK, linewidths=2, zorder=5,
                   label="Stay-vs-sham disagreement\n(read down from 100%)")
        ax.set_xticks(x, labs, rotation=35 if dim != "mass" else 0, ha="right" if dim != "mass" else "center")
        ax.set_ylim(0, 100)
        ax.set_title(title, color=INK, fontsize=10, loc="left")
        ax.yaxis.grid(True, color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    axes[0].set_ylabel("Share of eligible 2→3 decisions (%)")
    h, l_ = axes[0].get_legend_handles_labels()
    fig.legend(h, l_, loc="lower center", ncol=5, frameon=False, fontsize=8.5)
    fig.suptitle("Paired outcomes at the 20 s pair decision (v1 confirmation seeds 8101–8106, 3,388 decisions)",
                 x=0.01, ha="left", color=INK, fontsize=11)
    fig.tight_layout(rect=(0, 0.08, 1, 0.95))
    fig.savefig(OUT / "paired_classes.png", dpi=180)
    plt.close(fig)

    # discordance vs sham, by mass, all three seed groups
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.6), sharey=True)
    for ax, g in zip(axes, ("train", "dev", "confirm")):
        R = [r for r in rows if r["seeds"] == g and r["dim"] == "mass" and r["level"] != "all"]
        x = np.arange(len(R))
        disc = [100 * (r["rescue"] + r["disruption"]) / r["decisions"] for r in R]
        sham = [100 * r["stay_vs_sham_disagree"] / r["decisions"] for r in R]
        ax.bar(x - 0.19, disc, 0.36, color="#257de0", label="Recruit vs stay disagree")
        ax.bar(x + 0.19, sham, 0.36, color="#f47230", label="Stay vs restored stay disagree (noise)")
        ax.set_xticks(x, [r["level"] for r in R])
        ax.set_title(f"{g} seeds (n = {sum(r['decisions'] for r in R)})", loc="left", fontsize=10, color=INK)
        ax.yaxis.grid(True, color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    axes[0].set_ylabel("Decisions whose two branches differ (%)")
    h, l_ = axes[0].get_legend_handles_labels()
    fig.legend(h, l_, loc="lower center", ncol=2, frameon=False)
    fig.suptitle("Treatment discordance vs replay-noise discordance at the 20 s pair decision", x=0.01, ha="left",
                 color=INK, fontsize=11)
    fig.tight_layout(rect=(0, 0.1, 1, 0.93))
    fig.savefig(OUT / "discordance_vs_sham.png", dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    raise SystemExit(main())
