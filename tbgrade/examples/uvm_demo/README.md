Config format for `uvm_run.py` (this demo uses a fake simulator script only to show the plumbing; it is not a UVM run).

- `project_dir`  your UVM project folder (copied once per mutant, so your files are never touched)
- `mutate_file`  the DUT RTL file to mutate, relative to project_dir
- `compile_cmd`  run inside the copy; non-zero exit or `Errors: N>0` / `** Error` = stillborn mutant
- `tests`        list of {name, cmd}; cmd runs one UVM test (e.g. `vsim -c work.tb_top +UVM_TESTNAME=my_test +ntb_random_seed=1 -do "run -all; quit -f"`)
- `timeout`      seconds per test; a hang counts as a kill
- `fail_patterns` optional extra regexes that mean "testbench detected a problem" (e.g. `SCOREBOARD MISMATCH`)
- `copy_ignore`  extra globs not to copy (big libraries, waveforms)

A test kills a mutant on: UVM_ERROR/UVM_FATAL > 0, an extra fail pattern, non-zero exit, timeout, or a missing UVM report summary.
Run order: `smoke` (baseline must pass) -> `grade` -> `report`.
