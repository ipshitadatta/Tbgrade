"""Generic SystemVerilog mutation engine (line/regex based, stdlib only, Python 3.6 safe).
Operators: AOR (+/-), ROR (< <= > >= == !=), LOR (&& ||), BIT (& | ^), SHF (<< >> >>>), CON (+1 on decimal
constants), NEG (negate if-conditions), SGN (drop $signed), DEL (delete nonblocking assignment).
Mutants are syntactic: some will not compile (stillborn) or will be equivalent; the grader reports both."""
import random
import re


class Mutant(object):
    def __init__(self, mid, line, op, old, new, text):
        self.id, self.line, self.op, self.old, self.new, self.text = mid, line, op, old, new, text

    def desc(self):
        return "L%d %s: %s  ->  %s" % (self.line, self.op, self.old.strip(), self.new.strip())


SKIP_START = re.compile(r"^\s*(input|output|inout|parameter|localparam|typedef|module|endmodule|import|"
                        r"logic|wire|reg|int|bit|function|endfunction|task|endtask|for|generate|`)")
ASSIGN_NB = re.compile(r"^\s*(?:[\w']+:\s*)?[\w\.\[\]\s\+\-\*\(\)]+?<=")


def _split_comment(line):
    i = line.find("//")
    return (line[:i], line[i:]) if i >= 0 else (line, "")


def _sites(code, extended=False):
    """Yield (op, start, end, replacement) candidate edits on one code line."""
    out = []
    # AOR
    for m in re.finditer(r"(?<=[\w\)\]]) ([+-]) (?=[\w\(\$'~\{])", code):
        c = m.group(1)
        if code[m.start() - 1:m.start()] in ("+", "-"):
            continue
        out.append(("AOR", m.start(1), m.end(1), "-" if c == "+" else "+"))
    # ROR
    nb_first = ASSIGN_NB.match(code)
    first_le = code.find("<=") if nb_first else -1
    for m in re.finditer(r"(<=|>=|==|!=|<|>)", code):
        t = m.group(1)
        s = m.start()
        if code[s - 1:s] in ("<", ">", "=", "!") or code[m.end():m.end() + 1] in ("<", ">", "="):
            if not (t in ("<=", ">=", "==", "!=")):
                continue
        if t == "<=" and s == first_le:
            continue
        if t in ("<", ">") and (code[s - 1:s] in ("<", ">") or code[m.end():m.end() + 1] in ("<", ">")):
            continue
        rep = {"<": "<=", "<=": "<", ">": ">=", ">=": ">", "==": "!=", "!=": "=="}[t]
        out.append(("ROR", s, m.end(), rep))
    # LOR / BIT
    for m in re.finditer(r"(&&|\|\|)", code):
        out.append(("LOR", m.start(), m.end(), "||" if m.group(1) == "&&" else "&&"))
    for m in re.finditer(r"(?<![&|^~])([&|^])(?![&|=])", code):
        s = m.start()
        if re.match(r"\s*[\w\(\$']", code[m.end():]) and re.search(r"[\w\)\]]\s*$", code[:s]):
            rep = {"&": "|", "|": "&", "^": "|"}[m.group(1)]
            out.append(("BIT", s, m.end(), rep))
    # shifts
    for m in re.finditer(r"(<<|>>>|>>)", code):
        rep = {"<<": ">>", ">>": "<<", ">>>": ">>"}[m.group(1)]
        out.append(("SHF", m.start(), m.end(), rep))
    # constants
    for m in re.finditer(r"(?<![\w'\[:\.])(\d+)(?![\w'\]:\.])(?!\s*\{)", code):
        out.append(("CON", m.start(), m.end(), str(int(m.group(1)) + 1)))
    # negate if-condition
    m = re.search(r"\bif\s*\((.*)\)\s*(begin\b.*)?$", code)
    if m and "else" not in code[:m.start()]:
        out.append(("NEG", m.start(1), m.end(1), "!(" + m.group(1) + ")"))
    # drop $signed
    for m in re.finditer(r"\$signed\(", code):
        out.append(("SGN", m.start(), m.end(), "("))
    # delete nonblocking assignment statement
    m = re.match(r"^(\s*(?:[\w']+:\s*)?)([\w\.\[\]\s\+\-\*\(\)\$']+?<=[^;]*;)\s*$", code)
    if m and "if" not in code.split("<=")[0]:
        out.append(("DEL", m.start(2), m.end(2), "/*deleted*/ ;"))
    if extended:
        out.extend(_extended_sites(code))
    return out


