# Controlled recruitment / release interventions

Runs: qc-pc-aud-s9003

## Contrasts (success in pp; window metrics over the 10 s after the decision)

| id | role | dec_t | root | contrast | group | n_decisions | n_clusters | succ | p | p_holm | t_goal | rs_after | fall_after | force_inc | force_all | force_inc_post | force_all_post | switch_inc | progress | rr_s_inc | rr_Ns_inc | call_infeasible_pct |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| P1 | primary | 20.0 | k3 | rec - stay | all | 91 | 37 | -9.48 [-15.28, -4.07] | 0.0022 |  | +5.29 [+2.99, +7.72] | +35.64 [+27.09, +44.28] | +5.22 [+0.70, +9.68] | -30.52 [-44.78, -18.58] | -20.31 [-34.22, -8.31] | -27.87 [-38.99, -18.51] | -10.61 [-21.06, -1.44] | +2.41 [+1.70, +3.17] | -0.04 [-0.08, +0.00] | +0.04 [-0.36, +0.45] | +21.84 [-35.19, +81.86] | 22.0 |
| P1 | primary | 20.0 | k3 | rec - stay | 20 kg | 25 | 25 | -15.00 [-24.00, -6.50] | 0.0050 |  | +8.66 [+3.97, +13.78] | +24.63 [+9.01, +40.80] | +13.50 [+7.50, +21.00] | -6.30 [-10.11, -2.89] | -6.13 [-9.93, -2.61] | -4.84 [-8.21, -1.79] | -4.91 [-8.15, -1.96] | +3.00 [+1.77, +4.34] | -0.02 [-0.05, +0.01] | +0.05 [-1.13, +1.19] | +60.09 [-82.88, +209.69] | 20.0 |
| P1 | primary | 20.0 | k3 | rec - stay | 60 kg | 32 | 32 | -8.20 [-19.14, +1.95] | 0.1809 |  | +4.40 [-0.04, +9.03] | +37.93 [+21.18, +55.28] | +0.00 [-6.25, +5.86] | -18.03 [-30.31, -6.20] | -11.69 [-23.98, -0.54] | -15.78 [-27.43, -5.05] | -7.87 [-19.78, +2.75] | +1.89 [+1.04, +2.80] | -0.08 [-0.15, -0.01] | +0.21 [-0.64, +1.14] | +29.47 [-96.30, +161.51] | 21.9 |
| P1 | primary | 20.0 | k3 | rec - stay | 100 kg | 34 | 34 | -6.62 [-16.54, +2.21] | 0.2127 |  | +3.66 [+0.54, +7.77] | +41.58 [+24.15, +60.28] | +4.04 [-4.78, +12.50] | -60.08 [-89.31, -33.52] | -38.84 [-68.71, -11.64] | -56.20 [-77.41, -35.97] | -17.37 [-39.47, +3.03] | +2.45 [+1.69, +3.31] | -0.02 [-0.13, +0.09] | -0.12 [-0.73, +0.53] | -13.47 [-107.69, +81.92] | 23.5 |

## Temporary recruitment (k3 @ 20 s, one eligible population)

(none)

## Ghost validation

(none)

## Robustness of key contrasts (success, pp)

| id | group | n | est_pp | studentized_t | p_signflip_studentized | ci |
|---|---|---|---|---|---|---|
| P1 | all | 91 | -9.48 | -3.28 | 0.0021 |  |
| P1 | seed 9003 | 91 | -9.48 |  |  | [-15.3, -4.2] |
| P1 | without seed 9003 | 0 |  |  |  | [+nan, +nan] |
| P1 | object arch | 10 | -12.5 |  |  | [-29.7, +0.0] |
| P1 | object cube | 8 | -20.31 |  |  | [-50.0, -2.5] |
| P1 | object cylinder | 10 | -13.75 |  |  | [-43.8, +5.0] |
| P1 | object dumbbell | 12 | -7.29 |  |  | [-13.5, -2.1] |
| P1 | object l_shape | 10 | -10.0 |  |  | [-30.7, +10.2] |
| P1 | object long | 8 | 4.69 |  |  | [+2.5, +6.2] |
| P1 | object plus | 11 | -5.68 |  |  | [-10.4, +0.0] |
| P1 | object sphere | 1 |  |  |  | [+nan, +nan] |
| P1 | object t_shape | 12 | -1.04 |  |  | [-14.6, +13.5] |
| P1 | object u_channel | 9 | -23.61 |  |  | [-37.5, -7.1] |

## Dependence: SE by clustering level

| id | cluster_level | clusters | se_pp | design_effect |
|---|---|---|---|---|
| P1 | decision (none) | 91 | 2.93 | 1.0 |
| P1 | placement (frozen) | 37 | 2.89 | 0.97 |
| P1 | seed x object | 10 | 2.64 | 0.81 |
| P1 | seed | 1 | 0.0 | 0.0 |

## Power for the confirmation design

| id | alpha | effect | effect_pp | se_dev_pp | clusters_dev | se_conf_pp | clusters_conf | power |
|---|---|---|---|---|---|---|---|---|
| P1 | alpha 0.05 | dev estimate | 9.48 | 2.89 | 37 | 0.68 | 666 | 1.0 |
| P1 | alpha 0.05 | half the dev estimate | 4.74 | 2.89 | 37 | 0.68 | 666 | 1.0 |

## Eligibility

| dec_t | dec_root | mass | decisions | eligible |
|---|---|---|---|---|
| 20.0 | k3 | 20.0 | 40 | 25 |
| 20.0 | k3 | 60.0 | 40 | 32 |
| 20.0 | k3 | 100.0 | 40 | 34 |

## Withdrawal accounting

(none)

## Stop-weight sweep (development)

(none)

## Replay noise

| dec_t | root | n | reps | stay_stay_disagree_pct | restored_mean_minus_uninterrupted_pp |
|---|---|---|---|---|---|
| 20.0 | k3 | 91 | 8 | 13.2 | -3.2 [-7.4, +1.3] |
