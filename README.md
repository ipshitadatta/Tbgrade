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
   a test only counts if it kills the mutant in simulation. Survivors that stimulus cannot fix get an LLM-mined SVA assertion, accepted only if the simulator confirms it (see below).
   The rule-based classifier (`tbgrade/classify.py`) is done; see below.

## Results (145 valid mutants of the reference design; 5 mutants did not compile)
| Test suite | QuestaSim | Verilator |
|---|---|---|
| Original directed test | 25/145 (17.2%) | 22/145 (15.2%) |
| 10 random programs + cosimulation | 109/145 (75.2%) | 106/145 (73.1%) |
| 60 random + 6 coverage-directed | 111/145 (76.6%) | 108/145 (74.5%) |

* QuestaSim kills exactly 3 more mutants than Verilator: deleted reset assignments (`pc`, `fetch_st`, `mem_op_pending`).
  They leave X in a 4-state simulator and are invisible to 2-state Verilator.
* First real hole closed: the stimulus generator never varied one instruction field, so a wrong address adder survived.
  The new `gap_jalr` directed test kills it and the fixed design still passes (checked on Verilator and QuestaSim).
* Slimming, 15 hidden bugs never seen by the slimmer: naive greedy (5 tests) 8/15, robust (27 tests) 12/15, full suite (66 tests) 13/15.

![slimming](tbgrade/docs/tbgrade_slim.png)

## Survivor classification (rule-based, stage 3a)
`python3 tbgrade/classify.py work/base/riscv_core.sv results/survivors_questa.txt <testbench and other RTL files>`
labels each of the 34 QuestaSim survivors from the RTL structure, with a confidence column (`static proof`, `rule`, or `rule + simulation`):

| Category | Count | Meaning |
|---|---|---|
| RESET_INIT | 10 | deleted reset assignment; survives unless the register is read before it is first written |
| HANDSHAKE | 8 | AXI handshake mutation the slave model tolerates; needs an SVA protocol checker |
| UNREACHABLE | 5 | inside a default arm that legal programs never reach |
| REDUNDANT_CLEAR | 4 | signal is cleared on another path too (equivalent candidate) |
| DEAD_SIGNAL | 3 | assigned but never read in the RTL or testbench: provably unobservable |
| HOUSEKEEPING | 2 | FSM idle return that the next operation re-sets |
| OVERRIDDEN | 1 | default value that case arms overwrite |
| STIMULUS_GAP | 1 | a real hole: `jalr` with a non-zero offset (closed by `gap_jalr`) |

Only 1 of 34 survivors was a real stimulus hole. The labels come from static rules, not equivalence proofs, except
DEAD_SIGNAL. Anything the rules cannot place is sent to the LLM step (none this time).

## Assertion mining (stage 3b)
Survivors that stimulus cannot fix (for example AXI handshake mutations) need an assertion, not a new test.
`python3 mine_run.py --cats HANDSHAKE` asks an LLM (Gemini or Anthropic key required) for one SVA per surviving mutant.
The simulator decides: an assertion is accepted only if it compiles, **never fires on the original design** across all tests,
and **fires on the mutant**. Rejected attempts (compile error, false alarm, silent on the mutant) are fed back, up to 5 tries.
Accepted assertions are written to `results/mined_assertions.sv`.

Result (QuestaSim, Gemini 3.5 Flash-Lite, up to 5 tries each): **8 of 8** handshake survivors got an accepted assertion
(5 on the first try; the rest after a compile error or a false alarm on the original, which the simulator rejected).
Measured with `final_score.py` on QuestaSim (survivors re-graded with the current 69 tests, then mined assertions merged):
**111 / 145 (76.6%) -> 120 / 145 (82.8%)** = +1 from the new `gap_jalr` directed test, +8 from mined assertions. 25 mutants remain alive
(reset-init 10, unreachable default arms 5, redundant clears 4, dead signals 3, housekeeping 2, overridden 1); these are classified by rules, not formally proven equivalent.
Caveats: "accepted" means it held on the original across the 69 tests, not that it is proven for every legal run; and the 8
assertions are mostly one pattern ("after a handshake the valid/ready signal drops next cycle"), not 8 independent ideas.
Questa did not apply `bind` in this setup, so the runner instantiates the checker inside `riscv_core` (works on both simulators).
`check_harness.py` proves the runner on known assertions: 0 firings on the original, 4735 on the mutant.

