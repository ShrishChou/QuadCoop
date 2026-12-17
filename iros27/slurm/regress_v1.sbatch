#!/bin/bash
# Default-settings regression check (analysis_plan.md v2, section G): the published v1 tree script (tag arxiv-v1, v1 src)
# against the current script, both with only v1 arguments. MODE=v1|new PREFIX=... sbatch -J $PREFIX --export=ALL iros27/slurm/regress_v1.sbatch
# The v1 code is a sparse worktree of arxiv-v1 (scripts/, src/) at ~/orcd/scratch/quadcoop/wt_arxiv_v1.
#SBATCH -p mit_normal_gpu,mit_preemptable
#SBATCH --requeue
#SBATCH -G l40s:1
#SBATCH -c 8
#SBATCH --mem=48G
#SBATCH -t 01:30:00
#SBATCH -o logs/slurm/%x-%j.out
set -e
cd ~/quadcoop
source .venv/bin/activate
export MUJOCO_GL=egl
Q=~/orcd/scratch/quadcoop/evals_runs/$PREFIX
mkdir -p $Q && ln -sfn $Q logs/evals/$PREFIX
ARGS="--masses 60 --reps 2 --seed 9101 --film-max 2 --prefix $PREFIX"
if [[ $MODE == v1 ]]; then
  WT=~/orcd/scratch/quadcoop/wt_arxiv_v1
  echo "v1 code: $(git -C $WT rev-parse --short HEAD)"
  PYTHONPATH=$WT/src python -c "import quadcoop; print('quadcoop from', quadcoop.__file__)"
  PYTHONPATH=$WT/src python $WT/scripts/chain4_branch.py $ARGS
else
  echo "current code: $(git rev-parse --short HEAD) dirty=$(git status --porcelain | wc -l)"
  python -c "import quadcoop; print('quadcoop from', quadcoop.__file__)"
  python scripts/chain4_branch.py $ARGS
fi
