# Dynamic team composition: feasibility report (development seeds only)

16 Dec 2026. All numbers come from development seed 1001 and audit seed 9002. No confirmation seeds were used (8701–8706 and 8721–8726 are untouched). No policy was trained. H1/H2 trees and their outputs are unchanged.

**Recommendation: a mechanism-focused paper. Dynamic release goes in as an experiment, not as a learned method.** The dev grid shows large effects of recruiting and releasing. They are set almost entirely by team size: add a third robot, never a fourth, and release a fourth if present. A decision rule that uses state (mass within a root, task phase, physical observations) adds nothing measurable once noise is accounted for. A learned recruit-and-release policy has no reproducible headroom to capture, and the contact-preserving intervention recovers less than simply releasing robot 4.

## 1. What we ran

| run | what | GPU-h |
|---|---|---|
| `qc-pd-dev-s1001-d14`, `-d30`, `-d45` | team-composition tree, seed 1001, 20/60/100 kg, 40 placements per mass; decisions at 14, 30, 45 s | 5.1 |
| `qc-pd-smoke-dyn`, `qc-pd-diag-probe30` | smoke test; step-by-step restore trace at the 30 s copy | 0.5 |
| `qc-p02-aud-nf-mA`, `-mB` | replay audit with walker noise off, seed 9002, 5 masses | 1.9 |

Simulator settings for all of these: per-lane planner random streams (`--lane-rng 1`), walker observation noise off (`--walker-noise 0`), no contact-pool overflow (peak use about 3%).

**The tree.** The learned pair pushes from 0 s. The roots are k2 (pair), k3 (scripted robot 3 joins at 8 s) and k4 (robot 4 also joins at 20 s). At each decision time every live root is copied into its arms:

- **stay** ×2: the matched control, and the noise floor.
- **recruit** ×2: k2→3 and k3→4.
- **withdraw** ×2: 3→2 and 4→3, by physical walk-out.
- **instant removal** ×1: a diagnostic.

Effects are copy minus copy (action minus mean of the two stays) on the same task, with 95% placement-cluster bootstrap CIs.

## 2. Infrastructure inventory (step 1)

- **Old withdrawal experiment** (`chain4_branch.py --withdraw`, Nov 22).
  - Code: still present and unchanged. It removed robot 4 only, triggered by distance to goal (0.75 m), and left the robot standing nearby.
  - Raw trees: lost.
  - Documented result (`docs/k_dispatch.md`, seeds 1001–1003): k4w75 − k3 −3.9 [−6.1, −1.8]; k4w75 − k4 +6.4 [4.1, 8.7].
  - Analysis script `k_withdraw.py` survives.
- **`coop2/coord.py`**: has a reserved but masked "withdraw" action with no execution path.
- **`mdp.py` force-share phase**: the learned pair can stop pushing below a 0.05 force share, but never leaves.
- **New `--dyn` mode** (this work):
  - Physical withdrawal: the robot stops pushing, walks straight out at up to 0.6 m/s while steering clear of teammates, and is parked off the field once it is `release_dist` beyond the object or after 8 s. The remaining team re-plans its contacts at once.
  - Instant removal teleports the robot off the field.
  - Measured transition times: withdrawal clears in 0.5–2.3 s (1.1–2.0 s on average per root and time); a recruit arrives 5–16 s after the call (about 6–10 s typical).
- **What is not supported**:
  - Removing a member of the learned pair: the remaining robot would need a solo policy or a slot swap.
  - Random-teammate and weakest-contributor removal, which need the same.
  - Only the newest (scripted) robot can be removed.

## 3. Results

### 3.1 Effects by team size and time

Success in pp vs stay. Negative Δt means the goal is reached sooner; Δ robot-s is robot-seconds after the decision.

