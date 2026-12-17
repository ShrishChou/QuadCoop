# IROS 2027 analysis plan

**Version 2.1 (draft, 17 Dec 2026). Status: DRAFT. Not frozen.**

The plan is frozen by a commit whose subject starts `FREEZE analysis plan v2`. The commit message records the sha256 of:
- this file;
- `scripts/chain4_branch.py`;
- `iros27/scripts/pc_analysis.py`;
- `iros27/slurm/pc_submit.sh`;
- the H1 static model and analysis scripts (§D).

`pc_submit.sh confirm` and `robust` refuse to run without that commit. No confirmation seed is simulated before it exists.

## Version record

| version | date | primary framing | why it changed |
|---|---|---|---|
| v1 (draft) | 15–16 Dec 2026 | **H1:** the v1 recruitment dispatcher vs a strong static model at the 2 → 3 decision (fresh seeds 8701–8706). **H2:** fourth-robot interference and the hold intervention as a separate experiment (8721–8723). | Followed the original plan's step 08 rule. |
| v2 | 17 Dec 2026 | **Mechanism study of adding a robot.** When does adding a robot reduce collective manipulation, which physical and coordination mechanisms explain it, and can preserving contacts or withdrawing the helper recover performance? Recruitment and release are controlled interventions. H1 is kept as a secondary result. The learned team-composition policy is discontinued for now. | The development findings below. Decided by the PI on 17 Dec 2026, before any confirmation seed was run. |
| **v2.1 (this file)** | 17 Dec 2026 | Unchanged from v2: when does adding another robot reduce cooperative manipulation, which physical and coordination mechanisms explain it, and does preserving contacts or withdrawing surplus robots mitigate it. | The PI approved the v2 direction and the 6-seed, 3-repeat design, pending the development checks. Added, before any confirmation data:
<br>- the temporary-recruitment arm (recwd) and contrasts T1/T2;
<br>- time-resolved mechanism traces (§C.10);
<br>- ghost validation (§C.11);
<br>- robustness and dependence analyses (§C.12);
<br>- the studentized sign-flip test (§C.3);
<br>- the default-settings regression check. |

### Development findings behind v2

No confirmation seed was used. Sources:
- `outputs/p01/discrepancy_log.md`;
- `outputs/p02/audit_report.md`;
- `outputs/p06/`, `outputs/p07/`;
- `outputs/pd/feasibility_report.md`.

1. **Static vs dynamic dispatch** (v1 seeds, 3,388 decisions).
   - No push-observing predictor beats a strong static model.
   - The v1 rule minus strong static is +0.76 pp [−0.10, 1.63] at cost 0.1.
   - Static + dynamic minus static, within mass, is +2.60 pp [0.04, 4.02]. This is limited evidence of incremental dynamic value, and only at one cost.
2. **Replay noise** (audit seed 9002, 189 decisions).
   - Exact restores of the same 20 s state disagree on success 15–18% of the time. This holds:
     - with the per-lane planner stream (16.9%);
     - with the walkers' injected training observation noise switched off (15.3%);
     - and it was 14.8% in v1.
   - Noise is 63–80% of the after-the-fact (hindsight) headroom.
   - Reproducible headroom at cost 0.1 is 2.5 pp [−0.5, 4.2] with noise off.
   - Turning the injected noise off removes the immediate divergence of a restored copy (about 1e-6 after one step instead of 0.026 rad). The outcome noise floor is unchanged.
   - The rest of the residual is amplified small differences between identical lanes. We do not attribute it to a particular simulator component without direct evidence.
3. **Restore check.** The earlier "systematic restoration deficit" (restored trio − uninterrupted trio −3.9 pp, intervention tree) did **not** reproduce.
   - Restored-minus-uninterrupted success across 8 decision cells in the team-composition grid: −5.2 to +12.1 pp, mixed signs, one of eight excluding 0.
   - Noise-off audit: +2.1 [−2.1, 6.3].
   - A step trace at a copy shows the uninterrupted lane is exchangeable with its restored copies.
   - Uninterrupted and restored controls are both retained (§C.3).
