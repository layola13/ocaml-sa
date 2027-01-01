#!/usr/bin/env python3
"""G7 caller alignment check (muse 112794).

Re-derives every call site of the four sqlite externs from the
sources and asserts the shapes docs/G7-CALLER-ALIGNMENT.md
states, so doc and code cannot drift silently:

- stdlib/unix.ml external declarations (exact types/names)
- bin/main.ml primitive rows (arity, untag/tag shape)
- bin/main.ml call_kinds register kinds (open/run Value,
  read/close Raw; fetch read/close Raw, same defect class)
- bin/main.ml @extern host declarations (exact signatures)
- bin/main.ml SA wrappers (definition + host call, out-slot
  presets, thread release except close)
- transport patch: local external declarations, exactly one
  call site per function, no qualified Unix.sqlite call,
  contract-outside guards, error strings, WAL log line and
  once-guard
- the checklist doc names every error string the patch can
  surface (drift in either direction fails)

Static only: no engine, no whole-stack compile, nothing here
claims serve+REST works. Exit 0 iff every check passes.
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


MAIN = read("bin/main.ml")
UNIX = read("stdlib/unix.ml")
PATCH = read("patches/ococ194-sqlite-transport-extern.patch")
DOC = read("docs/G7-CALLER-ALIGNMENT.md")

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name
          + ((" :: " + detail) if detail and not cond else ""))
    if not cond:
        failures.append(name)


FUNCS = ["open", "run", "read", "close"]

# --- OCaml declaration layer -------------------------------------------
for decl in [
        'external sqlite_open : string -> int array = "ocaml_sa_sqlite_open"',
        'external sqlite_run : int -> string -> int array = "ocaml_sa_sqlite_run"',
        'external sqlite_read : int -> bytes -> int -> int -> int\n'
        '  = "ocaml_sa_sqlite_read"',
        'external sqlite_close : int -> int = "ocaml_sa_sqlite_close"']:
    check("unix.ml decl " + decl.split()[1], decl in UNIX)

# --- primitive rows ------------------------------------------------------
for row in [
        '("ocaml_sa_sqlite_open", ary 1',
        'call f "ocaml_sqlite_open" [ path ]',
        '("ocaml_sa_sqlite_run", ary 2',
        'call f "ocaml_sqlite_run" [ untag f h; script ]',
        '("ocaml_sa_sqlite_read", ary 4',
        'tag_int f (call f "ocaml_sqlite_read"',
        '("ocaml_sa_sqlite_close", ary 1',
        'tag_int f (call f "ocaml_sqlite_close" [ untag f h ])']:
    check("prim row " + row[:44], row in MAIN)

# --- call_kinds ----------------------------------------------------------
# Value list is the add Value block, Raw list the add Raw block;
# bound each search to its block so a name in the wrong list fails.
value_block = MAIN.split("add Value", 1)[1].split("add Raw", 1)[0]
raw_block = MAIN.split("add Raw", 1)[1].split("\n  t\n", 1)[0]
for name in ["ocaml_sqlite_open", "ocaml_sqlite_run", "ocaml_fetch_start"]:
    check("call_kinds Value " + name, '"%s"' % name in value_block)
for name in ["ocaml_sqlite_read", "ocaml_sqlite_close",
             "ocaml_fetch_read", "ocaml_fetch_close"]:
    check("call_kinds Raw " + name, '"%s"' % name in raw_block)
    check("call_kinds not Value " + name, '"%s"' % name not in value_block)

# --- host @extern declarations ------------------------------------------
for decl in [
        "@extern ocaml_sa_sqlite_open(&path: ptr, path_len: u64, &out: ptr) -> i64",
        "@extern ocaml_sa_sqlite_run(handle: i64, &script: ptr, script_len: u64, &out_len: ptr) -> i64",
        "@extern ocaml_sa_sqlite_read(handle: i64, &buf: ptr, cap: u64) -> i64",
        "@extern ocaml_sa_sqlite_close(handle: i64) -> i64"]:
    check("@extern " + decl.split("(")[0], decl in MAIN)

# --- SA wrappers ----------------------------------------------------------
for fn in FUNCS:
    check("wrapper def ocaml_sqlite_" + fn,
          ("@ocaml_sqlite_%s(" % fn) in MAIN)
    check("wrapper host call ocaml_sa_sqlite_" + fn,
          ("call @ocaml_sa_sqlite_%s(" % fn) in MAIN)
check("open out preset handle -1 wal 0",
      "store out+0, -1" in MAIN and "store out+8, 0" in MAIN)
check("open answer order handle/errno/wal_exempt",
      "[| handle; errno; wal_exempt |]" in MAIN)
check("run answer order status/blob_len",
      "[| status; blob_len |]" in MAIN)
# close wrapper must not release the thread: slice its body out
close_body = MAIN.split("@ocaml_sqlite_close(h: i64) -> i64:", 1)[1]
close_body = close_body.split("\n@", 1)[0]
check("close wrapper no thr_release", "ocaml_thr_release" not in close_body)

# --- transport patch -------------------------------------------------------
added = "\n".join(line[1:] for line in PATCH.splitlines()
                  if line.startswith("+") and not line.startswith("+++"))
for decl in [
        'external sqlite_open : string -> int array = "ocaml_sa_sqlite_open"',
        'external sqlite_run : int -> string -> int array = "ocaml_sa_sqlite_run"',
        '"ocaml_sa_sqlite_read"',
        'external sqlite_close : int -> int = "ocaml_sa_sqlite_close"']:
    check("patch local decl " + decl[:40], decl in added)
check("patch no qualified Unix.sqlite", "Unix.sqlite" not in PATCH)
for site in ["sqlite_open store.path", "sqlite_run handle script",
             "sqlite_read handle chunk 0 want", "sqlite_close handle"]:
    check("patch call site " + site, added.count(site) == 1,
          "count=%d" % added.count(site))
for guard in ["answer.(0) < 0 || answer.(0) > 3", "answer.(1) < 0",
              "answer.(2) <> 0 && answer.(2) <> 1", "n > want",
              "wal_exempt_logged = false",
              "if wal_exempt = 1 && not store.wal_exempt_logged"]:
    check("patch guard " + guard[:40], guard in added)

WAL_LINE = ("sqlite_store: journal_mode=WAL not honoured by host "
            "(registered exemption), continuing without WAL")
# patch spells it across a line continuation; normalize whitespace
norm = re.sub(r"\\\n\s*", "", added)
check("patch WAL log line exact", WAL_LINE in norm)
check("doc WAL log line exact", WAL_LINE in DOC)

ERROR_STRINGS = [
    "sqlite3 exited unexpectedly",
    "sqlite3 timed out",
    "unsupported dot-command",
    "sqlite_run: malformed host answer",
    "sqlite_open: malformed host answer",
    "sqlite_read failed: errno %d",
    "sqlite_read: host blob truncated (%d of %d bytes)",
    "sqlite3 connection is closed",
    "sqlite_open %s failed: errno %d",
    "OPENCODE_SQLITE_TRANSPORT must be spawn or extern, got: ",
]
DOC_VARIANTS = {
    "sqlite_read failed: errno %d": "sqlite_read failed: errno N",
    "sqlite_read: host blob truncated (%d of %d bytes)":
        "sqlite_read: host blob truncated (X of Y bytes)",
    "sqlite_open %s failed: errno %d": "sqlite_open PATH failed: errno N",
}
for s in ERROR_STRINGS:
    check("patch error string " + s[:44], s in norm)
    check("doc error string " + s[:44],
          DOC_VARIANTS.get(s, s.rstrip()) in DOC)
# over-return string is split by a continuation in the patch
check("patch over-return string",
      "sqlite_read: host returned %d bytes for a %d byte request" in norm)
check("doc over-return string",
      "sqlite_read: host returned N bytes for a M byte request" in DOC)

print("---")
if failures:
    print("%d FAILURES: %s" % (len(failures), ", ".join(failures)))
    sys.exit(1)
print("all caller alignment checks pass")
