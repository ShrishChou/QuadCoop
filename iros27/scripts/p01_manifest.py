"""IROS 2027 plan, step 01: the cohort manifest (one row per experimental cohort behind a paper / README number).

    python iros27/scripts/p01_manifest.py   ->  iros27/outputs/p01/cohort_manifest.csv

Sources: the arXiv v1 text (sections VII-IX), docs/k_dispatch.md, docs/why_questions.md, docs/marl_teams.md,
docs/late_help.md, the generating scripts' argparse defaults and docstrings, and git history. Fields that the
surviving record does not establish say "unknown" rather than a guess.
"""
from __future__ import annotations

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

ENV = ("mjlab c0e0648d (pinned in pyproject); mujoco-warp 3.10.0.1; torch/mujoco versions: see "
       "iros27/outputs/p01/environment.txt (rebuilt venv, 2026-12-15); original run venv deleted")
HW_L40S = "1x L40S (mit_normal_gpu / mit_preemptable), 8 CPU, 32 GB (per slurm/submit_penalty_place.sh)"
SUCCESS = "within 10 cm and 6 deg of target, held 1 s continuously"
FALL = "any robot tips > 90 deg (paper III); exact implementation to confirm in step 02 fixtures"
TEN = "cube,long,sphere,cylinder,arch,dumbbell,t_shape,l_shape,u_channel,plus"
GOALS = "A_straight 3m/0deg; B_left 3m/60deg/turn30; C_backright 3m/-135deg/turn-60; D_far_turn 5m/0deg/turn90"
PLANNER = "contact planner expert rule 4 + Stage-4 executor turn_debug/model_15000 (wandb quadcoop-marl-policies:v0)"

