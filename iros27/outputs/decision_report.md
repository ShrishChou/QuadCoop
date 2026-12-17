# QuadCoop IROS 2027: which contribution should lead (decision report, updated 16 Dec 2026, 11:30)

> **Superseded in part (16 Dec, evening):** see `pd/feasibility_report.md`. The team-composition dev grid points to a mechanism-focused paper:
> - third robot adds force, fourth displaces it;
> - releasing robot 4 gives +11 to +22 pp;
> - there is no reproducible headroom over fixed team-size rules.
>
> The restore deficit noted below is chance (log B7).

## Recommendation

**Lead with the fourth-robot interference result (H2).** On the development seeds:
- adding a fourth robot with joint re-planning lowers success by 5.0 pp against a like-for-like sham;
- the measured mechanism is coherent: the incumbent robots switch contacts and lose goal-directed force;
- holding the incumbents' contacts removes the switching and restores their force, recovering about half of the loss.

It still needs the fresh intervention seeds to confirm it.

**Use the noise-aware counterfactual evaluation as the paper's method**, a contribution in its own right:
- exact restores still disagree on about 17–21% of outcomes;
- 64–86% of the hindsight headroom is replay noise.

**Report the dispatch result (H1) as a pre-specified secondary test.** On the v1 seeds no push-observing predictor beats
a strong static model, and a positive fresh-seed result is unlikely and could only be small.

This follows the plan's existing §4 rule: "the mechanism study leads if dispatch fails and the intervention contrasts
hold against the k3null sham". No amendment is needed. H1 was not assumed negative: it is tested on fresh seeds under
the frozen protocol and reported either way.

**Changes since the 09:00 version of this report:**
- the intervention C development runs finished;
- the apparent batch-layout effect was a bug in the lane-shuffle code (§1), not physics;
- restored copies in the four-robot tree do worse than the uninterrupted lane (§4). The contrasts use the restored sham
  for that reason.

## Evidence

All numbers are at cost 0.1 unless stated. Intervals are 95% placement-cluster bootstrap intervals.

### 1. Simulator replay noise is large, and the restore is not its cause

Corrected replay audit:
- Seed 9002, 40 placements × 5 masses, 189 eligible decisions per configuration.
- Each action has 3 replicate copies.
- Source: `outputs/p02/audit_report.md`.

**The restore is exact.** At the copy, observations, first actions and contact assignments are identical.

**Yet copies of the same action still disagree.** With the per-lane random-stream fix:
- two restores of the same stay disagree on **16.9% [11.8, 22.5]** of decisions;
- uninterrupted vs restored stay (the v1 sham) disagree on **20.6% [14.3, 27.4]**.

Without the fix the v1 sham comparison gives 15.8% [10.6, 21.3], and the original v1 figure was 14.8%. **All of the
original 14.8% remains.** The fix removes a real bug, but the bug did not cause the noise.

**Correction (16 Dec, afternoon): most of this noise is the walkers' training observation noise, left switched on.** The coop environment builds each frozen walker's input from its training configuration, so every robot's walker receives fresh random observation noise at every step (discrepancy log B8). With it off, a restored copy agrees to ~1e-6 one step later; chaotic amplification of GPU-level differences remains (2–4 cm after 5 s). **Update (16 Dec, evening):** the noise-off audit (189 decisions) still shows 15.3% same-stream stay/stay disagreement (16.9% with noise), so outcome-level disagreement is intrinsic chaotic sensitivity, not the injected noise. Noise is 63–80% of the hindsight headroom in every configuration; reproducible headroom at cost 0.1 is 2.5 pp [-0.5, 4.2] with noise off. The original text follows.

**The noise comes from the GPU physics solver.** At 8 s, before anything is copied, 65% of lanes running the identical
task already differ from each other, by up to 1.29 m. MuJoCo-Warp has no deterministic mode. The noise feeds into
whether the push succeeds within the horizon.

**Disagreement by family** (with fix, all masses; flips counted in both directions):

| family | disagreement | direction |
|---|---|---|
| stay vs stay (all draw pairs) | 18.0% | symmetric (17 vs 15 flips for two same-stream restores) |
| recruit vs recruit | 16.6% | symmetric within noise |
| stay vs recruit | 22.3% | 13 vs 30 and 11 vs 32 in favour of recruiting (replicates 1 and 0b) |

**By mass:**
- Stay-vs-stay disagreement is 32%, 23%, 21%, 12% and 2% at 20, 40, 60, 80 and 100 kg.
- Replay noise accounts for **78% (with fix) and 63% (without fix)** of stay-vs-recruit discordance. At 20–60 kg the
  share is 78–98%.
- With the fix, the real differences between tasks, E[(p_stay − p_recruit)²], are clearly above zero only at 80 kg, and overall at
  5.0 [2.1, 8.2]%.

**Batch layout: retracted.** An earlier version of this report said that shuffling lanes doubled the noise. That run had
a bug: with `--shuffle-lanes`, `tree23.py` paired each source lane with a copy lane by position, so copies landed on
other tasks. At the copy, observations differed by up to 3,216 and objects were 13 m apart. The bug is fixed: each
arm's lanes are now kept in task order. The corrected check (`qc-p02-dbg-lr1-fwd-shuf7b`) is queued.