def _extended_sites(code):
    """Extra operators for combinational / blocking-assignment RTL (opt-in: extended=True).
    AOR after '}' (concatenation), UNA drop unary '~', IDX single bit-select, SZC sized constant, DELB delete blocking assign."""
    out = []
    for m in re.finditer(r"(?<=\}) ([+-]) (?=[\w\(\$'~\{])", code):
        out.append(("AOR", m.start(1), m.end(1), "-" if m.group(1) == "+" else "+"))
    for m in re.finditer(r"(?<![\w\)\]~&|^])~(?=[\w\(])", code):
        out.append(("UNA", m.start(), m.end(), ""))
    for m in re.finditer(r"(?<=[\w\]])\[(\d+)\]", code):
        n = int(m.group(1))
        out.append(("IDX", m.start(1), m.end(1), str(n - 1 if n > 0 else n + 1)))
    for m in re.finditer(r"(?<![\w'])(\d+)'([bBdDhH])([0-9a-fA-F_]+)(?![\w'])", code):
        w, base, dig = m.group(1), m.group(2), m.group(3)
        if base in "bB":
            if dig[-1] not in "01":
                continue
            nd = dig[:-1] + ("1" if dig[-1] == "0" else "0")
        elif base in "dD":
            nd = str(int(dig.replace("_", "")) + 1)
        else:
            nd = dig[:-1] + "%x" % (int(dig[-1], 16) ^ 1)
        out.append(("SZC", m.start(), m.end(), "%s'%s%s" % (w, base, nd)))
    m = re.match(r"^(\s*(?:[\w']+:\s*)?)([A-Za-z_][\w\.\[\]:\s]*?\s=\s[^;]*;)\s*$", code)
    if m and not m.group(2).lstrip().startswith(("assign ", "parameter ", "localparam ")):
        out.append(("DELB", m.start(2), m.end(2), "/*deleted*/ ;"))
    return out


def generate(src, seed=1, max_n=None, start_line=None, extended=False):
    """Return a list of Mutant objects for source text `src` (deterministic given seed)."""
    lines = src.split("\n")
    # skip the module header (port list) : everything up to the first line that is exactly ');'
    body0 = 0
    for i, ln in enumerate(lines):
        if ln.strip().startswith(");"):
            body0 = i + 1
            break
    muts = []
    in_param = False
    for i in range(body0, len(lines)):
        ln = lines[i]
        code, cmt = _split_comment(ln)
        if extended:
            # skip multi-line localparam/parameter statements (their continuation lines look like assignments)
            if in_param:
                in_param = ";" not in code
                continue
            if re.match(r"^\s*(localparam|parameter)\b", code) and ";" not in code:
                in_param = True
                continue
        if not code.strip() or SKIP_START.match(code) or "==" in code and "case" in code.split("==")[0]:
            continue
        for (op, s, e, rep) in _sites(code, extended):
            new_code = code[:s] + rep + code[e:]
            new_line = new_code + cmt
            text = "\n".join(lines[:i] + [new_line] + lines[i + 1:])
            muts.append(Mutant(len(muts), i + 1, op, code[s:e], rep, text))
            muts[-1].old = code
            muts[-1].new = new_code
    rng = random.Random(seed)
    if max_n and len(muts) > max_n:
        keep = sorted(rng.sample(range(len(muts)), max_n))
        muts = [muts[k] for k in keep]
    for k, m in enumerate(muts):
        m.id = k
    return muts
