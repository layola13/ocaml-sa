#!/usr/bin/env python3
"""Audit: the sa_last_errno contract, whole census.

The per-family contract audits each mention sa_last_errno for
their own exits (fs path, fd io, GIL release, DNS, fork/spawn).
None of them counts the whole surface. This audit pins it in
one place, so a host implementing the status-family exits
(sunny's JS host, xiaohuoche's WASM host) knows exactly when
the frontend reads the errno slot and what a lazy host costs:

- exactly twenty call sites in the runtime template, one per
  wrapper, behind twenty-two status exits (path_str and link2
  each cover two exits with one read). No other wrapper reads
  the slot, so a host setting errno on any other exit is
  harmless and unread -- in particular the net family, whose
  compressed status still loses the errno, never reads it;
- two read shapes. Five wrappers capture unconditionally
  inside the GIL window, between the exit and reacquire
  (fd read/write, open, readdir, fsync): the host is called
  on success too, must answer some i64 without trapping, and
  the value is discarded unless the exit failed. Capturing
  before reacquire is what stops another thread's failure
  overwriting the slot first. Fifteen wrappers read only on
  the failure branch, immediately, with the GIL still held;
- the sign convention is the host's burden: the slot answers
  a positive errno. Five wrappers negate it (read, write,
  close, mkfifo, dup), eleven return it positive, four pair
  it with a failure sentinel (open/seek pair -1, readdir and
  path_str pair the empty value). A host answering a negated
  errno flips every one of those shapes;
- only two wrappers guard a zero answer: mkfifo rewrites 0
  to 5 (EIO) and dup rewrites 0 to 9 (EBADF). The other
  eighteen do not. A host that fails an exit without setting
  the slot -- answering the stale value, or 0 if never set --
  makes the negating and positive wrappers return 0, the
  success shape, and the pairing wrappers report errno 0.
  Silent success is the failure mode, so setting a nonzero
  positive errno before returning failure is not optional;
- the declaration is never stripped and no capability gates
  it: every build imports sa_last_errno, the DCE snapshot
  still declares it with two call sites left, and the full
  snapshot carries all twenty.

Pinned, 2026-12-30:
- one declaration, twenty call sites, twenty wrappers;
- the wrapper-to-exit census table, in template order;
- five unconditional GIL-window captures, fifteen
  failure-branch reads;
- return shapes: five negated, eleven positive, four paired;
- zero guards exactly mkfifo-to-5 and dup-to-9;
- full snapshot twenty calls, DCE snapshot declared, two;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/errno_contract_audit.py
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
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
snap = read_text("test/snapshot/prog.sa.expected")
snap_dce = read_text("test/snapshot/prog.dce.sa.expected")

# (wrapper, exits before the read, unconditional GIL capture)
CENSUS = [
    ("@ocaml_raw_read", ["@sa_fd_read"], True),
    ("@ocaml_raw_write", ["@sa_fd_write"], True),
    ("@ocaml_raw_close", ["@sa_fd_close"], False),
    ("@ocaml_raw_open", ["@sa_std_fs_open_options"], True),
    ("@ocaml_raw_seek", ["@sa_std_fs_file_seek"], False),
    ("@ocaml_raw_unlink", ["@sa_std_fs_remove"], False),
    ("@ocaml_raw_rmdir", ["@sa_fs_remove_dir"], False),
    ("@ocaml_raw_mkdir", ["@sa_fs_create_dir_mode"], False),
    ("@ocaml_raw_rename", ["@sa_fs_rename"], False),
    ("@ocaml_raw_readdir", ["@sa_std_fs_read_dir_entries"], True),
    ("@ocaml_u_mkfifo", ["@sa_fs_mkfifo"], False),
    ("@ocaml_u_path_str",
     ["@sa_std_fs_read_link", "@sa_std_fs_canonicalize"], False),
    ("@ocaml_u_link2", ["@sa_fs_hard_link", "@sa_fs_symlink"], False),
    ("@ocaml_u_chown", ["@sa_fs_chown"], False),
    ("@ocaml_u_fchown", ["@sa_fs_fchown"], False),
    ("@ocaml_u_set_times", ["@sa_fs_set_times_ms"], False),
    ("@ocaml_u_ftruncate", ["@sa_fs_file_truncate"], False),
    ("@ocaml_u_fsync", ["@sa_fs_file_sync"], True),
    ("@ocaml_u_chroot", ["@sa_fs_chroot"], False),
    ("@ocaml_u_dup", ["@sa_std_fd_dup_raw"], False),
]

check("declared exactly once, ungated signature",
      main_ml.count("@extern sa_last_errno() -> i64") == 1)
check("twenty call sites in the runtime template",
      main_ml.count("call @sa_last_errno()") == 20,
      "count %d" % main_ml.count("call @sa_last_errno()"))
check("never named as a quoted strip or capability target",
      '"sa_last_errno"' not in main_ml)

blocks = {}
order = []
for part in re.split(r"\n(?=@\w+\()", main_ml):
    if "call @sa_last_errno()" in part:
        fn = re.match(r"(@\w+)\(", part).group(1)
        blocks[fn] = part
        order.append(fn)

rows = []
for fn in order:
    part = blocks[fn]
    exits = [e for e in re.findall(
        r"call (@(?:sa|sa_std|sa_fs)_\w+)\(", part)
        if e != "@sa_last_errno"]
    # readdir also walks the entries after the read; only the
    # exits before the read are the errno-obligated ones.
    before = part.split("call @sa_last_errno()")[0]
    exits = re.findall(r"call (@(?:sa|sa_std|sa_fs)_\w+)\(", before)
    rows.append((fn, exits, "thr_e = call @sa_last_errno()" in part))
check("wrapper-to-exit census, template order", rows == CENSUS,
      "rows %r" % (rows,))
check("one read per wrapper",
      all(blocks[fn].count("call @sa_last_errno()") == 1
          for fn in order) and len(order) == 20)

thr = [fn for fn, _, t in CENSUS if t]
check("five unconditional captures, fifteen failure reads",
      len(thr) == 5
      and main_ml.count("thr_e = call @sa_last_errno()") == 5
      and main_ml.count("\n    e = call @sa_last_errno()") == 15)
check("captures sit between exit and reacquire",
      all(re.search(
          r"call @ocaml_thr_release\(\)\n"
          r"    \w+ = call @sa\w+\([^\n]*\n"
          r"    thr_e = call @sa_last_errno\(\)\n"
          r"    call @ocaml_thr_acquire\(thr_tok\)",
          blocks[fn]) for fn in thr))
check("failure reads sit on the L_ERR branch",
      all("L_ERR:\n    e = call @sa_last_errno()" in blocks[fn]
          for fn, _, t in CENSUS if not t))

negated = [fn for fn in order if "sub 0, e" in blocks[fn]]
positive = [fn for fn in order if "\n    return e\n" in blocks[fn]]
paired = [fn for fn in order if "ocaml_raw_pair" in blocks[fn]
          and ("raw_pair(t, e)" in blocks[fn]
               or "raw_pair(a0, e)" in blocks[fn]
               or "raw_pair(s0, e)" in blocks[fn])]
check("return shapes: five negated, eleven positive, four paired",
      len(negated) == 5 and len(positive) == 11 and len(paired) == 4
      and sorted(negated + positive + paired) == sorted(order),
      "neg %r pos %r pair %r" % (negated, positive, paired))

guards = [fn for fn in order if "eq e, 0" in blocks[fn]]
check("zero guards exactly mkfifo and dup",
      guards == ["@ocaml_u_mkfifo", "@ocaml_u_dup"]
      and "e = 5" in blocks["@ocaml_u_mkfifo"]
      and "e = 9" in blocks["@ocaml_u_dup"]
      and "eq thr_e, 0" not in main_ml)

check("full snapshot carries all twenty calls",
      snap.count("call @sa_last_errno()") == 20
      and snap.count("@extern sa_last_errno() -> i64") == 1)
check("DCE snapshot still declares it, two calls left",
      snap_dce.count("@extern sa_last_errno() -> i64") == 1
      and snap_dce.count("call @sa_last_errno()") == 2)

check("README scripts index lists this audit",
      "- scripts/errno_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/errno_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
