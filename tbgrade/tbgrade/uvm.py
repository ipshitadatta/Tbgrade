"""UVM / UVMF adapter for TBGrade (stdlib only, Python 3.6 safe).

Any UVM project can be graded if you give it: a DUT file to mutate, a compile command and a list of test commands.
A test KILLS a mutant if its log shows UVM_ERROR/UVM_FATAL > 0, an extra fail pattern, a non-zero exit, a timeout,
or a missing UVM report summary (crash/hang). The unmutated design must pass every test first (baseline check),
otherwise the matrix would be meaningless.
"""
import collections
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import time

from tbgrade.mutate import generate

SUMMARY = re.compile(r"UVM Report Summary|Report counts by severity", re.I)
SEV = re.compile(r"UVM_(ERROR|FATAL)\s*:\s*(\d+)")
DEFAULT_IGNORE = ("work", "work_uvm", "*.wlf", "transcript", "*.log", "__pycache__", "*.pyc", ".git", "qrun.out", "vsim.dbg")


def load_cfg(path):
    cfg = json.load(open(path))
    cfg["project_dir"] = os.path.abspath(os.path.expanduser(cfg["project_dir"]))
    cfg.setdefault("timeout", 300)
    cfg.setdefault("fail_patterns", [])
    cfg.setdefault("copy_ignore", [])
    cfg.setdefault("compile_timeout", 600)
    cfg.setdefault("seed", 1)
    cfg.setdefault("work", os.path.join("work_uvm", cfg["name"]))
    return cfg


def sh(cmd, cwd, timeout):
    """Run a shell command, return (returncode or None on timeout, combined output)."""
    p = subprocess.Popen(cmd, shell=True, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         universal_newlines=True, start_new_session=True)
    try:
        out, _ = p.communicate(timeout=timeout)
        return p.returncode, out
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except OSError:
            pass
        out, _ = p.communicate()
        return None, out


def judge_log(rc, out, extra_patterns=()):
    """Return (failed, reason). failed=True means the testbench DETECTED something wrong."""
    if rc is None:
        return True, "timeout"
    errs = sum(int(n) for _, n in SEV.findall(out))
    if errs:
        return True, "uvm_errors=%d" % errs
    for pat in extra_patterns:
        if re.search(pat, out):
            return True, "pattern:" + pat
    if rc != 0:
        return True, "exit=%d" % rc
    if not SUMMARY.search(out):
        return True, "no_uvm_summary"
    return False, "pass"


def copy_project(cfg, dst):
    shutil.rmtree(dst, ignore_errors=True)
    ign = shutil.ignore_patterns(*(DEFAULT_IGNORE + tuple(cfg["copy_ignore"])))
    shutil.copytree(cfg["project_dir"], dst, ignore=ign, symlinks=True)


def compile_ok(cfg, d):
    rc, out = sh(cfg["compile_cmd"], d, cfg["compile_timeout"])
    bad = rc != 0 or re.search(r"Errors:\s*[1-9]|\*\* Error", out) is not None
    return (not bad), out


def run_tests(cfg, d):
    """Returns {test_name: (failed, reason)}."""
    res = {}
    for t in cfg["tests"]:
        rc, out = sh(t["cmd"], d, cfg["timeout"])
        res[t["name"]] = judge_log(rc, out, cfg["fail_patterns"])
    return res


def baseline(cfg):
    """Unmutated design: compile + all tests must pass. Returns (ok, lines)."""
    d = os.path.join(cfg["work"], "baseline")
    os.makedirs(cfg["work"], exist_ok=True)
    copy_project(cfg, d)
    ok, out = compile_ok(cfg, d)
    if not ok:
        return False, ["baseline compile FAILED:", out[-1500:]]
    res = run_tests(cfg, d)
    lines, good = [], True
    for n, (failed, why) in res.items():
        lines.append("  %-30s %s" % (n, "FAIL (" + why + ")" if failed else "pass"))
        good = good and not failed
    return good, lines


def mutants(cfg):
    src = open(os.path.join(cfg["project_dir"], cfg["mutate_file"])).read()
    return generate(src, seed=cfg["seed"], max_n=cfg.get("max_mutants"), extended=cfg.get("extended_ops", True))


def grade_one(cfg, m):
    res = {"id": m.id, "line": m.line, "op": m.op, "desc": m.desc()}
    d = os.path.join(cfg["work"], "tmp_m%03d" % m.id)
    copy_project(cfg, d)
    try:
        open(os.path.join(d, cfg["mutate_file"]), "w").write(m.text)
        ok, _ = compile_ok(cfg, d)
        if not ok:
            res["status"] = "stillborn"
            return res
        res["status"] = "ok"
        tr = run_tests(cfg, d)
        res["kills"] = [n for n, (failed, why) in tr.items() if failed]
        res["why"] = dict((n, why) for n, (failed, why) in tr.items() if failed)
        return res
    finally:
        shutil.rmtree(d, ignore_errors=True)


def grade(cfg, shard=(0, 1), budget=0, jobs=1, log=print):
    from concurrent.futures import ThreadPoolExecutor
    rdir = os.path.join(cfg["work"], "res")
    os.makedirs(rdir, exist_ok=True)
    t0 = time.time()
    todo = [m for m in mutants(cfg) if m.id % shard[1] == shard[0]
            and not os.path.exists(os.path.join(rdir, "m%03d.json" % m.id))]

    def work(m):
        if budget and time.time() - t0 > budget:
            return None
        r = grade_one(cfg, m)
        json.dump(r, open(os.path.join(rdir, "m%03d.json" % m.id), "w"))
        log("m%03d %-9s %s" % (m.id, r["status"], r["desc"][:70]))
        return r
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as ex:
        out = list(ex.map(work, todo))
    if any(o is None for o in out):
        log("budget reached; rerun to resume")


def report(cfg):
    rs = [json.load(open(p)) for p in sorted(glob.glob(os.path.join(cfg["work"], "res", "m*.json")))]
    valid = [r for r in rs if r["status"] == "ok"]
    killed = [r for r in valid if r["kills"]]
    surv = [r for r in valid if not r["kills"]]
    out = {"total": len(rs), "stillborn": len(rs) - len(valid), "valid": len(valid), "killed": len(killed),
           "score": round(100.0 * len(killed) / len(valid), 1) if valid else 0.0}
    names = [t["name"] for t in cfg["tests"]]
    per = {}
    for n in names:
        mine = set(r["id"] for r in killed if n in r["kills"])
        others = set(r["id"] for r in killed if any(k != n for k in r["kills"]))
        per[n] = {"kills": len(mine), "unique": len(mine - others)}
    out["per_test"] = per
    out["tests_with_no_unique_kill"] = [n for n in names if per[n]["unique"] == 0]
    by_op = collections.defaultdict(lambda: [0, 0])
    for r in valid:
        by_op[r["op"]][1] += 1
        by_op[r["op"]][0] += 1 if r["kills"] else 0
    out["by_operator"] = dict(by_op)
    out["survivors"] = [{"id": r["id"], "desc": r["desc"]} for r in surv]
    return out
