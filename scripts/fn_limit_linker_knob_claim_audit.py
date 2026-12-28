#!/usr/bin/env python3
"""Audit: the fn-limit and linker knobs are documented.

Three user-facing switches steered builds without appearing in
README's usage block: OCAML_SA_FN_LIMIT (the per-function line
budget, default 2000 -- the sci warn/refuse rule -- positive
integers only, anything else fails loudly; it exists for measuring
a program the splitter cannot yet cut, so raising it is a
measurement override, not a pass), OCAML_SA_LD (linker override,
default ld.lld when on PATH else ld, overridable back to plain
ld; the choice rides in the build stamp and frontend_cache.py
spells the same choice), and OCAML_SA_LD_THREADS (lld gets
--threads=2 by default, 0 restores lld's own default by passing
no flag, non-integer/negative values die loudly, asking for
threads with a non-lld linker dies too, and the count stays out
of the build stamp because it does not change the output). A
reader following README had no way to find any of them.

Pinned, 2026-12-28:
- bin/main.ml defaults fn_limit to 2000, accepts only positive
  integers, and fails loudly otherwise;
- scripts/split_units.py choose_linker prefers OCAML_SA_LD,
  then ld.lld on PATH, then ld, and frontend_cache.py spells
  the same choice for its hot cutoff;
- linker_args defaults lld to --threads=2, 0 passes no flag,
  bad counts and non-lld-plus-threads die loudly, and the
  count stays out of the build stamp;
- README's usage block names all three switches with those
  defaults, the measurement-only warning, and the stamp
  distinction;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/fn_limit_linker_knob_claim_audit.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


readme = read("README.md")
flat = " ".join(readme.split())
main_ml = read("bin/main.ml")
split = read("scripts/split_units.py")
cache = read("scripts/frontend_cache.py")

start = main_ml.find("let fn_limit =")
end = main_ml.find("let ", start + 10)
fn_block = main_ml[start:end] if start != -1 and end != -1 else ""
check("fn_limit defaults to 2000",
      'Sys.getenv_opt "OCAML_SA_FN_LIMIT"' in fn_block
      and "| None -> 2000" in fn_block)
check("fn_limit accepts only positive integers, loudly",
      "Some n when n > 0 -> n" in fn_block
      and "OCAML_SA_FN_LIMIT is not a line count" in fn_block)

start = split.find("def choose_linker():")
end = split.find("def linker_args", start)
choose = split[start:end] if start != -1 and end != -1 else ""
check("choose_linker prefers OCAML_SA_LD, then ld.lld, then ld",
      'os.environ.get("OCAML_SA_LD")' in choose
      and 'shutil.which("ld.lld")' in choose
      and 'or "ld"' in choose
      and choose.find('os.environ.get("OCAML_SA_LD")')
      < choose.find('shutil.which("ld.lld")'))
check("frontend_cache spells the same linker choice",
      '(os.environ.get("OCAML_SA_LD")\n                  or '
      'shutil.which("ld.lld") or "ld")' in cache)

start = split.find("def linker_args(linker):")
end = split.find("def backend_identity", start)
args = split[start:end] if start != -1 and end != -1 else ""
check("lld defaults to --threads=2, 0 passes no flag",
      'return ["--threads=2"]' in args
      and 'return ["--threads=%d" % n] if n else []' in args)
check("bad thread counts die loudly",
      "is not a thread count" in args and "if n < 0:" in args)
check("threads with a non-lld linker dies loudly",
      '"lld" not in os.path.basename(linker)' in args
      and "which takes no --threads flag" in args)
check("thread count stays out of the build stamp",
      "out of the build stamp" in " ".join(args.split()))

start = flat.find("常用环境变量")
end = flat.find("wasm 档（v2）", start)
para = flat[start:end] if start != -1 and end != -1 else ""
check("README usage env paragraph found", bool(para))
check("README names the three switches",
      "OCAML_SA_FN_LIMIT" in para and "OCAML_SA_LD（" in para
      and "OCAML_SA_LD_THREADS" in para)
check("README gives fn-limit default and loud failure",
      "默认 2000" in para and "须正整数" in para
      and "写错响亮报错" in para)
check("README warns fn-limit is measurement only",
      "只是量测覆盖" in para and "不算过 2000 规则" in para)
check("README gives linker default and override back to ld",
      "优先 ld.lld" in para and "无则 ld" in para
      and "可覆盖回 plain ld" in para)
check("README gives ld-threads default, 0, and loud failures",
      "--threads=2" in para and "=0 恢复 lld 自带默认" in para
      and "非 lld 链接器同设响亮报错" in para)
check("README distinguishes stamp treatment",
      "进 build stamp" in para and "不进 stamp" in para)

check("README scripts index lists this audit",
      "scripts/fn_limit_linker_knob_claim_audit.py" in readme)
check("ci.yml runs this audit",
      "scripts/fn_limit_linker_knob_claim_audit.py" in
      read(".github/workflows/ci.yml"))

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