| team change | 14 s | 30 s | 45 s | Δt (s) | Δ robot-s |
|---|---|---|---|---|---|
| 2→3 recruit | **+23.8** [16.5, 31.7] | **+23.3** [14.4, 32.6] | **+16.4** [8.7, 24.6] | −2 to −7 | +16 to +18 |
| 3→4 recruit | **−10.4** [−18.8, −2.0] | **−9.9** [−17.5, −3.3] | 0.0 [−11.9, 11.9] | +2 to +5 | +13 to +27 |
| 3→2 withdraw | **−14.4** [−22.9, −5.8] | **−15.2** [−24.2, −5.6] | +2.1 [−10.6, 14.3] | +2 to +4 early | −18 to −27 |
| 4→3 withdraw | — | **+10.8** [3.9, 18.8] | **+22.1** [12.0, 32.2] | −5 | −44 to −45 |
| 4→3 instant (diagnostic) | — | +3.9 [−6.8, 15.3] | +26.7 [13.5, 40.0] | | |
| 3→2 instant (diagnostic) | −12.9 | −17.4 | +9.6 [−1.1, 20.7] | | |

**Preferred team size is three at every time tested.** The only change within a task is late (45 s), among tasks still unfinished:
- The trio no longer gains from staying at three over two: Δ withdraw is +2.1, and the trio saves 27 robot-seconds.
- Adding a fourth robot stops hurting: Δ recruit is 0.0.

That is a shift toward the cheaper team once the remaining tasks are the stuck ones. Releasing robot 3 then saves robot-time with no measurable loss of success.

**By mass:**
- 2→3 recruit helps most at 20 and 100 kg (+26 to +36) and least at 60 kg (+9 to +14).
- 4→3 withdrawal helps most at 60 kg (+31 at both 30 and 45 s).
- 3→2 withdrawal hurts most at 100 kg early (−28 at 14 s).

### 3.2 Mechanism: why the third robot helps and the fourth hurts

Force toward the goal and contact switches, pooled over decision times, in the 10 s after the decision:

| root / action | success | team force (N) | incumbents' force (N) | newest robot (N) | incumbents' contact switches | robot-s after |
|---|---|---|---|---|---|---|
| k3 stay | 0.57 | 126.7 | 126.7 (robot 3: 27.9) | — | 2.9 | 89.7 |
| k3 → 4 (recruit) | 0.49 | 110.6 | 103.7 | 6.9 | 5.0 | 113.1 |
| k3 → 2 (withdraw) | 0.46 | 101.8 | 101.8 | — | 0.0 | 69.8 |
| k4 stay | 0.38 | 122.4 | 97.3 | 25.0 | 2.5 | 110.6 |
| k4 → 3 (withdraw) | 0.51 | 117.3 | 116.7 | — | 3.9 | 75.6 |

- **Robot 3 adds force; robot 4 displaces it.**
  - Removing robot 3 takes away its 28 N, and the pair does not make it up.
  - Adding robot 4 nearly doubles the incumbents' contact switches. Their force drops by 23 N while robot 4 adds only 7 N, so team force falls.
  - Removing robot 4 hands 19 N back to the incumbents and costs only 5 N of team force. Success rises and robot-time falls by 35 s.
- These are the same contact-disruption numbers as the intervention C dev run (incumbent switches 2.9 → 5.0, incumbent force 135 → 109 N). They are now seen from both directions.

**Falls.** Recruiting raises falls after the decision by +0.5 to +8.6 pp, most at 100 kg. Withdrawal does not raise them.

**Collisions.** Robot-robot collisions are not instrumented in `chain4`. Falls and contact switches are the available proxies; this is a gap for any final paper table.

### 3.3 Physical vs instant withdrawal

The walk-out takes 1–2 s. Physical minus instant success, across the five root × time cells:
- 4→3: +6.9 (30 s) and −4.6 (45 s);
- 3→2: −1.5, +2.3, −7.4.

That is about −1 pp on average, with no consistent sign and every cell inside the noise. So a withdrawing robot does not measurably interfere on the way out. Instant removal is a valid stand-in for analysis, but the paper should report physical withdrawal.

### 3.4 Noise-aware headroom and comparison policies

Payoff is success − 0.1 × robot-seconds after the decision / horizon. The **cross-replicate oracle** picks the action on one replicate and is scored on the other, so it measures the headroom that reproduces. "Best simple" is the best fixed rule for each root, or the best action per mass.

