# IROS 2027 revision workspace

The work order is `QuadCoop_IROS_2027_Plan.md` (15 Dec 2026). arXiv v1 is frozen as the git tag `arxiv-v1` (b5831e0).
New work lives under `iros27/`. One change outside it, `src/quadcoop/coop2/mdp.py`, adds a `lane_rng` flag that is
off by default, so v1 behaviour is unchanged.

## Layout

| path | what |
|---|---|
| `scripts/p01_reproduce.py` | Step 01: recomputes every Table V / VIII-E number from the committed kc trees (exact), plus the placement-cluster CIs |
| `scripts/p01_manifest.py` | Step 01: `outputs/p01/cohort_manifest.csv` |
| `scripts/p01_compare_rerun.py` | Step 01: a v1 tree re-run in the rebuilt environment vs the committed tree |
| `scripts/p02_sham_existing.py` | Step 02, part 1: stay/stay sham disagreement already in the v1 trees |
| `scripts/tree23.py` | Steps 02–03: the 2 → 3 tree (kc design), restore audit, R repeats per action, lane RNG, films |
| `scripts/termination.py`, `tests/` | Step 02: the success/fall rule factored out, with logic fixtures (`pytest iros27/tests`) |
| `scripts/p02_replay_analyze.py` | Step 02, part 2: per-run state checks (obs/action/assignment at the copy, drift) from tree23 runs |
| `scripts/p02_audit_report.py` | Step 02 + 04 corrected: `outputs/p02/replay_audit.csv`, `noise_headroom.csv`, `audit_report.md` (pooled audit, by family, mass and direction; noise share of headroom) |
| `scripts/p06_static_compare.py` | Step 06: static vs dynamic predictors on v1 seeds (`outputs/p06/`) |
| `scripts/pd_dyn_analysis.py` | Team-composition trees (`chain4_branch.py --dyn`): action vs stay, restore check, policies vs cross-replicate oracle, prediction (`outputs/pd/`) |
| `scripts/p03_tables.py` | Step 03: decisions / observations / outcomes / predictions parquet (v1 or tree23 runs) |
| `scripts/p04_headroom.py` | Step 04: paired classes, headroom, hindsight and noise ceilings, budget ceiling, plots |
| `slurm/*.sbatch` | GPU jobs. All QuadCoop job names start with `qc-p<step>-`; world-model jobs are `g1wm-*` |
| `env.lock` | `uv pip freeze` of the rebuilt venv |
| `outputs/` | small CSV / MD / PNG deliverables (large run output goes to `~/orcd/scratch/quadcoop/`) |

Run data: `logs/evals/<prefix>` is a symlink into `~/orcd/scratch/quadcoop/evals_runs/<prefix>`. Policies come from
wandb `quadcoop-marl-policies:v0` and `quadcoop-single-robot-policies:v0`, staged in
`~/orcd/scratch/quadcoop/artifacts` and linked into `logs/keep` and `logs/evals/{walker-anymal-v1, s2b-anymal-term80}`.
Analysis tables: `~/orcd/scratch/quadcoop/tables/`.

## Status

| step | state | deliverable |
|---|---|---|
| 01 freeze and reconcile | done for everything with surviving data; the four-robot, placement and late-help cohorts need re-runs | `outputs/p01/cohort_manifest.csv`, `reproduction.csv`, `discrepancy_log.md`, `kc_counts.csv`, `kc_cluster_ci.csv`, `environment.txt` |
| 02 replay audit | done, incl. walker noise off: restore exact; outcome noise (~15%) is chaotic sensitivity, the same with or without the injected walker noise | `outputs/p02/replay_audit_existing.csv`, `replay_audit.csv`, `noise_headroom.csv`, `audit_report.md` |
| 03 tables | builder done and run on v1 | `~/orcd/scratch/quadcoop/tables/v1/*.parquet` |
| 04 headroom | done on the v1 trees; recomputed on the corrected audit (64–86% noise) | `outputs/p04/*`, `outputs/p02/noise_headroom.csv` |
| 05 splits / protocol | draft, two items open before freeze | `analysis_plan.md` |
| 06 comparison | done on v1 seeds: no predictor beats strong static | `outputs/p06/*` |
| 07 intervention C | dev done (seeds 1001–1003): k4 − k3null −5.0 pp, hold removes incumbent switching and recovers about half; sham bias = chance (log B7) | `scripts/p07_dev_analysis.py`, `outputs/p07/*` |
| pd team composition | dev done (seed 1001, decisions 14/30/45 s): preferred size 3 throughout; 4→3 release +11/+22 pp; no reproducible headroom over fixed team-size rules | `outputs/pd/feasibility_report.md`, `scripts/pd_dyn_analysis.py` |
| decision | report written; feasibility report recommends a mechanism-focused paper | `outputs/decision_report.md`, `outputs/pd/feasibility_report.md` |
| 08–10 | after the freeze | |