4. **Fourth robot** (intervention C dev, seeds 1001–1003, 836 eligible trios, walker noise on).
   - Recruiting robot 4 at 20 s, restored-trio control: −5.0 pp [−8.1, −1.9].
   - Robot 4 with the incumbents' contacts held 10 s, against the same control: −2.6 [−5.5, 0.2].
   - Hold minus recruit: +2.4 [−0.6, 5.4].
   - Mechanism: incumbent contact switches 2.9 → 5.0; incumbent goal force 135 → 109 N. The hold restores both (0.9 switches, 133 N).
5. **Team composition** (seed 1001, decisions at 14 / 30 / 45 s, walker noise off).
   - 2 → 3 recruitment: +16 to +24 pp.
   - 3 → 4: −10, −10, 0.
   - 3 → 2 withdrawal: −14, −15, +2.
   - 4 → 3 physical withdrawal: +11 (30 s), +22 (45 s), saving about 45 robot-seconds.
   - Robot 3 adds force; robot 4 displaces the incumbents' force.
   - Physical walk-out (1–2 s) vs instant removal: no detectable difference.
   - Noise-aware headroom of state-dependent composition rules over fixed team-size rules: −4 to +4 pp. Phase and physical state add no predictive value. This is why the learned policy is discontinued.

## A. Seeds

| use | seeds | status |
|---|---|---|
| **Confirmation: controlled interventions (§C)** | **8741, 8742, 8743, 8744, 8745, 8746** | reserved 17 Dec 2026; unused anywhere in the repository |
| Confirmation: noise-on robustness (§C.7) | 8741, 8742 (same tasks, placement 0 only) | reserved |
| Confirmation: H1 dispatch (§D, secondary) | 8701–8706 | reserved since 16 Dec |
| Fourth-robot intervention, v1 plan | 8721–8723 (8724–8726 proposed) | **released, not run.** Superseded by §C; kept unused |
| Development | 1001–1003, 7100, 7900, 8101–8106 | inspected |
| Audit and debugging only | 9001, 9002, 9003 (high-repeat audit), 9101 | never used for inference |

## B. Simulator configuration (all §C runs)

- **Code:** `scripts/chain4_branch.py` at the freeze commit; mjlab c0e0648d, MuJoCo 3.10.0, mujoco-warp 3.10.0.1 (`iros27/env.lock`); NVIDIA L40S.
- **Walker noise off** (`--walker-noise 0`): the frozen walkers get no injected observation noise. The noise-on comparison (§C.7) is a pre-specified robustness check.
- **Per-lane planner random stream** (`--lane-rng 1`), keyed by task. A restored copy continues its source's stream.
- **Robot-robot contact sensors** also report net force (`--rr-force 1`). These are read-only.
- **Contact pool:** default, with no overflow observed (peak 3%), and logged per run in `contact_monitor.jsonl`.
- **Tasks:**
  - 10 shapes × 4 goals × 3 placements per seed, at 20, 60 and 100 kg.
  - Placements come from the seed. Jitter is drawn for every task before any shard is selected, so a task is the same whatever the shard layout.
  - The shard layout (`--shard i/3`) is part of the frozen configuration.
- **Team build-up:**
  - The learned pair pushes from 0 s.
  - Robot 3 (scripted contact helper) joins at 8 s by joint contact planning.
  - In the quartet root, robot 4 joins at 20 s.
  - Horizon 80 s; the clock is never restarted.
  - Success = position within 0.10 m and yaw within 6° for 1 s, without a fall, tip or loss.

## C. Primary study: controlled recruitment and release

### C.1 Treatments

Every arm is a full restored copy of its root's state at the decision time. Repeat r of every arm continues the same planner stream.