## UVM / UVMF projects (stage 4 adapter)
`uvm_run.py` grades any UVM testbench: give it a config (DUT file to mutate, compile command, one command per test).
Each mutant is built in a private copy of your project; a test kills it on UVM_ERROR/UVM_FATAL > 0, an extra fail pattern,
a non-zero exit, a timeout, or a missing UVM report summary. The unmutated design must pass every test first (`smoke`).
```
python3 uvm_run.py smoke  my_project.json
python3 uvm_run.py grade  my_project.json --jobs 4
python3 uvm_run.py report my_project.json      # score, unique kills per test, redundant tests, survivors
```
Extended mutation operators for combinational / blocking-assignment RTL are on by default here (`"extended_ops": false` to turn off):
AOR after concatenations, UNA (drop `~`), IDX (bit-select), SZC (sized constants), DELB (delete a blocking assignment).
The default RV32I flow does not use them, so its 150-mutant list and published numbers are unchanged (checked byte for byte).

First real UVM run (4-bit ALU, my own UVM 1.1d testbench, QuestaSim): **28/34 mutants killed (82.4%)** by 3 random seeds.
Survivors: 5 equivalent mutants (initial values overwritten later, a redundant `default` arm) and **1 real hole** - the
sequence constraint `opcode inside {0..5}` meant illegal opcodes 6/7 were never driven. A new `illegal` test kills it:
**29/34 (85.3%), i.e. every non-equivalent mutant** (equivalence judged by reading the RTL, not proven).
Also found: the `randc` opcode never cycled because a new item was created per transaction, so a 20-item run could skip an
opcode (seed 3 skipped OR). A deterministic `sweep` test fixes that; `sweep`+`illegal` kill the same 29 as all five tests.
Small DUT, so read it as a first end-to-end UVM run, not a benchmark.

Second UVM run (AXI4 slave VIP, my own UVM 1.1d testbench with SVA, QuestaSim, 100 sampled mutants: 27 stillborn, 73 valid):

| Step | Killed | Score |
|---|---|---|
| Original testbench (2 seeds) | 41/73 | 56.2% |
| + RLAST and B-after-WLAST SVA | 49/73 | 67.1% |
| + RID/BID match SVA | 50/73 | 68.5% |
| + 8-beat bursts (`long`) and delayed `bready` (`bp`) tests | **53/73** | **72.6%** |

What it found:
- **A real RTL bug.** `rlast <= (rd_len == 0)` used the pre-decrement length, so with `rready` held high RLAST was never asserted
  on the last beat of a multi-beat read. The new RLAST assertion fired on the unmutated design. Fixed in the RTL.
- **Two testbench holes.** Bursts were capped at 4 beats, so a mutant that added 5 to the burst address went unseen
  (the `long` test kills it, 2 unique kills). `bready` was never delayed, so `bvalid || bready` went unseen (the `bp` test kills it).
- The 20 survivors are reset-value constants (13), ready/last constants that do not change behaviour (4) and equivalent
  mutants (3: unreachable default arms, a reset assignment rescued by a default, `rresp` never changing).
  Judged by reading, not proven.

## Run it
Python 3.6+, standard library only. QuestaSim or Verilator.
```
cd tbgrade
bash scripts/setup.sh questa        # or verilator; must print SMOKE OK
bash scripts/launch.sh questa       # background; progress: ls work/res | wc -l  (done at 150)
export PYTHONPATH=$PWD/../rvagent:$PWD
python3 run.py report
```
Final score after all stages (re-grades the survivors with the current tests, merges mined assertions): `python3 final_score.py`.
Cross-validated slimming: `python3 slim_run.py`. Hidden-bug evaluation: `python3 heldout_run.py`.

## Status
Stages 1 and 2 done and measured. Stage 3 done and measured on QuestaSim: rule-based survivor classification, `gap_jalr` stimulus repair, and LLM assertion mining (Gemini 3.5 Flash-Lite, 8 of 8 handshake survivors accepted); final score 120/145 (82.8%) via `final_score.py`. Stage 4: the UVM/UVMF adapter is built and its plumbing is tested with a fake simulator; it has run end to end on a real UVM testbench (4-bit ALU, see above). It has also run on an AXI4 slave VIP (53/73, 72.6%, one real RTL bug found). Remaining: equivalence checking of the surviving mutants, and more UVM targets.