COHORTS = [
    dict(cohort_id="C01_kc_train", paper_location="Table V (fit data); docs k_dispatch", status="committed+verified",
         script="scripts/chain_branch.py", code_commit="184d8c9 (last kc-path change); data committed a0c4bc9",
         command="python scripts/chain_branch.py --masses 20,40,60,80,100 --seed {1001,1002,1003} --prefix kc-s{seed}",
         geometry=TEN, scale="1.0", masses="20,40,60,80,100", goals=GOALS, placements="3 reps x 1 seed each; placement "
         "(robot bearings/gaps) drawn from Random('{seed}-coop2') per (object,goal,rep) and SHARED across masses",
         seeds="1001,1002,1003", decision_schedule="t1=8 s add robot 2?; t2=20 s add next robot? (robot 1 scripted "
         "solo until 8 s)", arms="k1,k1null,k2a,k2null,k2b,k3", terminal=f"success: {SUCCESS}; fall: {FALL}",
         horizon_s="80 (clock not restarted at branch)", planner=PLANNER + "; trio = helper_branch joint search",
         helper_start="teleported at call to 3.0 m behind object w.r.t. goal, 0.8 m lateral away from robots",
         travel_rule="physical walk-in by scripted ContactController; no synthetic time deduction in payoff",
         eligibility="k2a not ended (success/fall) by t2=20 s", repeats="1 rollout per leaf; GPU not bitwise "
         "reproducible", starts="1800", eligible="see kc_counts (train)", rejected="none recorded",
         data_location="evals/kc-s100{1,2,3}/episodes.csv", env=ENV, hardware="unknown (L40S class per era scripts)"),
    dict(cohort_id="C02_kc_dev", paper_location="Table V (baseline + tau selection); docs 'The tree' table",
         status="committed+verified", script="scripts/chain_branch.py", code_commit="184d8c9; data a0c4bc9",
         command="python scripts/chain_branch.py --masses 20,40,60,80,100 --seed {7100,7900} --prefix kc-s{seed}",
         geometry=TEN, scale="1.0", masses="20,40,60,80,100", goals=GOALS, placements="as C01", seeds="7100,7900",
         decision_schedule="as C01", arms="as C01", terminal="as C01", horizon_s="80", planner="as C01",
         helper_start="as C01", travel_rule="as C01", eligibility="as C01", repeats="1", starts="1200",
         eligible="1120", rejected="none; NOTE these seeds informed the 'mass, then delta' ranker design (dev, not test)",
         data_location="evals/kc-s7100, evals/kc-s7900", env=ENV, hardware="unknown"),
    dict(cohort_id="C03_kc_confirm", paper_location="Table V; VIII-E text (49% vs 80%, 63.4 vs 65.0)",
         status="committed+verified (exact)", script="scripts/chain_branch.py + scripts/k_confirm.py evaluate",
         code_commit="tree code identical to C01 for 3 robots (only njmax for 4 robots changed, e353bc2); frozen file "
         "ec5dfd3 (2026-11-21 23:14) precedes data commit f8d7fab (2026-11-22 10:12)",
         command="chain_branch.py --seed 810{1..6}; k_confirm.py evaluate --frozen frozen/k_confirm_2to3.json "
         "--test logs/evals/kc-s810{1..6} --out logs/evals/k-confirm", geometry=TEN, scale="1.0",
         masses="20,40,60,80,100", goals=GOALS, placements="as C01", seeds="8101-8106", decision_schedule="as C01; "
         "only the t2 2->3 decision is analysed", arms="k2a (stay), k3 (recruit), k2null (sham stay)",
         terminal="as C01", horizon_s="80", planner="as C01", helper_start="as C01", travel_rule="as C01",
         eligibility="k2a not ended by t2", repeats="1", starts="3600", eligible="3388",
         rejected="212 starts not eligible: 112 delivered before 20 s, 100 fell before 20 s (70 robot 1, 30 robot 2); "
         "144 eligible recruit leaves where robot 3 never activated (phantom helper, kept in v1)",
         data_location="evals/kc-s810{1..6}", env=ENV, hardware="unknown"),
    dict(cohort_id="C04_k4c_train", paper_location="VIII-G (rule fit); docs k_dispatch 'Corrected 3->4 transfer'",
         status="RAW LOST (logs/ deleted 2026-12-15); only doc summaries", script="scripts/chain4_branch.py",
         code_commit="550ba73 or later (phantom fix); exact commit unknown",
         command="chain4_branch.py --masses 20,40,60 / 80,100 --seed {1001,1002,1003} --prefix k4c-s{seed}{a,b}",
         geometry=TEN, scale="1.0", masses="20,40,60,80,100", goals=GOALS, placements="3 reps", seeds="1001-1003",
         decision_schedule="pair (learned executor) from t=0; robot 3 at t1=8 s or t2=20 s; robot 4 at t2=20 s",
         arms="k2,k2null,k3b,k3,k3null,k4 (NB: here k3 = robot 3 at 8 s, unlike kc where k3 = robot 3 at 20 s)",
         terminal="as C01", horizon_s="80", planner="as C01; two-helper bounded joint search (top-8 prune; current "
         "contact always a candidate after 9feaa6f)", helper_start="as C01", travel_rule="as C01",
         eligibility="2->3: k2 not ended by t2; 3->4: k3 not ended by t2", repeats="1", starts="1800",
         eligible="unknown per set", rejected="supersedes k4-s100x (phantom-helper bug)", data_location="none",
         env=ENV, hardware="B200 for 4-robot jobs per commit 2c185da (marl teams); trees: unknown"),
    dict(cohort_id="C05_k4c_test", paper_location="VIII-G (941 pair / 920 trio decisions; +12.1, -10.3, -1.8, -8.5)",
         status="RAW LOST; only doc summaries", script="scripts/chain4_branch.py + scripts/k_transfer.py "
         "(sha256 5120f7e37d55)", code_commit="550ba73 or later", command="k_transfer.py --train "
         "logs/evals/k4c-s100{1,2,3}{a,b} --test logs/evals/k4c-s840{1,2}{a,b} --out logs/evals/k-transfer-c",
         geometry=TEN, scale="1.0", masses="20,40,60,80,100", goals=GOALS, placements="3 reps", seeds="8401,8402",
         decision_schedule="as C04", arms="as C04", terminal="as C01", horizon_s="80", planner="as C04",
         helper_start="as C01", travel_rule="as C01", eligibility="as C04", repeats="1", starts="1200",
         eligible="941 (2->3), 920 (3->4)", rejected="8201-8202 opened once on pre-fix code and retired",
         data_location="none", env=ENV, hardware="unknown"),
    dict(cohort_id="C06_k4_prefix_REJECTED", paper_location="none (superseded)", status="rejected; raw lost",
         script="scripts/chain4_branch.py", code_commit="before 9feaa6f / 550ba73",
         command="chain4_branch.py --seed {1001-1003, 8201, 8202} --prefix k4-s{seed}{a,b}", geometry=TEN,
         scale="1.0", masses="20-100", goals=GOALS, placements="3 reps", seeds="1001-1003, 8201-8202",
         decision_schedule="as C04", arms="as C04", terminal="as C01", horizon_s="80", planner="pre-fix search",
         helper_start="as C01", travel_rule="as C01", eligibility="as C04", repeats="1", starts="3000", eligible="",
         rejected="phantom helper: a called helper with no feasible assignment never activated but team size went "
         "to k+1 (348 of 1391 3->4 calls); also k4-check, k4-check2 validation runs", data_location="none", env=ENV,
         hardware="unknown"),
    dict(cohort_id="C07_k4withdraw_dev", paper_location="IX intro (1,417 trios: 53.3 / 63.5 / 59.6)",
         status="RAW LOST; only doc summaries", script="scripts/chain4_branch.py --withdraw 0.75,0.5,0.3; "
         "scripts/k_withdraw.py", code_commit="550ba73 or later", command="chain4_branch.py --withdraw 0.75,0.5,0.3 "
         "--seed {1001-1003}", geometry=TEN, scale="1.0", masses="20-100", goals=GOALS, placements="3 reps",
         seeds="1001-1003", decision_schedule="pair from 0; robot 3 at 8 s; robot 4 at 20 s",
         arms="k3,k3null,k4,k4w75,k4w50,k4w30", terminal="as C01", horizon_s="80", planner="as C04",
         helper_start="as C01", travel_rule="withdrawal: robot 4 walks out; released 1.5 m beyond radius or 8 s",
         eligibility="trio not ended by t2", repeats="1", starts="1800", eligible="1417",
         rejected="confirmation on 8301-8302 never run (finding 2 failed)", data_location="none", env=ENV,
         hardware="unknown"),
    dict(cohort_id="C08_k4p_s10", paper_location="Table VI 'Original size'; abstract +8.8 / -7.2; IX-A force, "
         "242/1,057 placements, 4.9% vs 12.1%", status="RAW LOST; doc summary docs/why_questions.md 3B",
         script="scripts/chain4_branch.py --place 1", code_commit="141f988 (penalty + placement branch)",
         command="slurm/submit_penalty_place.sh place  (chain4_branch.py --place 1 --masses 20,60,100 --seed S "
         "--scale 1.0 --film-max 4 --prefix k4p-s10-sS)", geometry=TEN, scale="1.0", masses="20,60,100",
         goals=GOALS, placements="3 reps", seeds="1001,1002,1003,8401,8402 (pooled dev+test in Table VI)",
         decision_schedule="pair from 0; robot 3 at 8 s; robot 4 at 20 s", arms="k2,k3,k3null,k4,k4p",
         terminal="as C01", horizon_s="80", planner="as C04", helper_start="k4: as C01; k4p: placed at its assigned "
         "stance if clear (>=2 cm object, >=5 cm robots), else walks in", travel_rule="as C01",
         eligibility="'success after the branch' (exact eligibility for the table unknown)", repeats="1",
         starts="1800", eligible="1,057 robot-4 joins", rejected="none recorded", data_location="none", env=ENV,
         hardware=HW_L40S),
    dict(cohort_id="C09_k4p_s15", paper_location="Table VI '1.5x size'; IX intro 29/53/46",
         status="RAW LOST; doc summary", script="scripts/chain4_branch.py --place 1 --scale 1.5",
         code_commit="141f988", command="as C08 with --scale 1.5 --prefix k4p-s15-sS", geometry=TEN + " (x1.5 "
         "horizontal; cylinder length only; sphere radius)", scale="1.5", masses="20,60,100", goals=GOALS,
         placements="3 reps", seeds="1001,1002,1003,8401,8402", decision_schedule="as C08", arms="as C08",
         terminal="as C01", horizon_s="80", planner="as C04; contact separation recomputed (scaled_sep)",
         helper_start="as C08", travel_rule="as C01", eligibility="as C08", repeats="1", starts="1800",
         eligible="1,425 robot-4 joins", rejected="none recorded", data_location="none", env=ENV, hardware=HW_L40S),
    dict(cohort_id="C10_readme_team_size", paper_location="README team-size table (55.1/65.1/57.7; 26.6/51.7/45.7) "
         "and figure team_size_2_3_4_*", status="RAW LOST; DIFFERENT cohort from Table VI",
         script="scripts/paper_media.py team_graph", code_commit="unknown",
         command="team_graph over logs/evals/k4c-s{1001..1003,8401,8402}{a,b} (original) and k4s15-s* (x1.5)",
         geometry=TEN, scale="1.0 / 1.5", masses="20,40,60,80,100 (original); x1.5 masses per k4s15 runs",
         goals=GOALS, placements="3 reps", seeds="1001-1003, 8401-8402", decision_schedule="as C04",
         arms="k2, k3 (robot 3 at 8 s), k4", terminal="as C01", horizon_s="80", planner="as C04",
         helper_start="as C01", travel_rule="as C01", eligibility="none: success over ALL rows of each arm",
         repeats="1", starts="3000 (original)", eligible="n/a", rejected="", data_location="none", env=ENV,
         hardware="unknown"),
    dict(cohort_id="C11_latehelp_1to2", paper_location="VIII-E solo-to-pair +9.0 [6.7, 11.5]",
         status="RAW LOST (logs/evals/lh-*); doc summary docs/late_help.md", script="scripts/branch_help.py; "
         "scripts/dispatch_learn.py", code_commit="3c5a693 / 5e0adf7 era", command="see docs/late_help.md table",
         geometry=TEN, scale="1.0", masses="20-120", goals=GOALS, placements="3 reps", seeds="1001-1003; 7100",
         decision_schedule="help at 8 s (probe 8 / 15 s)", arms="solo vs solo+helper", terminal="as C01",
         horizon_s="80", planner="learned solo pusher", helper_start="unknown", travel_rule="unknown",
         eligibility="over all starts", repeats="1", starts="unknown", eligible="", rejected="",
         data_location="none", env=ENV, hardware="unknown"),
    dict(cohort_id="C12_learned_teams", paper_location="Table IV (pair vs trio from start, 360 tasks/row)",
         status="partly committed (evals/trio-*-dev7100, team-*); not re-verified in step 01",
         script="scripts/eval_coop2.py / methods.py", code_commit="acf47f2 (trio evals)", command="see docs/marl_teams.md",
         geometry=TEN, scale="1.0", masses="20-60 / 80-120", goals=GOALS, placements="3 reps x seed 7100",
         seeds="7100", decision_schedule="team fixed from t=0 (no decision)", arms="MAPPO/IPPO pair vs trio",
         terminal="as C01", horizon_s="80", planner="learned MARL (no contact planner)", helper_start="all start "
         "together", travel_rule="n/a", eligibility="all starts", repeats="1", starts="360 per row", eligible="n/a",
         rejected="", data_location="evals/trio-*-dev7100", env=ENV, hardware="unknown"),
    dict(cohort_id="C13_penalty_bench", paper_location="Table III; IX-C 80 vs 140 s", status="committed; not "
         "re-verified in step 01 (outside the IROS question; candidate for cutting)", script="scripts/contact_test.py",
         code_commit="141f988 era", command="slurm/submit_penalty_place.sh bench / bench140", geometry=TEN,
         scale="1.0", masses="20,40,60,80", goals=GOALS, placements="3 reps", seeds="7100",
         decision_schedule="pair from 0, no recruitment", arms="A (original), B2 (penalty) x 2 runs",
         terminal="as C01", horizon_s="80 / 140", planner="pair planner A / B2", helper_start="n/a",
         travel_rule="n/a", eligibility="all starts", repeats="2 runs per arm", starts="480 per run",
         eligible="n/a", rejected="", data_location="evals/olp-*, evals/olp140-*", env=ENV, hardware=HW_L40S),
]


def main() -> int:
    out = ROOT / "iros27/outputs/p01/cohort_manifest.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    keys = list(COHORTS[0])
    for c in COHORTS:
        assert list(c) == keys, c["cohort_id"]
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(COHORTS)
    print(f"{len(COHORTS)} cohorts -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