Copy order, the part not affected by the bug, shows no detectable effect on seed 9001: same-stream restores disagree on 27%
in forward order and 14% in reverse, with overlapping CIs, and the restore is exact in both. The development layout
stays fixed for the fresh runs in any case.

**Consequence.** Labels such as "rescue" or "disruption" on a single decision are mostly noise at 20–60 kg. Only
average effects and replicate-based quantities can be interpreted.

### 2. Most of the hindsight headroom is noise

The hindsight ceiling picks the better branch per decision after seeing the outcome. Compare it with a cross-replicate
oracle: it decides from one replicate and is scored on an independent one, which gives an unbiased estimate of the
headroom that survives a replay. In the table, "best simple rule" is the best of never, always and per-mass recruiting.

| configuration | hindsight headroom over best simple rule | headroom that survives a replay | oracle using 2 replicates |
|---|---|---|---|
| with fix | 12.9 pp | 1.8 pp [−1.5, 2.7] | 2.6 pp [−1.1, 3.8] |
| without fix | 14.9 pp | 4.4 pp [0.1, 5.8] | 5.4 pp [0.7, 7.1] |

**Noise is 64–86% of the hindsight headroom.** The headroom on the v1 data (12.6 pp) is therefore not a target. Even a
predictor that knew each task's true response would gain about **2–5 pp** over the per-mass rule.

The audit is one seed with 40 placements. Because the best simple rule is picked within each resample, the intervals for
headroom are approximate.

### 3. H1: observing the push adds no detectable value over a strong static model

Design:
- v1 training seeds for fitting, dev seeds for selection, v1 confirmation seeds for evaluation;
- 3,388 decisions;
- 10,000 resamples;
- `outputs/p06/static_vs_dynamic.csv`.

The strong static model uses mass, object, goal and starting placement, with their interactions.

| predictor vs strong static (calibrated rule, cost 0.1) | difference (pp) | 95% CI |
|---|---|---|
| v1 frozen dispatcher | +0.76 | [−0.10, 1.63] |
| static + dynamic | +0.38 | [−0.16, 0.90] |
| static + motion | +0.24 | [−0.28, 0.75] |
| mass + object | −0.74 | [−1.46, −0.03] |
| dynamic only | −1.13 | [−2.19, −0.04] |
| stall rule | −1.41 | [−2.50, −0.31] |

**At other costs, the dev-tuned threshold and every equal budget (10, 25, 50, 75%):** no predictor beats strong static.
Only the push-only rules are significantly worse. Placebo checks, which swap the recruit branch for a stay copy, are
null for every predictor.

**Within-mass ranking gap (v1 endpoint B):**
- Strong static alone reaches 10.9 of the v1 rule's 11.9 pp.
- Static + dynamic exceeds static by +2.6 [0.04, 4.02], a marginal result.
- Most of what v1 credited to observing the push is information about object, goal and placement.

**Power of the fresh-seed test.** With 3,388 decisions and two repeats per action, the expected 95% half-width is about
0.7 pp. That gives roughly 55% power if +0.76 pp were the true effect; doubling placements raises power to about 85%.
Section 2 caps the whole space for any predictor at about 2–5 pp. A positive H1 result is therefore possible but
unlikely, and it cannot be large.

### 4. H2: the fourth robot hurts through incumbent disruption, and holding contacts recovers about half

Design:
- `chain4_branch.py --hold-s 10 --mech-window 10`;
- seeds 1001–1003 at 20, 60 and 100 kg, 836 eligible trios (639 where robot 4 found a compatible free contact);
- paired cluster bootstrap;
- outputs in `outputs/p07/dev_report.md`, `dev_outcomes.csv` and `dev_mechanism.csv`.

The arms:
- **k3:** stay at three robots, uninterrupted lane;
- **k3null:** restored copy of k3, the sham;
- **k4:** robot 4 joins with joint re-planning;
- **k4h:** robot 4 joins and the incumbents' contacts are held for 10 s.

k3null, k4 and k4h are all restored copies, so they are compared with each other.

**Success, all eligible trios (pp):**

| contrast | all masses | 20 kg | 60 kg | 100 kg |
|---|---|---|---|---|
| k4 − k3null (total effect of the fourth robot) | **−5.0 [−8.1, −1.9]** | −0.9 [−6.5, 5.0] | **−9.9 [−15.4, −4.3]** | −3.7 [−8.3, 0.9] |
| k4h − k3null | −2.6 [−5.5, 0.2] | −3.0 | −5.3 | +0.0 |
| k4h − k4 (effect of the hold) | +2.4 [−0.6, 5.4] | −2.2 | +4.6 [−0.7, 10.0] | +3.7 |
| k4h − k4, feasible subset (secondary) | **+4.2 [+0.6, +7.7]** | +0.0 | **+7.7 [+1.4, +13.7]** | +4.3 |

**Mechanism, 10 s after the call (eligible-trio means):**

