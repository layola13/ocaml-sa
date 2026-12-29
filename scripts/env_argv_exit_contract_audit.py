#!/usr/bin/env python3
"""Audit: the env/argv/exit contract at program start and end.

serve startup, ococ config lookup and every --version run ride
these exits. This audit pins the frontend half so a host
implementing them (sunny's JS host, xiaohuoche's WASM host)
knows the exact shapes:

- nine exits, NO capability gate: sa_env_get, sa_env_set_var,
  sa_env_remove_var, sa_env_current_dir, sa_env_current_exe,
  sa_env_set_current_dir, sys_argc, sys_argv, sys_exit.
  None is stripped and no OCAML_SA_EXITS name selects them,
  so every host must supply all nine imports unconditionally;
- sa_env_get(name ptr, nlen u64) -> i64 descriptor or null:
  name goes in by pointer+length with NO NUL (a tag-252
  string's bytes), null means unset (Sys.getenv raises
  Not_found, getenv_opt answers None), a set-but-empty value
  is a real descriptor with length 0 at +0 and bytes at +16.
  Known silent corner, stated not hidden: a full host arena
  also answers null, indistinguishable from unset here;
- the GC/stack startup knobs read through the same exit once
  at startup (ocaml_gc_env): missing answers -1, empty or
  non-decimal or over 2^40 dies loudly via sys_exit(2) with
  the variable named -- a typo'd heap size never silently
  becomes the default;
- Sys.argv is built from sys_argc/sys_argv one C string at a
  time (the JSON family swallows empty arguments, probed):
  negative argc clamps to 0, each sys_argv(i) must answer a
  NUL-terminated string (raw_cstr scans for the NUL, no
  length), empty arguments survive. A host answering a null
  or unterminated argv string crashes the scan -- totality
  is a hard host requirement;
- current_dir/current_exe answer the same descriptor shape;
  null becomes the empty string, which the OCaml side reads
  as failure where empty is impossible. set_current_dir
  takes ptr+len, answers a status, writes no errno;
- Unix.environment does NOT read the host table: the initial
  list comes from /proc/self/environ read once (split on
  NUL, first '=' splits, empty name dropped), putenv updates
  the list in place (glibc order) AND calls sa_env_set_var
  because Sys.getenv reads the host table -- the two must
  not disagree. putenv validates name/value (empty name, '='
  or NUL in name, NUL in value -> EINVAL 22) before either
  moves; unsetenv_stub quietly ignores invalid names. A host
  without /proc/self/environ gets an empty Unix.environment
  while Sys.getenv still works -- the split is visible;
- exit: Stdlib.exit runs do_at_exit (flush_all base, each
  handler once, handler registered during the pass waits)
  then raw_exit -> ocaml_thr_exit_process -> sys_exit(code
  i32), which must end the WHOLE process from any thread
  (exit_group semantics, bear fc548aa) and never return:
  granting the GIL first would let a survivor run between
  at_exit and exit, which stock never allows. Fatal
  frontend errors (bad GC env, capability typo) sys_exit(2)
  directly, no at_exit.

Pinned, 2026-12-29:
- the nine extern declarations, each exactly once;
- no env/argv/exit capability in exit_capabilities;
- getenv/getenv_opt emit shapes, ocaml_getenv body;
- ocaml_gc_env loud-death shape, raw_argv/raw_cstr bodies;
- unix.ml environ/putenv/unsetenv shapes;
- exit/at_exit chain and thr_exit_process body;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/env_argv_exit_contract_audit.py
"""

import os
import re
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


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


main_ml = read_text("bin/main.ml")
unix_ml = read_text("stdlib/unix.ml")
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

