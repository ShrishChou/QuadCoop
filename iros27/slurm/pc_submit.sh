#!/bin/bash
# Controlled recruitment / release interventions (analysis_plan.md v2, section C). One place for every run's arguments.
#
#   iros27/slurm/pc_submit.sh dev        # noise-off development replication, seeds 1001-1003 (one placement per goal)
#   iros27/slurm/pc_submit.sh audit      # high-repeat replay audit (development only), seed 9003
#   iros27/slurm/pc_submit.sh sweep      # stop-weight sensitivity (development only), seeds 1001-1003
#   iros27/slurm/pc_submit.sh confirm    # CONFIRMATION, seeds 8741-8746: only after the freeze commit
#   iros27/slurm/pc_submit.sh robust     # CONFIRMATION noise-on robustness, seeds 8741-8742: only after the freeze
#
# Jobs are chained so that at most two QuadCoop GPUs run at once (the world-model allocation is left alone):
# DEP=a:b makes the first two jobs wait for a and b (the two running QuadCoop jobs); every later job waits for the
# one two places before it.
# DRY=1 prints the commands without submitting.
set -euo pipefail
cd ~/quadcoop
STAGE=${1:?stage}

COMMON="--dyn-reps 3 --hold-s 10 --mech-window 10 --recwd-after 10 --rr-force 1 --ts 1 --lane-rng 1 --masses 20,60,100 --film-max 4"
C1_PLAN="20:k2=stay,rec;20:k3=stay,rec,recwd,hold,ghost,wd"   # P1, S1, S3, S3b, S4, S5, T1, T2
C2_PLAN="30:k4=stay,wd"                                  # S2
SW_PLAN="20:k3=stay,rec,hold,sw0,sw05,sw2,sw4"          # stop_weight x 0, 0.5, (1 = rec), 2, 4, and the hard hold

JOBS=()   # "name|args|time"
case $STAGE in
  dev)
    for s in 1001 1002 1003; do
      JOBS+=("qc-pc-dev-s$s-c1|--seed $s --reps 3 --only-rep 0 --walker-noise 0 --dyn-plan $C1_PLAN|04:00:00")
      JOBS+=("qc-pc-dev-s$s-c2|--seed $s --reps 3 --only-rep 0 --walker-noise 0 --dyn-plan $C2_PLAN|03:00:00")
    done ;;
  audit)
    JOBS+=("qc-pc-aud-s9003|--seed 9003 --reps 3 --only-rep 0 --walker-noise 0 --dyn-plan 20:k3=stay,rec --dyn-reps-override 8|04:00:00") ;;
  sweep)
    for s in 1001 1002 1003; do
      JOBS+=("qc-pc-sweep-s$s|--seed $s --reps 3 --only-rep 0 --walker-noise 0 --dyn-plan $SW_PLAN|04:00:00")
    done ;;
  confirm)
    git diff --quiet HEAD -- scripts/chain4_branch.py iros27/scripts/pc_analysis.py iros27/slurm/pc_submit.sh \
      || { echo "uncommitted changes to frozen files: refusing"; exit 1; }
    git log -1 --format=%s | grep -q "^FREEZE" || git log --format=%s | grep -q "^FREEZE analysis plan v2" \
      || { echo "no FREEZE commit: refusing"; exit 1; }
    for s in 8741 8742 8743 8744 8745 8746; do
      for i in 0 1 2; do
        JOBS+=("qc-pc-conf-s$s-c1-sh$i|--seed $s --reps 3 --shard $i/3 --walker-noise 0 --dyn-plan $C1_PLAN|05:00:00")
      done
      JOBS+=("qc-pc-conf-s$s-c2|--seed $s --reps 3 --walker-noise 0 --dyn-plan $C2_PLAN|05:00:00")
    done ;;
  robust)
    git log --format=%s | grep -q "^FREEZE analysis plan v2" || { echo "no FREEZE commit: refusing"; exit 1; }
    for s in 8741 8742; do
      JOBS+=("qc-pc-rob-s$s-c1|--seed $s --reps 3 --only-rep 0 --walker-noise 1 --dyn-plan 20:k3=stay,rec,hold|03:00:00")
      JOBS+=("qc-pc-rob-s$s-c2|--seed $s --reps 3 --only-rep 0 --walker-noise 1 --dyn-plan $C2_PLAN|03:00:00")
    done ;;
  *) echo "unknown stage $STAGE"; exit 1 ;;
esac

IFS=':' read -r -a PRE <<< "${DEP:-}"   # DEP=a:b -> the first job waits for a, the second for b
IDS=()
for j in "${JOBS[@]}"; do
  IFS='|' read -r NAME ARGS T <<< "$j"
  ARGS="$COMMON $ARGS"
  if [[ $ARGS == *"--dyn-reps-override "* ]]; then  # the audit's repeats replace the common 3
    R=$(sed -E 's/.*--dyn-reps-override ([0-9]+).*/\1/' <<< "$ARGS")
    ARGS=$(sed -E "s/--dyn-reps 3/--dyn-reps $R/; s/ --dyn-reps-override [0-9]+//" <<< "$ARGS")
  fi
  k=${#IDS[@]}
  if (( k >= 2 )); then D="-d afterany:${IDS[$((k - 2))]}"
  elif [[ -n ${PRE[$k]:-} ]]; then D="-d afterany:${PRE[$k]}"; else D=""; fi
  if [[ ${DRY:-0} == 1 ]]; then
    JID="J$k"; echo "$JID $NAME  [$T]  $D  $ARGS"
  else
    JID=$(PREFIX=$NAME ARGS="$ARGS" sbatch --parsable -J "$NAME" -t "$T" $D --export=ALL iros27/slurm/chain4.sbatch)
    echo "$NAME $JID"
  fi
  IDS+=("$JID")
done