| measure | k3null | k4 | k4h |
|---|---|---|---|
| incumbent contact switches | 2.9 | **5.0** | **0.9** |
| incumbent goal-directed force (N) | 134.7 | **108.8** | 132.8 |
| whole-team goal-directed force, including robot 4 (N) | 134.7 | **119.1** | 136.5 |
| robot 4's own goal force (N) | 0 | 10.2 | 3.7 |
| corrective yaw torque, whole team | 15.4 | 11.3 | 13.2 |
| incumbent time without a productive push (s, summed) | 19.6 | 21.0 | 19.8 |
| robot–robot contact share | 0.16 | **0.28** | **0.27** |
| object progress (m) | 0.42 | **0.36** | 0.43 |
| robot 4 falls | 0 | 2.3% | 1.1% |

**Reading.**
- Under joint re-planning, the fourth robot makes the team weaker in the first 10 s: total goal force is lower than the
  trio's (119 vs 135 N). The incumbents switch contacts and push less, and robot 4 adds little because it arrives 3–6 s
  after the call.
- The hold removes the switching and restores incumbent force and progress. It does not make the fourth robot useful,
  and it does not reduce crowding (robot–robot contact share stays at 0.27). That probably explains the remaining
  −2.6 pp.
- The harm concentrates at 60 kg.

**Update: the restore is exact; the bias is not a restore defect** (step-level probe; the extra failures in the copy are late, not at the copy; discrepancy log B7). It is most likely chance and is being replicated. The original caveat follows.

**Caveat: sham bias in this tree.** The restored copy k3null does worse than the uninterrupted k3 by 3.9 pp
[−6.5, −1.6], with more robot-1 falls (8.4% vs 6.3%), even though the window mechanism measures are identical. In the
three-robot tree (`tree23.py`, scripted pair) the restore shows no such bias. So something in the learned-pair tree is
not restored exactly. It affects every restored arm equally, so the contrasts above are like for like, but against k3
the harm would be overstated (−9.0). It must be found and fixed, or at least characterised, before the fresh
intervention seeds.

**Power of the fresh intervention test.**
- With 3 fresh seeds (about 840 trios), power is about 90% for k4 − k3null at −5 pp and about 35% for k4h − k4 at
  +2.4 pp.
- With 6 seeds, power for k4h − k4 rises to about 60%.
- The mechanism contrasts (switches, incumbent force) have very large effects and near-certain power.

### 5. Reproducibility of v1 (already established)

- The frozen dispatcher and Table V reproduce exactly.
- An environment re-run of seed 8101 matches the committed tree within noise:
  - task-level agreement is 79–81%, the replay-noise floor;
  - k3 − k2a is +11.6 committed vs +16.4 re-run.

## The paper this supports

**Working title:** "When adding a robot hurts: incumbent disruption in cooperative pushing, measured under simulator
noise."

1. **Method.** Branching counterfactual trees with replicate-based noise accounting: same-action sham copies, a
   cross-replicate oracle, cluster bootstrap, and a pre-registered fresh-seed protocol.
2. **Finding 1 (primary, needs the fresh seeds).** A fourth robot lowers success because joint re-planning disrupts the
   incumbents: more switches, less force, less progress. Holding their contacts removes the disruption and recovers
   part of the loss. The remaining deficit is crowding.
3. **Finding 2 (complete).** GPU replay noise accounts for most per-decision "rescues" and "disruptions" and most of
   the hindsight headroom, even with an exact restore.
4. **Finding 3 (secondary).** Whether watching the push improves the decision to recruit robot 3 beyond a strong static
   model, on fresh seeds. The v1 seeds suggest at most about 1 pp.

If the fresh seeds do not reproduce k4 − k3null < 0, Finding 2 leads, with H1 and H2 reported as nulls.

## What needs your decision before the freeze

1. **Primary intervention endpoints.** I propose:
   - primary: k4 − k3null (all eligible trios);
   - key secondary: k4h − k4;
   - mechanism endpoints: incumbent switches and incumbent force in the 10 s window.
2. **Size of the fresh intervention test.** Use 6 seeds instead of 3 by adding 8724–8726 (unused): this gives about 60%
   rather than 35% power for the hold effect, at about 6 extra GPU-hours.
3. **Placements per seed for the 2 → 3 test** (seeds 8701–8706): 3 or 6. Six gives about 85% power instead of 55%. I
   recommend 6.
4. **Approve the freeze commit**, after the chain4 sham bias is diagnosed. It holds the protocol, the strong static model
   file and the script hashes. The fresh seeds stay unrun until then.

## Schedule (no December dependency on human reviewers)

| dates | work |
|---|---|
| 16–18 Dec | diagnose and fix the chain4 sham bias; corrected shuffle check; write the strong static model file; freeze commit |
| 18–22 Dec | fresh intervention seeds 8721–8726 (about 12 GPU-hours); fresh 2 → 3 seeds 8701–8706 (R = 2) |
| 22–31 Dec | frozen analysis, figures, manuscript draft; computational checks: analysis re-run from frozen hashes, termination tests, a second replay-audit seed |
| January | human research feedback on the draft, then revision |