for decl in (
        "@extern sa_env_get(&name: ptr, nlen: u64) -> i64",
        "@extern sa_env_set_var(&name: ptr, nlen: u64, "
        "&val: ptr, vlen: u64) -> i64",
        "@extern sa_env_remove_var(&name: ptr, nlen: u64) -> i64",
        "@extern sa_env_current_dir() -> i64",
        "@extern sa_env_current_exe() -> i64",
        "@extern sa_env_set_current_dir(&path: ptr, plen: u64) -> i64",
        "@extern sys_argc() -> i64",
        "@extern sys_argv(i: i64) -> i64",
        "@extern sys_exit(code: i32) -> void"):
    check("extern declared once, never stripped: "
          + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("no env/argv/exit capability gate exists",
      '("env"' not in main_ml and '("argv"' not in main_ml
      and '[ ("signals", 1); ("sigmask", 2); ("itimer", 4);'
          ' ("ioctl", 8);' in main_ml)


def body_of(name):
    m = re.search(r"\n@%s\(.*?(?=\n@|\Z)" % name, main_ml, re.S)
    return m.group(0) if m else ""


getenv = body_of("ocaml_getenv")
check("getenv: name ptr+len no NUL, null is 0, desc len+0 bytes+16",
      "d = call @sa_env_get(&name, n)" in getenv
      and "missing = eq d, 0" in getenv
      and "len = load d+0" in getenv
      and "src = add d, 16" in getenv)
check("Sys.getenv raises Not_found on null, getenv_opt None/Some",
      'raise_builtin f "Not_found" []' in main_ml
      and 'fresh_label f "ENVNONE"' in main_ml
      and 'fresh_label f "ENVSOME"' in main_ml)

gcenv = body_of("ocaml_gc_env")
check("gc env: missing -1, empty/non-decimal/over-2^40 loud death",
      "missing = eq d, 0" in gcenv
      and "return -1" in gcenv
      and "empty = eq len, 0" in gcenv
      and "huge = sgt v, 1099511627776" in gcenv)

argv = body_of("ocaml_raw_argv")
check("raw_argv: negative argc clamps 0, one C string at a time",
      "n = call @sys_argc()" in argv
      and "neg = slt n, 0" in argv
      and "p = call @sys_argv(i)" in argv
      and "s = call @ocaml_raw_cstr(p)" in argv)
cstr = body_of("ocaml_raw_cstr")
check("raw_cstr scans for NUL, no length, host totality required",
      "b = load q+0 as u8" in cstr
      and "more = ne b, 0" in cstr)

desc = body_of("ocaml_raw_desc")
check("descriptor null becomes empty string, len+0 bytes+16",
      "missing = eq d, 0" in desc
      and "len = load d+0" in desc
      and "src = add d, 16" in desc)
check("getcwd/exe ride current_dir/current_exe descriptors",
      "d = call @sa_env_current_dir()" in body_of("ocaml_raw_getcwd")
      and "d = call @sa_env_current_exe()" in body_of("ocaml_raw_exe"))
check("chdir ptr+len status, no errno written",
      "st = call @sa_env_set_current_dir(&path, n)"
      in body_of("ocaml_raw_chdir"))
check("env set/unset ptr+len pass-through",
      "st = call @sa_env_set_var(&name, n, &val, m)"
      in body_of("ocaml_u_env_set")
      and "st = call @sa_env_remove_var(&name, n)"
      in body_of("ocaml_u_env_unset"))

check("Unix.environment initial list from /proc/self/environ once",
      'read_whole_opt "/proc/self/environ"' in unix_ml
      and "String.split_on_char '\\000' s" in unix_ml
      and "Some i when i > 0" in unix_ml)
check("putenv validates EINVAL 22, updates list and host table",
      'then fail 22 "putenv" name' in unix_ml
      and "ignore (u_env_set name value)" in unix_ml
      and "environ := !environ @ [ (name, value) ]" in unix_ml)
check("unsetenv_stub quiet on invalid, moves list and table",
      "ignore (u_env_unset name)" in unix_ml
      and "environ := List.filter (fun (k, _) -> k <> name) !environ"
      in unix_ml)

check("exit runs do_at_exit then raw_exit, chain base flush_all",
      "let exit_function = ref flush_all" in main_ml
      and "let exit code =\n  do_at_exit ();\n  raw_exit code"
      in main_ml)
check("raw_exit primitive is thr_exit_process",
      'emit f "call @ocaml_thr_exit_process(%s)" (untag f c)'
      in main_ml)
texit = body_of("ocaml_thr_exit_process")
check("thr_exit_process is bare sys_exit, no GIL grant first",
      "call @sys_exit(code)" in texit
      and "grant" not in texit and "release" not in texit)
check("fatal frontend errors sys_exit(2) directly",
      main_ml.count("call @sys_exit(2)") >= 3)

check("README scripts index lists this audit",
      "- scripts/env_argv_exit_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/env_argv_exit_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
