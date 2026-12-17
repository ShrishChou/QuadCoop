# IROS 2027 revision workspace

The work order is `QuadCoop_IROS_2027_Plan.md` (15 Dec 2026). arXiv v1 is frozen as the git tag `arxiv-v1` (b5831e0).
New work lives under `iros27/`. Changes outside it are behind flags that are off by default, so v1 behaviour is
unchanged:
- `src/quadcoop/coop2/mdp.py`: `lane_rng`.
- `scripts/branch_help.py`: `ContactMonitor`, read-only.
- `scripts/chain4_branch.py`: `--dyn`, `--dyn-plan`, `--hold-s`, `--rr-force`, `--walker-noise`, `--lane-rng`, `--shard`, `--only-rep`, `--probe`, `--nconmax`.

**Primary framing since 17 Dec 2026 (analysis plan v2):** a mechanism study of adding a robot. Recruitment and release
are controlled interventions; H1 dispatch is secondary. See `analysis_plan.md`.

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
| `scripts/pc_analysis.py` | Plan v2 §C: the frozen analysis of the controlled interventions (`outputs/pc_*`) |
| `slurm/pc_submit.sh` | Plan v2: every §C / §E run's arguments (dev, audit, sweep, confirm, robust), chained to at most 2 GPUs |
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
| 05 splits / protocol | v2 draft: controlled interventions primary (seeds 8741–8746), H1 secondary; freeze checklist in §G | `analysis_plan.md` |
| 06 comparison | done on v1 seeds: no predictor beats strong static | `outputs/p06/*` |
| 07 intervention C | dev done (seeds 1001–1003): k4 − k3null −5.0 pp, hold removes incumbent switching and recovers about half; sham bias = chance (log B7) | `scripts/p07_dev_analysis.py`, `outputs/p07/*` |
| pd team composition | dev done (seed 1001, decisions 14/30/45 s): preferred size 3 throughout; 4→3 release +11/+22 pp; no reproducible headroom over fixed team-size rules | `outputs/pd/feasibility_report.md`, `scripts/pd_dyn_analysis.py` |
| decision | mechanism-focused paper chosen 17 Dec (plan v2); learned team-composition policy discontinued | `outputs/decision_report.md`, `outputs/pd/feasibility_report.md` |
| 08–10 | after the freeze | |

## Reproducing

**Environment.**
- `uv venv && uv pip install -r iros27/env.lock`.
- MuJoCo 3.10.0, mujoco-warp 3.10.0.1, mjlab c0e0648d.
- Assets come from `scripts/fetch_assets.py`.
- Policies come from wandb `quadcoop-marl-policies:v0` and `quadcoop-single-robot-policies:v0`, linked as described above.
- All GPU runs used one NVIDIA L40S.

**Development results, as committed:**

| result | runs | analysis |
|---|---|---|
| replay audit, noise on / off | `iros27/slurm/tree23.sbatch` with `ARGS="--seed 9002 --masses 20,40,60 --reps 1 --repeats 2 --audit 1 --lane-rng 1 [--walker-noise 0]"` (and `80,100`) | `python iros27/scripts/p02_audit_report.py` |
| static vs dynamic (v1 seeds) | none (CPU) | `python iros27/scripts/p06_static_compare.py` |
| intervention C, development | `chain4.sbatch` with `ARGS="--hold-s 10 --mech-window 10 --masses 20,60,100 --seed 100{1,2,3} --film-max 4"` | `python iros27/scripts/p07_dev_analysis.py` |
| team-composition grid | `chain4.sbatch` with `ARGS="--dyn {14,30,45} --dyn-reps 2 --masses 20,60,100 --reps 1 --seed 1001 --lane-rng 1 --walker-noise 0 --film-max 2"` | `python iros27/scripts/pd_dyn_analysis.py --runs logs/evals/qc-pd-dev-s1001-d{14,30,45} --out iros27/outputs/pd` |
| plan v2 development (E.1–E.3) | `iros27/slurm/pc_submit.sh dev`, `audit`, `sweep` | `python iros27/scripts/pc_analysis.py --runs 'logs/evals/qc-pc-dev-*' --out iros27/outputs/pc_dev` |

**Confirmation:** only after the `FREEZE analysis plan v2` commit.
1. `iros27/slurm/pc_submit.sh confirm`, then `robust`.
2. `python iros27/scripts/pc_analysis.py --runs 'logs/evals/qc-pc-conf-*' --out iros27/outputs/pc_conf`.

Run output is not committed (it lives on scratch). Every run writes `episodes.csv`, `summary.md`, `contact_monitor.jsonl` and matched films under `videos/`.
