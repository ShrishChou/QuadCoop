#!/bin/bash
# IROS27 step 01: re-run the unmodified v1 kc tree (scripts/chain_branch.py, lane_rng off) on confirmation seed
# SEED in the rebuilt environment; compared per task with the committed evals/kc-s$SEED (statistical, not bitwise).
# No films: chain_branch.py has no filming option (diagnostic run; flagged).
#SBATCH -p mit_normal_gpu,mit_preemptable
#SBATCH --requeue
#SBATCH -G l40s:1
#SBATCH -c 8
#SBATCH --mem=32G
#SBATCH -t 06:00:00
#SBATCH -o logs/slurm/%x-%j.out
set -e
cd ~/quadcoop
source .venv/bin/activate
export MUJOCO_GL=egl
nvidia-smi --query-gpu=name,driver_version --format=csv,noheader
python scripts/chain_branch.py --masses 20,40,60,80,100 --seed $SEED --prefix qc-p01-rerun-kc-s$SEED
