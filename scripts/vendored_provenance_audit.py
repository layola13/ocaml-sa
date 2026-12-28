#!/usr/bin/env python3
"""Audit: vendored provenance claims match what is on disk.

Three READMEs make provenance claims (checked 2026-12-28): the
root README said stdlib/ is official OCaml 4.14.1 source
unmodified, stdlib/README.md opened with "These .ml files are
unmodified copies", and libraries/README.md pins notty/uutf
versions and commit hashes. But six stdlib units are ours, not
vendored (unix, thread, mutex, condition, event, semaphore --
no INRIA copyright header, unix.ml says so in its own header),
and nine units were never named in stdlib/README.md at all.
The claims were broader than the disk, and nothing went red.

Pinned, 2026-12-28:
- the stdlib units without an official copyright header are
  exactly the six ours, each named in stdlib/README.md, and
  every stdlib .ml is named there and exists;
- no .mli is vendored in stdlib/ (stock .cmi is the signature);
- scanf.ml's sha256 equals the hash stdlib/README.md claims;
- every root-README line claiming unmodified official source
  carries its qualifier (the ours exception, or a named unit);
- libraries/ holds exactly notty and uutf, each with its
  LICENSE.md; the version and commit hash for each agree
  between the root README and libraries/README.md;
- uutf is one pure module (ml+mli+license, no external),
  notty ships winsize.c, no lwt/toplevel parts, and every
  notty .ml has its .mli pair.

Run: python3 scripts/vendored_provenance_audit.py
"""
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]

OURS = {"condition.ml", "event.ml", "mutex.ml", "semaphore.ml",
        "thread.ml", "unix.ml"}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


# --- stdlib: ours vs official, by copyright header -------------
stdlib_dir = os.path.join(ROOT, "stdlib")
units = sorted(f for f in os.listdir(stdlib_dir) if f.endswith(".ml"))
check("stdlib has units", bool(units))
no_header = set()
for name in units:
    head = read(os.path.join("stdlib", name))[:3000]
    if "Institut National de Recherche" not in head and "INRIA" not in head:
        no_header.add(name)
check("stdlib units without official header are exactly the ours six",
      no_header == OURS,
      "disk-only %s, pinned-only %s" % (sorted(no_header - OURS),
                                        sorted(OURS - no_header)))
check("no .mli vendored in stdlib",
      not [f for f in os.listdir(stdlib_dir) if f.endswith(".mli")])

stdlib_readme = read("stdlib/README.md")
named = set(re.findall(r"`([a-zA-Z_]+\.ml)`", stdlib_readme))
check("stdlib/README names every stdlib unit",
      set(units) <= named, "unnamed: %s" % sorted(set(units) - named))
check("stdlib/README names no absent unit",
      named <= set(units), "absent: %s" % sorted(named - set(units)))
for name in sorted(OURS):
    check("stdlib/README names ours unit %s" % name, name in named)
opening = "\n\n".join(stdlib_readme.split("\n\n")[:3])
check("stdlib/README opening qualifies the unmodified claim",
      "not vendored" in opening,
      "opening paragraph has no exception")

# scanf.ml hash claim.
hashes = re.findall(r"`([0-9a-f]{64})`", stdlib_readme)
check("stdlib/README claims exactly one sha256", len(hashes) == 1,
      "found %d" % len(hashes))
if hashes:
    with open(os.path.join(stdlib_dir, "scanf.ml"), "rb") as f:
        actual = hashlib.sha256(f.read()).hexdigest()
    check("scanf.ml sha256 matches the claim", actual == hashes[0],
          "disk %s, claimed %s" % (actual, hashes[0]))

# --- root README unmodified claims carry a qualifier -----------
root_readme = read("README.md")
for i, line in enumerate(root_readme.splitlines(), 1):
    if "未改一字" in line:
        qualified = any(q in line for q in ("除外", "自写", "List", "纯值"))
        check("README:%d unmodified claim is qualified" % i, qualified,
              line.strip())

# --- libraries: shape, licenses, version/hash agreement --------
lib_dir = os.path.join(ROOT, "libraries")
subdirs = sorted(d for d in os.listdir(lib_dir)
                 if os.path.isdir(os.path.join(lib_dir, d)))
check("libraries holds exactly notty and uutf",
      subdirs == ["notty", "uutf"], "found %s" % subdirs)
lib_readme = read("libraries/README.md")
for lib in ("notty", "uutf"):
    check("%s ships LICENSE.md" % lib,
          os.path.isfile(os.path.join(lib_dir, lib, "LICENSE.md")))
    ver = re.search(lib + r" (\d+\.\d+\.\d+)", root_readme)
    ver_lib = re.search(lib + r" (\d+\.\d+\.\d+)", lib_readme)
    check("%s version agrees root vs libraries README" % lib,
          bool(ver and ver_lib) and ver.group(1) == ver_lib.group(1),
          "root %s, libraries %s" % (ver and ver.group(1),
                                     ver_lib and ver_lib.group(1)))
    # The 40-hex commit beside each library in both READMEs.
    root_hash = re.search(lib + r" \d+\.\d+\.\d+\s*\n?（([0-9a-f]{40})）",
                          root_readme)
    lib_hash = re.search(r"`([0-9a-f]{40})`", lib_readme[
        lib_readme.find("`%s/`" % lib):])
    check("%s commit hash agrees root vs libraries README" % lib,
          bool(root_hash and lib_hash)
          and root_hash.group(1) == lib_hash.group(1),
          "root %s, libraries %s" % (root_hash and root_hash.group(1),
                                     lib_hash and lib_hash.group(1)))

uutf_files = sorted(os.listdir(os.path.join(lib_dir, "uutf")))
check("uutf is a single module plus license",
      uutf_files == ["LICENSE.md", "uutf.ml", "uutf.mli"],
      "found %s" % uutf_files)
check("uutf.ml declares no external",
      not re.search(r"\bexternal\b", read("libraries/uutf/uutf.ml")))

notty_files = sorted(os.listdir(os.path.join(lib_dir, "notty")))
check("notty ships winsize.c", "winsize.c" in notty_files)
check("notty lwt/toplevel parts are not vendored",
      not [f for f in notty_files if "lwt" in f or "toplevel" in f],
      "found %s" % notty_files)
notty_ml = {f[:-3] for f in notty_files if f.endswith(".ml")}
notty_mli = {f[:-4] for f in notty_files if f.endswith(".mli")}
check("every notty .ml has its .mli pair", notty_ml == notty_mli,
      "ml-only %s, mli-only %s" % (sorted(notty_ml - notty_mli),
                                   sorted(notty_mli - notty_ml)))
for doc in re.findall(r"`(docs/[\w.-]+\.md)`", lib_readme):
    check("libraries/README doc exists: %s" % doc,
          os.path.isfile(os.path.join(ROOT, doc)))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