| arm | root @ time | definition |
|---|---|---|
| **stay** | k2, k3 @ 20 s; k4 @ 30 s | Continue unchanged: the matched control, 3 repeats. |
| **rec** | k2 → 3, k3 → 4 @ 20 s | The next robot is staged 3 m behind the object, 0.8 m to the side away from the team. All contacts are re-planned jointly (pair and helpers; switching cost `stop_weight` = 0.1 per incumbent leaving a contact it pushes on). The helper walks in. If no assignment is feasible, the helper does not join and the team keeps its size. That outcome counts as part of the arm. |
| **hold** (contact preservation, intervention C) | k3 → 4 @ 20 s | As rec, but robot 4 takes the best feasible unused contact compatible with the incumbents. The pair and robot 3 keep their assignments for 10 s (`--hold-s 10`), then normal joint re-planning resumes. |
| **ghost** (intervention B) | k3 @ 20 s | The team plans for robot 4 exactly as in rec: same call, same feasibility rule, arrival times from its staging point, and the same re-plans with a contact kept free for it. Robot 4 never leaves its parking spot. It is not counted as present (robot-seconds) and never pushes. |
| **wd** (physical withdrawal) | k3 → 2 @ 20 s (robot 3); k4 → 3 @ 30 s (robot 4) | The newest robot stops pushing and walks straight out (up to 0.6 m/s, steering clear of teammates). It is removed from the field once it is 1.5 m beyond the object's radius, or after 8 s, or when the episode ends. The remaining team re-plans its contacts at once. |
| **recwd** (temporary recruitment) | k3 → 4 @ 20 s, then → 3 at 30 s | As rec at 20 s. At 30 s (`--recwd-after 10`), robot 4 withdraws physically as in wd, if the episode is still live and robot 4 is in the team (its call was feasible). Episodes that end before 30 s keep their outcome. The arm is defined from the same 20 s trio state as stay and rec, so all three policies share one eligible population. |
| uninterrupted roots k2, k3, k4 | — | The lanes the arms were copied from, continued unchanged: the restore check. |

Each arm has 3 restored repeats per decision (`--dyn-reps 3`).

### C.2 Eligibility

A decision is eligible when:
- its root lane has not ended (success, fall, tip, loss) at the decision time; and
- its team is complete (k2: 2, k3: 3, k4: 4 robots present).

Eligibility is evaluated on the root's state, so it is identical for every arm of the decision.

Recruitment arms are analysed **as assigned** (intention to treat), whether or not a feasible assignment existed. The infeasible-call rate is reported per arm.

Eligibility counts are reported by decision time, root and mass.

### C.3 Estimator and inference

- **Per decision:** each arm's outcome is the mean over its 3 repeats. A contrast is the per-decision difference of those means (paired).
- **Estimate:** the mean over eligible decisions.
- **95% CI:** percentile bootstrap over clusters, B = 10,000, analysis seed 20261217.
  - A cluster is seed × object × goal × placement: all masses of one placement and every decision time together.
- **Test:** two-sided p from a **studentized** cluster sign-flip permutation (10,000).
  - Each cluster's sum of paired differences changes sign as a block. The statistic is the cluster-robust t.
  - **Why it is valid here:**
    - Under the sharp null, the two arms of a decision are exchangeable. Both are restored copies of the same state, continued under identically distributed replay noise.
    - Flipping whole clusters respects any dependence among the decisions of a cluster: masses, decision times, and the 3 repeats.
    - Studentization keeps the test asymptotically valid under the weaker null of zero mean effect with heterogeneous effects.
  - The unstudentized flip and the cluster bootstrap CI are reported alongside. If they disagree about significance, the paper says so.
- **Primary endpoint (P1):** α = 0.05.
- **Key secondaries (S1, S2):** Holm–Bonferroni at familywise 0.05, tested whatever P1's result.
- **Supporting contrasts and all mechanism outcomes:** estimates with 95% CIs, with no claim of significance.
- **Reporting:**
  - Non-significant results are reported as "no detectable difference", never as equivalence.
  - Both controls are reported: restored stay (the contrast reference) and uninterrupted root (restore check, §C.6).
- **Code:** `iros27/scripts/pc_analysis.py`, frozen.

### C.4 Endpoints

