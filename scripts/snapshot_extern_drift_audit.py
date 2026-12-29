#!/usr/bin/env python3
"""Audit: snapshot @extern header vs the runtime template, exact drift.

extern_decl_audit pins the template in bin/main.ml against itself
(158 declarations, no dead ones) and snapshot_expected_surface_audit
pins the tracked snapshot emissions' shape with census floors
(163 full / 27 dce). Neither pins the two against each other, and
they have drifted in exactly one known way, which this audit makes
loud instead of letting it grow silently behind the memory gate
(regenerating the snapshot needs a frontend build):

- the full snapshot (test/snapshot/prog.sa.expected, last
  regenerated at e070f55 on 2026-12-28) still declares the seven
  dead externs that 8109e77 dropped from the template --
  sa_print_bytes, sa_io_read, sa_fs_set_permissions,
  sa_std_fs_metadata, sa_std_process_send_signal,
  sa_std_process_try_wait_raw, sa_thr_after_fork_child. Each has
  zero call sites in the snapshot itself (declaration only, plus
  one comment mention for sa_thr_after_fork_child), so a host
  reading the snapshot as its import list would supply seven
  imports no current build emits. The template is the authority;
  the snapshot is stale by exactly these seven.
- the template declares two externs the snapshot lacks:
  sa_getitimer and sa_setitimer. That direction is not drift --
  itimer is off by default and runtime_for_exits strips the pair
  from the emitted text (capability_contract_audit pins the
  stripping), so a default snapshot must not declare them.
- the 156-name intersection agrees signature for signature, and
  the DCE snapshot's 27 externs are a subset of the template with
  matching signatures, so no other drift hides in the headers.

When the snapshot is next regenerated this audit should go red on
the seven-name set; shrink the pinned set then, in the same commit
that regenerates, rather than loosening it beforehand.

Pinned, 2026-12-30:
- template 158, full snapshot 163, dce snapshot 27 declarations;
- snapshot-minus-template is exactly the seven dead names, each
  with zero call sites in the snapshot;
- template-minus-snapshot is exactly the itimer pair;
- intersection signatures identical; dce externs a signature-
  matching subset of the template;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/snapshot_extern_drift_audit.py
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]

DEAD_SEVEN = ["sa_fs_set_permissions", "sa_io_read",
              "sa_print_bytes", "sa_std_fs_metadata",
              "sa_std_process_send_signal",
              "sa_std_process_try_wait_raw",
              "sa_thr_after_fork_child"]
ITIMER_PAIR = ["sa_getitimer", "sa_setitimer"]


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


def decls(text):
    out = {}
    for line in text.splitlines():
        m = re.match(r"@extern ([\w]+)(\(.*)", line.strip())
        if m:
            out[m.group(1)] = m.group(2).strip()
    return out


main_ml = read_text("bin/main.ml")
full_text = read_text("test/snapshot/prog.sa.expected")
dce_text = read_text("test/snapshot/prog.dce.sa.expected")
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

template = decls(main_ml)
full = decls(full_text)
dce = decls(dce_text)

check("declaration counts template/full/dce are 158/163/27",
      (len(template), len(full), len(dce)) == (158, 163, 27),
      "%r" % ((len(template), len(full), len(dce)),))
check("snapshot-minus-template is exactly the seven dead names",
      sorted(set(full) - set(template)) == DEAD_SEVEN,
      str(sorted(set(full) - set(template))))
check("template-minus-snapshot is exactly the itimer pair",
      sorted(set(template) - set(full)) == ITIMER_PAIR,
      str(sorted(set(template) - set(full))))
check("the seven dead names have zero call sites in the snapshot",
      all(full_text.count("call @" + n + "(") == 0
          for n in DEAD_SEVEN))
check("intersection is 156 names, signatures identical",
      len(set(template) & set(full)) == 156
      and all(template[n] == full[n]
              for n in set(template) & set(full)))
check("dce externs are a signature-matching subset of template",
      set(dce) <= set(template)
      and all(dce[n] == template[n] for n in dce))

check("README scripts index lists this audit",
      "- scripts/snapshot_extern_drift_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/snapshot_extern_drift_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
