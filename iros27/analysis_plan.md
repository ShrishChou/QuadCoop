# IROS 2027 analysis plan: fresh-seed 2 → 3 confirmation and the fourth-robot intervention

**Status: DRAFT. Not frozen.** It is frozen by a commit whose message records this file's sha256, the static model
file's sha256 and the analysis scripts' sha256. The fresh seeds below are not simulated until that commit exists.
The replay audit is complete (`outputs/p02/audit_report.md`); its consequences are written into §2 and §3. One item
remains **[decide before freeze]**: the number of placements per seed (§2, Power).

## 1. Seeds (reserved; never run before the freeze)

| use | seeds |
|---|---|
| Fresh 2 → 3 confirmation | **8701, 8702, 8703, 8704, 8705, 8706** (unused anywhere in the repository as of 2026-12-16) |
| Fresh fourth-robot intervention test | **8721, 8722, 8723** |
| Audit and debugging only (never used for inference) | 9001, 9002 (replay audit), 9101 (intervention smoke) |
| Development (all v1 data, already inspected) | 1001–1003 (fit), 7100, 7900 (selection), 8101–8106 (v1 confirmation, now development) |

## 2. Primary experiment: the 2 → 3 decision on new placements of known objects

**System.** The v1 kc design (`iros27/scripts/tree23.py`, identical to `scripts/chain_branch.py` up to t2):
- robot 1 pushes alone under the scripted controller;
- robot 2 joins at 8 s by scripted approach;
- the decision is taken at t2 = 20 s, with an 80 s total horizon and the clock never restarted.

**Actions at 20 s:**
- **Stay:** the pair continues, and later recruitment is forbidden.
- **Recruit:** robot 3 is staged 3 m behind the object, the trio's contacts are planned jointly, and the helper walks in. If no assignment is feasible, robot 3 does not join, and this counts as part of the recruit action's outcome.

Both actions keep the planner's normal re-planning. The cost is 0.1 per request, and there is no synthetic time deduction.

**Design.**
- 10 shapes × 5 masses (20–100 kg) × 4 goals × 3 placements × 6 seeds = 3,600 starts.
- Eligible decision: the pair has not ended (success, fall, tip, lost) by 20 s.
- Each action is simulated **R = 2** times from the same 20 s state, with the per-lane planner stream on (`--lane-rng 1`).
  Decided from the audit: the per-lane stream does not reduce replay disagreement (16.9% vs 20.0% for two restores of the
  same stay, seed 9002, CIs overlap) because the residual is GPU contact-solver nondeterminism, present before any
  restore (same-task lanes already differ at 8 s). It is kept because it makes each repeat's planner stream explicit.
  The batch layout is fixed as in development: forward copy order, no lane shuffle, the same task-to-lane mapping
  (an apparent layout effect on seed 9001 was a lane-shuffle bug, now fixed; copy order showed no detectable effect).
  R = 2 halves the replay-noise variance of each action's outcome; noise is about 70% of the stay-vs-recruit
  discordance at 20–60 kg.
- The outcome of an action is the mean over its repeats. Repeat r of stay and repeat r of recruit share the planner random stream (salt r).

**Predictors compared.**
- **Primary contrast:** the v1 frozen dispatcher (`frozen/k_confirm_2to3.json`, sha256 55451fd2121b…, rule "recruit iff delta > 0.0867") against the strong static model.
- **Strong static model:** a T-learner, i.e. two L2 logistic regressions on mass, object, goal and the initial robot configuration, plus mass × object, mass × goal and object × goal. It is fitted on 1001–1003, with C chosen on 7100 + 7900 and its threshold tuned on 7100 + 7900 at cost 0.1. Frozen as `frozen/iros27_static_2to3.pkl` **[to be written at the freeze]**.

