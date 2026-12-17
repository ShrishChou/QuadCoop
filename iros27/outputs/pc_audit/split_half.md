# High-repeat replay audit (seed 9003, development only): how many repeats per decision

Run: qc-pc-aud-s9003 (k3 @ 20 s, stay vs rec, 8 restored repeats per arm, walker noise off, 3 placements x 1 rep, 20/60/100 kg).
91 eligible decisions (37 placement clusters).

| quantity | value |
|---|---|
| P1 (rec - stay), all 8 repeats | -9.5 pp [-15.3, -4.1], studentized sign-flip p = 0.002 |
| P1 from repeats 0-2 / repeats 3-7 | -7.0 pp / -11.0 pp |
| restored stay minus uninterrupted root | -3.2 pp [-7.4, +1.3] (no restore deficit) |
| stay/stay disagreement between repeats | 13.2% |
| within-decision variance of the contrast (replay noise, per repeat) | 0.151 |
| between-decision variance of the true contrast (heterogeneity) | 0.059 |
| split-half correlation of the per-decision contrast (4 vs 4 repeats) | 0.62 (Spearman-Brown, 8 repeats: 0.76) |

Per-decision standard error of P1 (no clustering) and reliability of a decision's contrast, by repeats:

| repeats | SE (pp, 91 decisions) | reliability |
|---|---|---|
| 1 | 4.81 | 0.28 |
| 2 | 3.85 | 0.44 |
| 3 | 3.47 | 0.54 |
| 4 | 3.27 | 0.61 |
| 8 | 2.93 | 0.76 |

Reading: three repeats get most of the gain available from repeats (the SE falls 28% from 1 to 3 repeats and only a further
16% from 3 to 8). Beyond three repeats, compute is better spent on more decisions (seeds / placements). The 3-repeat
confirmation design stands. The audit reproduces the development P1 direction and size on a seed not used in development.