| root @ time | best simple | hindsight (one replicate) | cross-replicate oracle | stall rule (recruit if stalled > 2 s) | distance rule (withdraw if d < 0.75 m) |
|---|---|---|---|---|---|
| k2 @14 / 30 / 45 | always recruit | +5.3 / +5.2 / +3.7 | −0.1 / −2.7 / −3.9 | −16.4 / −8.7 / −2.5 | — |
| k3 @14 / 30 / 45 | stay (per-mass best) | +15.7 / +8.5 / +9.9 | +3.9 / −2.5 / +0.1 | −4.3 / −5.5 / −12.2 | −2.5 / −10.7 / −6.9 |
| k4 @30 / 45 | always withdraw | +8.4 / +1.3 | +2.1 / −1.3 | — | −3.6 / −6.1 |

All values are pp vs best simple.

- After-the-fact headroom (+1 to +16 pp) mostly disappears when the decision is scored on a fresh replicate (−3.9 to +3.9 pp).
- The stall-based recruitment rule and the distance-based withdrawal rule both lose to the fixed team-size rule at every time.
- The "best action per mass" row is in-sample, so it is optimistic. Even so it beats "always stay at three" by only 1–2 pp at 14 and 30 s, and by 12 pp at 45 s.

The replay audit with walker noise off (seed 9002, 189 decisions) shows the same pattern:
- Two restores of the same state disagree on success 15.3% [11.1, 19.7] of the time (16.9% with the noise on).
- The injected walker noise sets the first-step divergence, not the outcome noise floor.
- Noise accounts for 63–80% of the after-the-fact headroom in every configuration.
- Reproducible headroom at cost 0.1: 2.5 pp [−0.5, 4.2], or 3.3 [0.0, 5.3] with a 2-replicate oracle.

### 3.5 Do phase or physical observations predict the benefit?

Leave-one-placement-out ridge on the per-decision action effect (action minus mean stay), 762 decisions:

| target | static (mass, shape, goal, time, team) R² | + phase + physical state (distance, heading error, speed, progress rate, stall, force, contact fraction) R² |
|---|---|---|
| withdraw effect | 0.086 | 0.055 |
| recruit effect | 0.104 | 0.093 |

Physical state adds nothing beyond static features and time; out of sample it slightly hurts. The phase table points the same way:
- 2→3 recruitment helps in every phase (+12 to +36).
- 3→4 recruitment and 3→2 withdrawal hurt or are neutral in every phase at 14 and 30 s.
- 4→3 withdrawal helps most during final alignment (+18 at 30 s, +34 at 45 s); transport is +5 and +14, not significant.

### 3.6 Restore check (the four-robot restoration problem)

**The restore is exact.**
- **Step trace at the 30 s copy:** step-0 observations and actions are identical. The original and a restored copy then drift apart exactly as fast as two restored copies do (under 1 mm after 5 steps; centimetres by 5 s; steps 1–500, for every root).
- **Restored minus uninterrupted success, across the 8 root × time cells:**
  - 14 s: +0.9, +1.0
  - 30 s: −4.0, +12.1, +3.9
  - 45 s: −5.2, −2.1, +7.0
  - Only one cell excludes 0 (k3 @30 s), and its sign is not repeated.
- **Earlier checks agree:**
  - The noise-off audit shows +2.1 [−2.1, 6.3].
  - The intervention tree's −3.9 has the opposite sign.

So the "systematic restoration deficit" is chance in a comparison with a high noise floor, not a copy defect (log B7). All contrasts in this report are copy against copy.

## 4. Answers to the brief

1. **Infrastructure:** see section 2. The old withdrawal code is intact but its data is lost. The new physical withdrawal is implemented and validated.
2. **Physical vs instant withdrawal:** both are implemented. The walk-out takes 1–2 s, and there is no detectable transition cost (section 3.3).
3. **Grid:** done for 3→2, 4→3, 2→3 and 3→4 at 14, 30 and 45 s. This covers early push, transport, rotation (too few cases) and final alignment.
4. **Repeated continuations:** 2 replicates per action, with 2 matched stay restores.
5. **Who is removed:** the newest robot only. Random and weakest-contributor removal need pair-member removal, which is not built (costed below).
6. **Metrics:** success, time, robot-seconds, falls, team and individual force, contact switching and progress are all reported. Collisions are not instrumented.
7. **Does the preferred size change within a task?** Barely. Three is preferred at every time tested. Late in the task (45 s), release becomes neutral for success and saves robot-time.
   - **Does withdrawal improve success or efficiency?** 4→3 improves both. 3→2 helps only efficiency, and only late.
   - **Do phase or physical observations predict it?** No, not beyond mass, shape, goal, placement and time.