**Power (the reason for the open item).** On the v1 confirmation seeds (3,388 decisions, R = 1) the 95% half-width of
the primary contrast was 0.87 pp and the observed v1 − strong static difference was +0.76 pp. With R = 2 the half-width
is expected to fall to about 0.70 pp, giving roughly 55% power to exclude 0 if +0.76 were the true effect (about 40% at
R = 1). Doubling placements per seed (reps 6 instead of 3, 7,200 starts) brings the half-width to about 0.50 pp and
power to about 85%, for about twice the GPU time. **[decide before freeze: reps 3 or 6]**

**Primary endpoint.**
- Payoff per eligible decision at cost 0.1, frozen v1 rule minus strong static rule (pp).
- 95% interval: placement-cluster bootstrap (seed × object × goal × placement, all masses together), 10,000 resamples, analysis seed 20261216, two-sided.
- Superiority only if the interval excludes 0. A non-significant result is reported as "no detectable difference", never as equivalence.

**Secondary endpoints, reported whatever the result.**
- The same contrast at costs 0, 0.05 and 0.2.
- Net deliveries per 100 decisions at equal budgets of 10, 25, 50 and 75%, with top-K recomputed in every resample and a hash tie-break.
- Within-mass ranking gap.
- The dynamic-only, static + motion, static + dynamic and stall rules, all refitted under the same protocol.
- Stay/stay and recruit/recruit disagreement from the two repeats.
- Request rate, success, rescues and disruptions **as average effects**. Per-decision labels are not interpreted at 20–60 kg.

**Not done.**
- No refitting on fresh seeds.
- No change of endpoint after the data are seen.
- No pooling of decision times or team sizes.

## 3. Fourth-robot intervention (step 07, separate experiment)

**Tree.** `scripts/chain4_branch.py --hold-s 10 --mech-window 10`:
- the learned pair pushes from t = 0, and robot 3 joins at 8 s;
- at 20 s the trio branches into:
  - **A = k3:** stay at three;
  - **D = k4:** robot 4 joins, and all contacts are re-planned jointly;
  - **C = k4h:** robot 4 takes the best feasible unused contact, and the pair and robot 3 keep their assignments for 10 s, after which normal joint re-planning resumes;
  - **k3null:** a restored copy of A.

Masses are 20, 60 and 100 kg, with all ten shapes, 4 goals and 3 placements.

**Development data.** 1001–1003 (choose nothing but check the traces; running as `qc-p07-dev-hold-s100{1,2,3}`).
Smoke check (seed 9101, 60 kg, 8 tasks): in every held trio where robot 4 found a free compatible contact, incumbent
switches during the hold were 0 (k4: up to 3 per robot). Robot 4 found no compatible contact in 2 of 5 calls.

**Test data.** 8721–8723, run once.

**Endpoints, over all eligible trios (A not ended by 20 s):**
- **Delivery contrasts:** D − A (total effect), C − A (joining while protecting incumbents) and C − D.
- **Infeasible requests in C:** they are part of C's performance, and a feasible-subset analysis is reported separately.

**Mechanism.** Measured over the first 10 s after 20 s (the hold; robot 4 arrives 3–6 s after the call, so a 5 s
window misses most of its pushing) and over the rest of the episode. Only trios live at 20 s count:
- per-robot goal-directed force;
- corrective yaw torque (sign of the remaining yaw error; only where the yaw goal is defined and more than 1° off);
- contact switches (C must show 0 incumbent switches during the hold, checked in the trace);
- seconds without a productive push;
- robot–robot contact share;
- progress in position and yaw over the window.

The primary success analysis is never conditioned on robot 4's arrival.

## 4. Decision rule for the write-up (fixed now)

- **Dispatch leads** only if the primary endpoint excludes 0 in favour of the v1 rule, and the dispatcher also beats the stall rule.
- **The mechanism study leads** if that fails and the intervention contrasts hold against the k3null sham.
- **Pause and repair** if neither holds.

A secondary positive result is never relabelled as the primary test.
