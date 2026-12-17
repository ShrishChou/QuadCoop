#!/bin/bash
# IROS27 2 -> 3 trees (iros27/scripts/tree23.py). Usage:
#   PREFIX=qc-p02-dbg-lr1 ARGS="--seed 9001 ..." sbatch -J qc-p02-dbg-lr1 iros27/slurm/tree23.sbatch
# Outputs: logs/evals/$PREFIX -> ~/orcd/scratch/quadcoop/evals_runs/$PREFIX (episodes, traces, films)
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
Q=~/orcd/scratch/quadcoop/evals_runs/$PREFIX
mkdir -p $Q && ln -sfn $Q logs/evals/$PREFIX
nvidia-smi --query-gpu=name,driver_version --format=csv,noheader
echo "git $(git rev-parse --short HEAD) dirty=$(git status --porcelain | wc -l)"
python iros27/scripts/tree23.py $ARGS --prefix $PREFIX
