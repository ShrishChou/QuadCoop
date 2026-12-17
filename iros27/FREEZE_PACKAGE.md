# IROS 2027 mechanism study: freeze package for approval (17 Dec 2026)

Status: every development job has finished and been analysed with the to-be-frozen scripts. Nothing is frozen, and
no confirmation seed (8741–8746) has been run. The freeze commit and the confirmation launch wait for your approval.

## 1. Experiment matrix (confirmation, as proposed)

| block | arms | decision | seeds × placements × repeats | role |
|---|---|---|---|---|
| C1 | k2: stay, rec; k3: stay, rec, recwd, hold, ghost, wd | 20 s | 8741–8746 × 3 × 3 | P1, S1, S3, S3b, S4, S5, T1, T2 |
| C2 | k4: stay, wd | 30 s | 8741–8746 × 3 × 3 | S2 |
| C.7 noise on | as C1/C2, walker noise on | 20 / 30 s | 2 seeds | robustness (pre-specified, smaller) |
| D (H1 dispatch) | tree23, 5 masses | — | 6 seeds × 3 placements | secondary |

Masses 20 / 60 / 100 kg; walker noise off; 3 objects × 2 goals; horizon 80 s; restored repeats per arm = 3.

Endpoints (unchanged): **P1** k3 @20 s rec − stay (primary, α = 0.05). **S1** hold − rec and **S2** k4 @30 s wd − stay
(key secondaries, Holm at 0.05). Everything else is estimates with 95% CIs.

## 2. Development results (seeds 1001–1003, 1 placement; audit seed 9003)

| contrast | development (279 decisions, 111 clusters) | other development runs |
|---|---|---|
| P1 rec − stay | −8.2 pp [−12.0, −4.7], p = 0.0001 | audit (8 repeats, fresh seed 9003): −9.5 [−15.3, −4.1]; sweep rerun: −8.7 [−12.1, −5.4] |
| S1 hold − rec | +2.3 pp [−2.0, +6.5], p = 0.32 | sweep rerun: +1.8 (hold −6.9, rec −8.7 vs stay) |
| S2 wd − stay (k4 @30 s) | +7.6 pp [+2.9, +12.6], Holm p = 0.006 | saves 42 robot-s (30 removed robot + 12 earlier completion) |
| S3 ghost − stay | −10.8 [−14.0, −7.6] | the re-plan alone costs as much as recruiting |
| S3b rec − ghost | +2.5 [−1.0, +5.9] | robot 4's physical presence adds nothing measurable |
| S4 2 → 3 | +14.1 [+10.0, +18.3] | |
| S5 3 → 2 | −11.2 [−15.6, −6.9] | |
| T1 recwd − stay | −2.2 [−5.4, +1.1] | temporary recruitment recovers most of the loss |
| T2 recwd − rec | +6.1 [+3.3, +9.0] | |

Mechanism (time series): incumbents' goal-directed force falls by 34 N in the first second after the call, before
robot 4 arrives. Robot 4 reaches productive contact in only 37% of recruitment calls.

Stop-weight sweep (3 seeds, 275 decisions; `outputs/pc_sweep/README.md`): stop weight ×0 to ×4 moves switches
(+3.0 → +1.4) and lost force (−33 → −22 N) as expected. Recruitment still costs 6–10 pp at every weight, and hold
(incumbents locked) costs 6.9 pp. No penalty value is proposed for confirmation.

Replay audit (`outputs/pc_audit/split_half.md`):
- Restore check: −3.2 pp [−7.4, +1.3], so no restore deficit.
- Stay/stay disagreement between repeats: 13%.
- Repeats: three give most of the available gain (SE 3.47 pp at 3 repeats vs 2.93 at 8; per-decision reliability 0.54
  vs 0.76). The 3-repeat design stands.

Default regression (v1 tree vs current, seed 9101; `outputs/pc_regress/regression_v1.md`):
- The v1 headline holds in both trees (k4 − k3: −8.8 vs −11.2 pp).
- 5 of 6 arms agree within noise. One arm, k3b (robot 3 called into the pair), is 13.8 pp [+5, +24] higher in the
  current tree.

## 3. Remaining concerns

1. **S1 is underpowered.** The pooled development estimate is about +2 pp. Power at the Holm worst case (α 0.025) is
   0.62 at the development estimate and 0.17 at half of it. Options:
   - keep S1 as specified, accepting a likely non-significant result reported with its CI; or
   - demote S1 to supporting, leaving S2 as the only key secondary (unadjusted α 0.05).

   This must be decided before the freeze; I recommend keeping it and reporting the CI.
2. **The k3b regression difference is unexplained.** The likely cause is the stale-position fix (discrepancy log B9),
   which changes the default call path. If so, the checklist item "default behaviour unchanged" is not strictly true;
   it would be an intentional bug fix, and must be recorded as a deviation. S4 (2 → 3) runs through the same call
   code. Verifying needs one short run with the fix toggled (about 0.6 GPU-h, seed 9101), or recording it as unverified.
3. **The C2 job may hit its time limit.** In development, C2 took 1.4–1.6 h for 40 tasks; confirmation C2 runs 120
   tasks in one job with a 5 h limit. Proposal: give C2 3 shards like C1, or raise its limit to 8 h. `pc_submit.sh` is
   a to-be-frozen file, so this must be changed before the freeze.
4. **The episodes are not bit-reproducible** (GPU contact solver). Claims rest on restored-replay contrasts and their
   noise estimates, as the plan states.

## 4. Actual compute (L40S GPU-h, from the development runs)

| block | per seed | total | wall at 2 GPUs |
|---|---|---|---|
| C1, 3 shards × 2.43 h | 7.3 | 44 | |
| C2, 120 tasks (≈ 3 × 1.48 h, or 3 shards) | 4.4 | 27 | |
| **§C main, 6 seeds** | 11.7 | **70** | about 35 h |
| C.7 noise on (2 seeds, 1 placement) | | about 8 | about 4 h |
| D H1 dispatch (secondary) | | about 12 | about 6 h |
| **Total as proposed** | | **about 90** | **about 45 h** |

Development spent: dev 11.7 GPU-h, audit 1.7, sweep 6.9, regressions 1.2, so about 21.5 GPU-h. QuadCoop stays at
≤ 2 GPUs, and the world-model allocation is untouched. Launched within a day of approval, confirmation finishes
before 23 Dec. H1 could be dropped to save about 6 h of wall time.

## 5. Freeze checklist status (analysis_plan.md §G)

- [x] E.1 development replication analysed with the frozen scripts (`outputs/pc_dev/`).
- [x] E.2 high-repeat audit analysed (`outputs/pc_audit/`), with split-half added.
- [x] Code reviewed (7 issues found, all fixed and re-run).
- [~] Default behaviour: new flags are no-ops at default by review, and the default smoke run completed. One arm
  differs (concern 2).
- [x] Contact pool: no overflow in development.
- [x] Films of every arm pair, including failures, exist for the development runs.
- [ ] Seeds 8741–8746 re-checked unused at the freeze commit (last checked clean on 17 Dec).
- [ ] PI approves this file and the decisions in §3.
- [ ] Freeze commit `FREEZE analysis plan v2` with sha256 of chain4_branch.py, pc_analysis.py, pc_timeseries.py and
  pc_submit.sh.

## 6. Decisions needed from you

1. Approve the freeze as specified, plus your choices on:
   - S1: keep, or demote;
   - the C2 change: shards, or an 8 h limit;
   - k3b: verify with a 0.6 GPU-h run first, or record as unverified.
2. Keep or drop H1 (§D).
