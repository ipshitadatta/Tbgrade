"""Bug-detection benchmark: programs-until-first-mismatch, random vs coverage-directed stimulus,
on mutated copies of the fixed core. Everything runs on the real RTL (Verilator or Questa)."""
import os
import json
from .gen import Gen, write_hex
from .cosim import compare
from .coverage import Coverage
from .directed import directed_programs
from .iss import ISS
from .patch import apply_patch


def first_detect(sim, programs, tmp):
    """programs: iterator of word lists. Returns 1-based index of first mismatch or None."""
    for i, p in enumerate(programs):
        write_hex(os.path.join(tmp, "p.hex"), p)
        if compare(p, sim.run(os.path.join(tmp, "p.hex"), os.path.join(tmp, "t.txt"))):
            return i + 1
    return None


def random_stream(n, base=5000, length=60):
    for s in range(n):
        yield Gen(base + s, length=length).program()


def directed_stream(n, seed, warm=20, length=60):
    cov = Coverage()
    warm_progs = []
    for s in range(warm):
        p = Gen(seed + s, length=length).program()
        warm_progs.append(p)
        cov.sample(ISS(p).run()[0])
    for p in warm_progs:
        yield p
    dprogs, _ = directed_programs(cov.holes(), seed)
    for p in dprogs:
        yield p
    for s in range(n - warm - len(dprogs)):
        yield Gen(seed + 100000 + s, length=length).program()


def run_bench(sim_factory, fixed_dir, mutants, work, cap=400, seed=5000):
    res = {}
    for name, m in mutants.items():
        d = apply_patch(fixed_dir, os.path.join(work, "rtl_mut_" + name), m["edits"])
        sim = sim_factory(d)
        sim.build()
        r = first_detect(sim, random_stream(cap, seed), work)
        dd = first_detect(sim, directed_stream(cap, seed), work)
        res[name] = {"desc": m["desc"], "hard": m["hard"], "random": r, "directed": dd}
        print("%-14s random=%-5s directed=%-5s  %s" % (name, r, dd, m["desc"]), flush=True)
    json.dump(res, open(os.path.join(work, "bench.json"), "w"), indent=1)
    return res