| id | role | contrast | outcome |
|---|---|---|---|
| **P1** | **primary** | k3 @ 20 s: **rec − stay** (standard fourth-robot recruitment vs keeping the trio) | success (pp) |
| **S1** | key secondary | k3 @ 20 s: **hold − rec** (contact preservation vs standard recruitment) | success |
| **S2** | key secondary | k4 @ 30 s: **wd − stay** (physical withdrawal of robot 4 vs retaining it) | success |
| S3 | supporting | k3 @ 20 s: ghost − stay (re-planning for a robot that never comes) | success |
| S3b | supporting | k3 @ 20 s: rec − ghost (robot 4's physical participation, given the re-plan) | success |
| S4 | supporting | k2 @ 20 s: rec − stay (2 → 3: marginal contribution of robot 3) | success |
| S5 | supporting | k3 @ 20 s: wd − stay (3 → 2) | success |
| T1 | supporting (temporary recruitment) | k3 @ 20 s: recwd − stay | success, robot-seconds |
| T2 | supporting (temporary recruitment) | k3 @ 20 s: recwd − rec | success, robot-seconds |

**T1, T2 and P1 compare three policies on one population:** the eligible 20 s trios. They are never combined with S2, whose population is the 30 s quartets of an independent root lane. For each of the three policies, the analysis reports:
- success;
- total robot-seconds and robot-seconds after the decision;
- the share of episodes ending before 30 s;
- the share actually withdrawn at 30 s.

**Outcomes reported for every contrast:**
- success;
- restricted time to success from the decision (horizon 80 s);
- robot-seconds after the decision;
- any fall after the decision.

**Over the 10 s after the decision (mechanism window):**
- incumbents' goal-directed force (N; incumbents are k2: robots 1–2, k3/k4: robots 1–3);
- total goal-directed force;
- incumbents' contact switches;
- object progress (m);
- robot-robot contact time (s) and impulse (N·s), among incumbents and over all pairs;
- touch share: the fraction of live time any two robots touch. This is the measure reported as "robot-robot contact share" before v2.

**Mechanism outcomes for S1 and S2** are the stated key-secondary mechanism measures. They have no test claim:
- incumbent force;
- total productive force;
- contact switching;
- object progress.

**Pre-specified subgroups:** mass (20 / 60 / 100 kg). These are estimates only. Task phase at the decision is descriptive.

### C.5 Withdrawal accounting (S2, S5)

- **Eligibility counts** at each decision time.
- **Physical disengagement time:** release minus withdrawal start; median and 90th percentile.
- **Incumbent force recovery:** wd − stay incumbents' goal force over the window.
- **Interference change:** wd − stay robot-robot contact time and impulse, and incumbent switches.
- **Robot-seconds saved after the decision,** split exactly into:
  - the removed robot's own seconds;
  - the remaining robots' seconds (earlier completion).

### C.6 Replay noise and restore check

Reported per root and decision time:
- stay/stay disagreement over the repeat pairs;
- the mean of the restored stays minus the uninterrupted root, with cluster CI.

These are not tests. A restore discrepancy is reported, not adjusted for.

### C.7 Noise-on robustness (pre-specified, smaller)

- **Design:**
  - Seeds 8741 and 8742, placement 0 only (40 tasks per mass), walker noise on.
  - Arms: k3 @ 20 s {stay, rec, hold} and k4 @ 30 s {stay, wd}, 3 repeats.
- **Reported:**
  - P1, S1 and S2 with noise on;
  - the noise-on minus noise-off difference on the same tasks, with cluster CI.
- **Not a test.** Agreement means the noise-on estimate lies within the noise-off CI; the plan says so either way.

### C.8 Power

From development: P1 was −5.0 pp, with a 1.6 pp standard error, 836 decisions and 1 repeat.

With 6 seeds × 360 tasks at 3 masses (about 1,600 eligible trios) and 3 repeats, the expected standard error is about 0.8 pp:
- power above 0.99 for P1 at −5 pp;
- about 0.8 for S1 at +2.4 pp (Holm worst case α = 0.025);
- above 0.99 for S2 at +11 pp.

For the alternatives:
- 3 seeds × 3 repeats: standard error about 1.1 pp; S1 power about 0.5.
- 6 seeds × 2 repeats: about 0.85 pp; S1 power about 0.75.

### C.10 Time-resolved mechanisms (`iros27/scripts/pc_timeseries.py`, frozen)

Every lane records 0.5 s bins of episode time (`--ts 1`). The bins are copied with the lane at every branch, so the bins before the decision are the root's own history.

**Recorded per bin:**
- each robot's goal-directed force;
- productive-contact time (pressing with more than 5 N toward the goal);
- contact switches, counted at every time;
- corrective yaw torque;
- presence;
- object progress and yaw error;
- per robot pair, contact time and impulse.

**Compared:** for P1, S1 (also hold − stay), S3, T2, S4, S2 and S5, the treated lane is paired with the control of the same repeat.

**Metrics:**
- incumbents' force;
- the newcomer's force (the robot that joins, or for a withdrawal the robot that leaves);
- incumbents' switches;
- object progress;
- incumbents' corrective torque;
- robot-robot contact among the incumbents and with the newcomer.

**Phases after the decision**, defined from the treated lane:
- immediate re-planning [0, 1) s;
- helper approach [1 s, the newcomer's first productive contact);
- sustained pushing [first productive contact, +10 s);
- a separate "no newcomer contact" group.

For the ghost and withdrawals, fixed windows are used instead: [0, 1), [1, 5), [5, 10) and [10, 20) s. A pre-decision window [−5, 0) s is the balance check.

**Question answered:** whether incumbent degradation starts before robot 4 reaches productive contact. This is read from the incumbent-force difference in the approach phase, among pairs whose newcomer does reach contact. There is also an event-aligned curve, −6 to +6 s around first productive contact.

**Termination:** a bin enters a difference only where both lanes are live. Ended lanes leave the traces; their outcome stays in the success analysis. Active pair counts are reported for every bin. The balanced panel (both lanes live to +10 s) is the sensitivity analysis.

These are estimates with cluster bootstrap CIs, with no test claims.

### C.11 Ghost validation

For each 20 s trio arm (stay, rec, hold, ghost), reported:
- the share of ghost lanes whose call assignment (pair, robot 3 and robot 4 contacts) equals rec's for the same decision and repeat;
- the share of calls that change an incumbent's contact;
- incumbent switches in the window, in total and after the call;
- coordinator re-plans after the decision;
- changes to robot 4's planned contact;
- robot 4's largest displacement from its parking spot, its contact time with other robots, and its force on the object. For the ghost, these must be about 0, 0 and 0.

Re-planning triggered by the missing robot is documented through the ghost's re-plan count and planned-contact changes, and through the time-resolved incumbent switches (§C.10).

### C.12 Robustness and dependence (P1, S1, S2, T1, T2)

- **Breakdowns:** per-seed and per-object estimates with CIs, and leave-one-seed-out estimates. These are descriptive. A sign change when one seed is left out is reported.
- **Dependence:** the standard error under four clustering levels, with the design effect relative to independent decisions:
  - decision (no clustering);
  - placement (frozen);
  - seed × object;
  - seed (6 clusters: too few for inference, so shown only as a check).
- **If the seed-level design effect is materially larger than the placement-level one,** the paper reports the seed-clustered SE next to the frozen interval.

### C.9 What is not done

- No change of endpoints, eligibility, windows or subgroups after confirmation data are seen.
- No pooling across decision times.
- No refitting.
- The learned team-composition policy is not trained (discontinued 17 Dec 2026).
- Removal of a learned-pair member is not supported. Only the newest (scripted) robot is ever withdrawn, and the paper says so.

## D. Secondary study: H1 dispatch on the 2 → 3 decision (v1 plan §2, unchanged)

Kept as a secondary result. The design, endpoints and power are as written in v1:
- `iros27/scripts/tree23.py`;
- seeds 8701–8706;
- the frozen v1 dispatcher `frozen/k_confirm_2to3.json` against the strong static T-learner `frozen/iros27_static_2to3.pkl`;
- payoff at cost 0.1;
- cluster bootstrap;
- R = 2 with `--lane-rng 1`.

v2 changes:
1. **Walker noise:** `--walker-noise 0`, as in §B.
2. **Placements:** 3 per seed. This takes the cheaper option. The v1 open item "3 or 6" is closed at 3.
3. **Reporting:** the result is reported as limited evidence of incremental dynamic predictive value, without universal claims.
4. **Dev-to-noise-off shift:** the v1 development fits used noise-on trees. A shift is possible, and is reported, not corrected.

H1 is run only after §C has finished, if GPU time allows before the submission deadline. Otherwise it moves to January.

## E. Development-only checks (no inference)

- **E.1 Noise-off development replication.**
  - Seeds 1001–1003, placement 0, `pc_submit.sh dev`.
  - The full §C design runs through `pc_analysis.py` end to end before the freeze.
  - It replicates H2 under noise off and checks the code.
- **E.2 High-repeat replay audit.**
  - Seed 9003, placement 0, k3 @ 20 s {stay, rec} × 8 repeats.
  - Checks that noise, heterogeneity and headroom estimated from 2–3 repeats agree with a split-half 4 + 4 estimate.
- **E.3 Stop-weight sensitivity.**
  - k3 @ 20 s recruitment with the switching cost at 0, 0.5×, 1×, 2× and 4× of 0.1, next to the hard hold.
  - Seeds 1001–1003, placement 0. Development only.
  - If the queue does not allow it before the freeze, it moves to January.

## F. Decision rule for the write-up (fixed now)

- **P1 negative (recruitment hurts):** the paper leads with the interference result. Then:
  - S1 and S2 say whether contact preservation or withdrawal recovers performance;
  - S3/S3b separate re-planning from physical participation;
  - S4/S5 give the marginal-contribution contrast.
- **P1 not significant:** report "no detectable effect of fourth-robot recruitment at 20 s". The mechanism contrasts are reported as estimates, and the paper is framed around the measured mechanisms and the noise-aware evaluation.
- **P1 positive:** report it as such. The v1 interference claim is withdrawn.

A secondary or supporting result is never relabelled as primary.

## H. Compute

**Calibration.**
- The 30 s team-composition run took 1.72 L40S GPU-h for 760 lanes × 3 masses over an 80 s horizon, about 0.0023 GPU-h per lane.
- One lane is one task × one arm or root, over the 3 masses.
- Jobs are kept at ≤ 1,080 lanes: 1,840 lanes ran out of memory.
- The development runs (§E) will refine the estimate before the freeze.
- At most 2 QuadCoop GPUs run concurrently; the world-model allocation is untouched.

| block | lanes per task | tasks per seed | jobs per seed | GPU-h per seed | total GPU-h | wall at 2 GPUs |
|---|---|---|---|---|---|---|
| **§C main, 6 seeds × 3 repeats (proposed)** | C1 24 + C2 9 | 120 | 3 shards + 1 | 8.9 | **54** | about 27 h |
| §C main, 3 seeds × 3 repeats | 24 + 9 | 120 | 4 | 8.9 | 27 | about 14 h |
| §C main, 6 seeds × 2 repeats | 17 + 7 | 120 | 2 shards + 1 | 6.5 | 39 | about 20 h |
| §C.7 noise-on robustness (2 seeds) | 12 + 9 | 40 | 2 | 1.9 | 4 | about 2 h |
| §D H1 dispatch (6 seeds, secondary) | tree23 | 600 (5 masses) | 1 | about 2 | about 12 | about 6 h |
| §E.1 development replication | 24 + 9 | 40 | 2 | 3.0 | 9 (submitted) | — |
| §E.2 high-repeat audit | 19 | 40 | 1 | 1.7 | 1.7 (submitted) | — |
| §E.3 stop-weight sweep | 24 | 40 | 1 | 2.2 | 6.5 (submitted) | — |

**Totals:**
- Confirmation as proposed (§C main + §C.7 + §D): about 70 GPU-h, about 35 h wall.
- Without H1: about 58 GPU-h, about 29 h.

**Intervention B (ghost)** is already built into the C1 tree: 3 lanes per task, about 1 GPU-h per seed. It is included in the totals.

**A stop-weight sweep on the confirmation seeds** would add about 2.2 GPU-h per seed with one placement, or 6.5 with three. It is not planned; the January option.

## G. Freeze checklist

- [ ] E.1 development replication run and analysed with the frozen script (`outputs/pc_dev/`).
- [ ] E.2 high-repeat audit analysed (`outputs/pc_audit/`).
- [ ] Code reviewed: `chain4_branch.py`, `pc_analysis.py`, `pc_submit.sh`.
- [ ] The default (v1) behaviour of `chain4_branch.py` is unchanged when no new flag is given.
  - Every new flag is a no-op at its default (code review).
  - A default-flag smoke run on seed 9101 completes.
  - Outcomes cannot be compared bit for bit, because of the replay noise (§ version record, item 2).
- [ ] Contact pool shows no overflow in the development runs.
- [ ] Films of every arm pair exist for the development runs, including failures.
- [ ] Seeds 8741–8746 are confirmed unused (grep plus the run directories) at the freeze commit.
- [ ] The PI approves this file.
- [ ] The freeze commit records the sha256 values listed at the top.
