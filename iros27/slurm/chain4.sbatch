#!/bin/bash
# IROS27 four-robot trees (scripts/chain4_branch.py). PREFIX=... ARGS="..." sbatch -J $PREFIX --export=ALL iros27/slurm/chain4.sbatch
#SBATCH -p mit_normal_gpu,mit_preemptable
#SBATCH --requeue
#SBATCH -G l40s:1
#SBATCH -c 8
#SBATCH --mem=48G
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
python scripts/chain4_branch.py $ARGS --prefix $PREFIX