8. **Noise-aware headroom:** under 4 pp at every root and time, against fixed team-size rules. The mass, stall and distance rules do no better.

## 5. Directions: evidence, cost and time

GPU-h is measured on L40S (about 1.7 GPU-h per tree job of 3 masses × 40 placements). Wall time assumes at most 2 concurrent QuadCoop GPUs, with the world-model allocation untouched.

| direction | what the dev evidence says | still to do | GPU-h | wall time |
|---|---|---|---|---|
| **A. Dynamic recruit-and-release method** (learned or rule-based state-dependent policy) | Effects are large but determined by team size. Reproducible headroom over a fixed team-size rule is −4 to +4 pp. Phase and physical state do not predict. | Pair-member removal (solo policy or slot swap), 3–5 days of engineering; dev grid over 3 seeds × 3 times × 5 masses (~25); restricted policy fit (~10–20); fresh confirmation (~25) | 60–70 | 3–4 weeks; misses end of December |
| **B. Contact-preserving recruitment** (intervention C) | k4h − k4 +2.4 [−0.6, 5.4]; k4h still below k3null (−2.6). Releasing robot 4 recovers far more (+11 to +22). | Noise-off dev rerun (~5); fresh seeds 8721–8726 (~10) | ~15 | about 1 week |
| **C. Mechanism-focused paper** (recommended) | Consistent, large, two-sided team-size effects, with a measured contact-disruption mechanism. The noise-aware evaluation shows most hindsight headroom is noise. Withdrawal is cheap and reversible. | Fresh 2→3 confirmation 8701–8706 (~8); fresh dyn confirmation on newly reserved seeds, 2 seeds × 30/45 s (~7); noise-off H2 dev rerun (~5); collision counter (half a day) | ~20 | about 1 week, plus writing |

**What C would claim:**
- Marginal contribution, not team size per se, decides whether a robot should be present. The third robot adds force; the fourth displaces incumbents' contacts and lowers team force.
- Releasing the fourth robot recovers success and saves robot-time. Recruiting it is never better than staying at three.
- With replay noise measured and subtracted, simple team-size rules capture essentially all the reproducible value of recruit/release decisions. Hindsight-based headroom estimates overstate it 3–5 fold.

**Caveats for C:**
- One dev seed, 3 masses, 2 replicates per action.
- Scripted helpers only.
- Removal of the newest robot only.
- Rotation-phase cells are too small to estimate.

## 6. Decisions needed before any confirmation run

1. **Direction:** C as primary, with B's dev result kept as a reported mechanism check, not a method.
2. **Fresh seeds for the dyn confirmation:** reserve a new block, proposed 8741–8743. It must not overlap 8701–8706 or 8721–8726.
3. **Simulator setting for every fresh run:** walker noise on or off. Off is recommended; the outcome noise floor is the same either way. If off, H2 needs a short noise-off dev rerun before the freeze.
4. **Replicates:** 2 (as here) or 3 per action.
5. **Freeze:** commit `iros27/analysis_plan.md` with the above. That needs your approval.

## Files

- `actions.csv`: action − stay by root, time, mass and phase.
- `noise.csv`: stay/stay and root/stay disagreement.
- `policies.csv`: fixed rules, mass, stall and distance rules, hindsight and cross-replicate oracle at costs 0, 0.1 and 0.3.
- `predict.csv`: static vs static + phase + physical state.
- `report.md`: all tables.
- Films (62 matched stay-vs-action clips, failures included): `logs/evals/qc-pd-dev-s1001-d{14,30,45}/videos/`.
- Code:
  - `scripts/chain4_branch.py`: `--dyn`, `--dyn-reps`, `--dyn-instant`, `--probe-at`, `--walker-noise`, `--lane-rng`, `--nconmax`.
  - `iros27/scripts/pd_dyn_analysis.py`.
