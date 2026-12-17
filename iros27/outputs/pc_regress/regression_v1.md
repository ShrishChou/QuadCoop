# Default-settings regression: arxiv-v1 tree vs current chain4_branch.py (development only)

Both with only v1 arguments: `--masses 60 --reps 2 --seed 9101 --film-max 2`, 80 tasks per arm, paired by task.
v1 = tag arxiv-v1 (b5831e0) sparse worktree; current = main at the time of the run. Runs: qc-pc-regress-v1 (output in the
v1 worktree, ~/orcd/scratch/quadcoop/wt_arxiv_v1/logs/evals/qc-pc-regress-v1), qc-pc-regress-new.

| arm | v1 success | current success | current - v1 (pp, 95% cluster CI) | same outcome |
|---|---|---|---|---|
| k2 | 72% | 81% | +8.8 [-1.2, +18.8] | 79% |
| k2null | 75% | 81% | +6.2 [-2.5, +16.2] | 81% |
| k3 | 75% | 70% | -5.0 [-16.2, +6.3] | 70% |
| k3b | 69% | 82% | +13.8 [+5.0, +23.8] | 79% |
| k3null | 71% | 75% | +3.8 [-7.5, +15.0] | 74% |
| k4 | 66% | 59% | -7.5 [-20.0, +5.0] | 68% |
| k4 - k3, v1 | | | -8.8 [-18.8, +1.2] | |
| k4 - k3, current | | | -11.2 [-20.0, -2.5] | |

Reading:
- Not bitwise reproducible (GPU contact solver; 68-81% same outcome per task, against ~13% stay/stay disagreement
  between restored replays in the audit, so two independent runs of one task disagree in ~20-30% of tasks).
- The v1 headline (adding a fourth robot lowers success) holds in both trees with similar size.
- One arm differs beyond noise: k3b (robot 3 called into the pair at t2) is 13.8 pp higher in the current tree. Five
  other arms show no difference. Candidate cause: the stale-position fix (discrepancy log B9: the call now reads
  positions after a forward pass, so the recruit's contact choice uses the robots' true positions). Not yet verified;
  k3b is not a confirmatory arm of plan v2, but S4 (2 -> 3 recruitment) uses the same call code path.
