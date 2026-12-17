# Stop-weight sweep (development seeds 1001-1003, k3 @ 20 s, 275 eligible decisions, 3 restored repeats)

Arms recruit robot 4 with the planner's stop weight scaled by 0, 0.5, 1 (= rec), 2 and 4, plus hold (incumbents
locked). Differences vs stay, 95% cluster-bootstrap CIs (stop_weight_sweep.csv):

| arm | stop weight x | success (pp) | incumbent switches | incumbent goal force (N) | progress (m) |
|---|---|---|---|---|---|
| sw0 | 0 | -8.0 [-11.6, -4.4] | +3.04 | -32.5 | -0.06 |
| sw05 | 0.5 | -6.1 [-9.4, -2.9] | +2.11 | -27.1 | -0.05 |
| rec | 1 | -8.7 [-12.1, -5.4] | +1.86 | -24.8 | -0.06 |
| sw2 | 2 | -8.4 [-12.0, -4.7] | +1.50 | -23.7 | -0.05 |
| sw4 | 4 | -9.8 [-13.2, -6.4] | +1.41 | -22.3 | -0.05 |
| hold | locked | -6.9 [-9.9, -4.0] | -2.32 | -3.1 | -0.03 |

Reading: the stop weight moves the mechanism measures in the expected direction (fewer incumbent switches, less lost
force), but no value from 0 to 4x makes recruitment break even; success stays 6-10 pp below stay with overlapping CIs.
Even locking the incumbents (hold) costs 6.9 pp. Re-planning penalties alone do not explain the recruitment cost; the
remaining cost is in the recruit's own arrival (walk-in, interference). Confirming a tuned penalty would not change the
paper's claims, so no sweep arm is proposed for confirmation.
