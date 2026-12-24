# TBGrade

**How good is your testbench at catching bugs?** A green regression only means nothing was noticed, and coverage only says
what the stimulus touched. TBGrade grades a testbench by trying to break the design.

![mutation score](tbgrade/docs/tbgrade_score.png)

## How it works
1. **Grade.** A mutation engine injects small bugs into the RTL (operator, condition, constant, deleted statement).
   A batch runner runs every test against every mutant and builds a kill matrix. Mutation score = share of bugs caught.
2. **Slim.** Shrinking a regression to the fewest tests that kill every known mutant overfits. Robust slimming keeps every
   mutant killed by at least 3 tests plus every coverage bin, and is validated on bugs it never saw.
3. **Repair (in progress).** Survivors are classified (equivalent, unreachable, real hole). Real holes get a new directed test;
   a test only counts if it kills the mutant in simulation. LLM-proposed tests and SVA assertions are next.

## Results (145 valid mutants of the reference design; 5 mutants did not compile)
| Test suite | QuestaSim | Verilator |
|---|---|---|
| Original directed test | 25/145 (17.2%) | 22/145 (15.2%) |
| 10 random programs + cosimulation | 109/145 (75.2%) | 106/145 (73.1%) |
| 60 random + 6 coverage-directed | 111/145 (76.6%) | 108/145 (74.5%) |

* QuestaSim kills exactly 3 more mutants than Verilator: deleted reset assignments (`pc`, `fetch_st`, `mem_op_pending`).
  They leave X in a 4-state simulator and are invisible to 2-state Verilator.
* First real hole closed: the stimulus generator never varied one instruction field, so a wrong address adder survived.
  The new `gap_jalr` directed test kills it and the fixed design still passes (checked on Verilator).
* Slimming, 15 hidden bugs never seen by the slimmer: naive greedy (5 tests) 8/15, robust (27 tests) 12/15, full suite (66 tests) 13/15.

![slimming](tbgrade/docs/tbgrade_slim.png)

## Run it
Python 3.6+, standard library only. QuestaSim or Verilator.
```
cd tbgrade
bash scripts/setup.sh questa        # or verilator; must print SMOKE OK
bash scripts/launch.sh questa       # background; progress: ls work/res | wc -l  (done at 150)
export PYTHONPATH=$PWD/../rvagent:$PWD
python3 run.py report
```
Cross-validated slimming: `python3 slim_run.py`. Hidden-bug evaluation: `python3 heldout_run.py`.

## Status
Stages 1 and 2 done and measured. Stage 3 (LLM survivor classification, test and assertion proposals, UVM/UVMF adapters) is in progress; no LLM results are reported here.
