#!/bin/bash
# IROS27 step 02 smoke test of iros27/scripts/tree23.py: 2 objects x 2 goals, 80 kg, 40 s; with and without lane RNG.
#SBATCH -p mit_normal_gpu,mit_preemptable
#SBATCH --requeue
#SBATCH -G l40s:1
#SBATCH -c 8
#SBATCH --mem=32G
#SBATCH -t 00:45:00
#SBATCH -o logs/slurm/%x-%j.out
set -e
cd ~/quadcoop
source .venv/bin/activate
export MUJOCO_GL=egl
for LR in 1 0; do
  python iros27/scripts/tree23.py --objects cube,arch --scenarios A_straight,D_far_turn --reps 1 --masses 80 \
    --seed 9001 --horizon 40 --repeats 2 --audit 1 --lane-rng $LR --film-max 1 --prefix qc-p02-smoke-lr$LR
done
