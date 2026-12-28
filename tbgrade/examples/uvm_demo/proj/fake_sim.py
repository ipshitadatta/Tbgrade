"""PLUMBING DEMO ONLY - not a simulator. 'compile' checks the DUT is well formed; 'run TEST' prints a UVM-style
report summary with an error if the DUT no longer contains what that test 'checks'."""
import re, sys
src = open("dut.sv").read()
if sys.argv[1] == "compile":
    ok = src.count("(") == src.count(")") and "endmodule" in src and "always_ff" in src
    print("Errors: 0, Warnings: 0" if ok else "** Error: syntax")
    sys.exit(0 if ok else 1)
checks = {"sub_path": ["a > b", "a - b"], "add_path": ["a + b"], "cmp_only": ["a > b"], "smoke": ["always_ff"]}
errs = sum(1 for s in checks[sys.argv[2]] if s not in src)
print("UVM_INFO @ 0: reporter [RNTST] Running test %s..." % sys.argv[2])
print("--- UVM Report Summary ---\n\n** Report counts by severity\nUVM_INFO :    3\nUVM_WARNING :    0\nUVM_ERROR :    %d\nUVM_FATAL :    0" % errs)
