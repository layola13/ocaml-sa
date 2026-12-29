#!/usr/bin/env python3
"""Audit: the backend-exit capability contract, whole census.

The per-exit contract audits each say whether that exit is
capability-gated. This audit pins the gate itself in one
place, so a host implementing the exits (sunny's JS host,
xiaohuoche's WASM host) and a backend author (bear) know
exactly which exits a given build may call and how that was
decided:

- exactly six named capabilities, one bit each, in table
  order: signals 1, sigmask 2, itimer 4, ioctl 8, pty_fd 16,
  term_restore 32. The table in bin/main.ml is the only
  definition; stdlib/unix.ml's have_* helpers test the same
  bits by number, and Sys.signal tests bit 1 directly, so a
  renumbering that misses a reader silently gates the wrong
  family;
- five are on by default -- signals, sigmask, ioctl, pty_fd,
  term_restore -- and itimer alone is off, refusing by name,
  because its exits landed under the pin unwired and
  unverified. A default build therefore calls the other five
  families' exits unconditionally once the OCaml side asks,
  and the host must supply them or meet the exit-99 stub the
  capability comment warns about;
- selection replaces, never adds: OCAML_SA_EXITS set to a
  list is the whole list (empty string, all six off), and
  --exits likewise overwrites exits_enabled whole. Naming
  one capability to turn it on turns the other five off.
  An unknown name in either spelling is a loud exit 2 with
  the known list, never a silent drop -- a typo must not
  look like a backend that never landed the exit. --exits
  with no argument is also exit 2;
- the mask is baked at compile time, not negotiated with
  the host at run time: ocaml_sa_exits_mask compiles to an
  immediate integer, so the OCaml side's checks answer from
  the build's selection and no host import can widen or
  narrow them after the fact. A host that cannot do a
  default-on family cannot decline it per instance; the
  program must be recompiled with the capability off, and
  then the OCaml side refuses by name before calling;
- off means two different mechanisms by family. sigmask and
  itimer are stripped in the runtime text itself
  (runtime_for_exits removes the extern declarations and
  rewrites the calls to r = -38, negated ENOSYS), so the
  emitted program does not even import them. The other four
  stay declared and are gated on the OCaml side, which
  checks the mask before any call: Sys.signal with bit 1
  clear raises Failure naming the missing exit rather than
  recording a handler that would never run, and
  Signal_ignore/Signal_default only dispose when bit 1 is
  set, so an off build keeps the old recorded-disposition
  behaviour exactly.

Pinned, 2026-12-29:
- the six-entry table, bits 1..32 in order, one definition;
- default five on, itimer off, in that list order;
- env and --exits both replace whole, empty means all off,
  unknown name exit 2 in both, --exits needs its argument;
- ocaml_sa_exits_mask an immediate, unix.ml have_* bits and
  Sys.signal bit 1 matching the table;
- sigmask/itimer stripped to -38 in the runtime text, the
  other four gated OCaml-side with refusal by name;
- usage string naming all six capabilities;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/capability_contract_audit.py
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

CAPS = [("signals", 1), ("sigmask", 2), ("itimer", 4),
        ("ioctl", 8), ("pty_fd", 16), ("term_restore", 32)]

table = re.search(r"let exit_capabilities =\n(.*?)\n\n", main_ml, re.S)
pairs = re.findall(r'\("([a-z_]+)", (\d+)\)',
                   table.group(1)) if table else []
check("six capabilities, bits 1..32 in table order",
      [(n, int(b)) for n, b in pairs] == CAPS,
      "table %r" % (pairs,))
check("table defined exactly once",
      main_ml.count("let exit_capabilities =") == 1)

check("default five on, itimer off",
      '[ "signals"; "sigmask"; "ioctl"; "pty_fd"; "term_restore" ]'
      in main_ml
      and "capability stays off and keeps refusing by name"
      in main_ml)

check("env selection replaces whole, empty means all off",
      'match Sys.getenv_opt "OCAML_SA_EXITS" with' in main_ml
      and 'List.filter (fun x -> x <> "") '
          '(String.split_on_char \',\' v)' in main_ml)
check("unknown env name is a loud exit 2",
      main_ml.count('"ocaml-sa: unknown backend exit %s '
                    '(known: %s)\\n"') == 2)
check("--exits overwrites exits_enabled whole",
      "exits_enabled := names" in main_ml
      and "a typo that silently" in main_ml)
check("--exits with no argument is exit 2",
      '"--cmi-dir" | "--exits") as opt' in main_ml
      and '"ocaml-sa: option %s needs an argument\\n" opt'
      in main_ml)
check("usage string names all six capabilities",
      "[--exits signals,sigmask,itimer,ioctl,pty_fd,"
      "term_restore]" in main_ml)

check("mask folds the table bits with lor",
      "List.fold_left\n    (fun m (n, b) -> if has_exit n "
      "then m lor b else m)\n    0 exit_capabilities" in main_ml)
check("ocaml_sa_exits_mask is a compile-time immediate",
      '("ocaml_sa_exits_mask", one (fun f _ _ _ ->\n'
      '         imm_reg f (Int64.of_int (exits_mask ()))))'
      in main_ml
      and 'external exits_mask : unit -> int '
          '= "ocaml_sa_exits_mask"' in main_ml
      and 'external exits_mask : unit -> int '
          '= "ocaml_sa_exits_mask"' in unix_ml)

have = re.findall(r"let have_([a-z_]+) \(\) = exits_mask \(\) "
                  r"land (\d+) <> 0", unix_ml)
check("unix.ml have_* bits match the table",
      [(n, int(b)) for n, b in have] == CAPS,
      "have %r" % (have,))

check("Sys.signal refuses by name with bit 1 clear",
      "if exits_mask () land 1 = 0 then" in main_ml
      and "refusing rather than recording a handler that "
          "would never run" in main_ml
      and "if exits_mask () land 1 <> 0 then begin" in main_ml)

check("sigmask off strips decls, calls answer -38",
      'if not (has_exit "sigmask") then begin' in main_ml
      and 'sub "r = call @sa_sigprocmask(how, mask, &out)" '
          '"r = -38";' in main_ml
      and 'sub "r = call @sa_sigpending(&out)" "r = -38"'
      in main_ml)
check("itimer off strips decls, calls answer -38",
      'if not (has_exit "itimer") then begin' in main_ml
      and 'sub "r = call @sa_setitimer(which, iv, v, &out, '
          '&o2)" "r = -38";' in main_ml
      and 'sub "r = call @sa_getitimer(which, &out, &o2)" '
          '"r = -38"' in main_ml)
check("only sigmask/itimer stripped in the runtime text",
      main_ml.count('if not (has_exit "') == 2,
      "count %d" % main_ml.count('if not (has_exit "'))

check("README scripts index lists this audit",
      "- scripts/capability_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/capability_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
