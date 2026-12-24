# RVAgent: AI verification agent for an RV32I core (cosim + coverage + triage + verified fixes)

Co-simulates your RV32I SoC core against a spec-accurate reference ISS, drives it with constrained-random and
coverage-directed programs, and uses an LLM to (a) triage mismatches into root causes and propose RTL patches,
each **verified by rebuilding the RTL and re-running**, and (b) hypothesise rare-corner bugs from the RTL text and
write directed tests. The LLM never judges pass/fail; the ISS + real RTL simulation do.

## What was measured (sandbox, Verilator 5.54, your committed `riscv_core.sv`)
* Random programs vs the ISS: **300/300 fail**. Three real RTL bugs in the committed core:
  1. `srai` executes as a logical shift (signed `>>>` inside a `?:` with an unsigned arm loses its signedness)
  2. `lb/lbu/lh/lhu` ignore the byte lane (always take the low bytes of the word)
  3. `sb/sh` write the full word (`wstrb` is always 4'hF)
* With all three fixed: **1000/1000** random programs pass (also an agreement check between ISS and fixed RTL).
  Each fix alone leaves the others failing.
* Coverage model: 470 ISA-level bins. 20 random programs 66.6%, +6 hole-directed programs 97.2%; the remaining
  14 bins (`dep:*`, register-dependency into the base pointer) have no template and are left to the agent.
* Hidden-bug benchmark (15 mutants of the fixed core, 400-program cap), programs until first mismatch
  (`results/bench.json`): random found 12/15 (first hit within 7 programs for all 12); directed found 14/15.
  `addi_ovf`: random none, directed hit only at program 377 (after the 20 warm-up and directed programs, i.e. in the random tail: luck, not a directed win), so the real directed gain is 1 bug (`lh_8000`).
  `lh_8000`: random none, directed 21. `jalr_bit0` (needs an odd jump target): both none.
  **Honest read:** the generator is already corner-biased, so random is strong; directed helps on one corner bug.
* `jalr_bit0` is exposed by a hypothesis-style test (`auipc; addi +13; jalr`). In the sandbox that test was
  supplied by a scripted stand-in, so this shows the harness works, **not** that an LLM finds it.

## NOT yet measured
* Any real LLM result (patch quality, hypothesis hit-rate). The fix loop was run end to end only with
  `--llm scripted` (canned reference fixes): 3 iterations, 100/100 -> 0/100 failing.
  Run it with `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` to get real numbers.
* QuestaSim path (`--sim questa`) is untested. Reference model is our own ISS, not Spike.

## Run
```
python3 scripts/prep_rtl.py [~/riscv_axi4_soc/rtl]       # builds ./build (256-word slaves)
export VERILATOR_ROOT=<path to verilator pip pkg>        # or use --sim questa on grendel
python3 run.py sweep --n 200                             # cosim + failure clusters
python3 run.py fix --llm gemini --n 200                  # LLM triage + verified fix loop
python3 run.py hunt --rtl work/rtl_fixed --llm gemini    # hypothesis hunting on a fixed core
python3 run.py bench --rtl work/rtl_fixed                # mutant benchmark
python3 -m unittest discover -s tests
```
Python 3.6-safe, stdlib only.
