#!/usr/bin/env python3
"""Audit: version and pin numbers agree everywhere they are spelled.

Three numbers are spelled in several places each, held together
only by prose: the frontend version (VERSION, bin/main.ml's
ocaml_sa_version, README's current-version lines), the backend
pin (README table and checkout recipe, compile.sh's default
../ocaml-sci-<short> path, ci.yml's BACKEND_SHA), and the ococ
pin (README table and checkout recipe, patches/flatten-ococ*.sh
REF). README even says the backend pin lives in three places
that must change together. Nothing enforced any of it, and the
2026-12-25 incident -- a README recipe still pinning the
retired 0.1.48 baseline -- is exactly this shape. Found again
2026-12-28: flatten-ococ194.sh's usage lines still named
flatten-ococ192.sh.

Pinned, 2026-12-28:
- VERSION parses, bin/main.ml ocaml_sa_version equals it, and
  every README line presenting the current frontend version
  (current-version line, VERSION comment, --version example,
  version-stamp example) spells the same number;
- scripts/version_stamp.py reads VERSION rather than spelling
  its own copy;
- ci.yml BACKEND_SHA is the backend pin: README's ocaml-sci
  table row, checkout recipe and cold-compile section spell
  the same full SHA, the short form is its first 7 chars, and
  every ocaml-sci-<short> directory named in README,
  compile.sh and ci.yml uses that short form; compile.sh's
  pin comment names it too;
- README's ococ table row and checkout recipe spell the same
  full SHA as the newest patches/flatten-ococ*.sh REF, that
  script's header version matches README's ococ version, its
  usage lines name itself, and the patch it points at exists.

Historical mentions (old baselines, past releases, census
notes) are deliberately not checked: only the lines that
present themselves as current.

Run: python3 scripts/version_pin_audit.py
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []


def check(name, ok, detail=""):
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


def one(name, pattern, text, flags=0):
    m = re.search(pattern, text, flags)
    check(name, m is not None, "pattern %r not found" % pattern)
    return m.group(1) if m else None


def main():
    version = read("VERSION").strip()
    check("VERSION parses", re.fullmatch(r"0\.1\.\d+", version) is not None,
          repr(version))

    main_ml = read("bin/main.ml")
    spelled = one("bin/main.ml spells ocaml_sa_version",
                  r'let ocaml_sa_version = "([^"]+)"', main_ml)
    check("ocaml_sa_version == VERSION", spelled == version,
          "%r != %r" % (spelled, version))

    readme = read("README.md")
    current = [
        ("README current-version line",
         r"当前版本 (0\.1\.\d+)"),
        ("README VERSION comment",
         r"cat ocaml-sa/VERSION\s+# (0\.1\.\d+)"),
        ("README --version example",
         r"ocaml-sa (0\.1\.\d+) \(OCaml 4\.14\.1 to SA\)"),
        ("README version-stamp example",
         r"`ocaml-sa (0\.1\.\d+)\nbackend="),
    ]
    for name, pattern in current:
        got = one(name + " present", pattern, readme)
        check(name + " == VERSION", got == version,
              "%r != %r" % (got, version))

    stamp = read("scripts/version_stamp.py")
    check("version_stamp.py reads VERSION file",
          'os.path.join(here, "VERSION")' in stamp)
    check("version_stamp.py spells no version copy",
          re.search(r'"0\.1\.\d+"', stamp) is None)

    ci = read(".github/workflows/ci.yml")
    backend = one("ci.yml BACKEND_SHA present",
                  r"BACKEND_SHA:\s*([0-9a-f]{40})", ci)
    if backend:
        short = backend[:7]
        table = one("README ocaml-sci table pin present",
                    r"\| ocaml-sci \|[^|]*\|[^|]*?([0-9a-f]{40})", readme)
        check("README ocaml-sci table pin == BACKEND_SHA",
              table == backend, "%r != %r" % (table, backend))
        recipe = one("README backend checkout recipe present",
                     r"git -C ocaml-sci-[0-9a-f]{7} checkout \\\n\s*"
                     r"([0-9a-f]{40})", readme)
        check("README backend checkout == BACKEND_SHA",
              recipe == backend, "%r != %r" % (recipe, backend))
        cold = one("README cold-compile pin present",
                   r"`([0-9a-f]{40})`（短号 ([0-9a-f]{7})）", readme)
        check("README cold-compile pin == BACKEND_SHA",
              cold == backend, "%r != %r" % (cold, backend))
        m = re.search(r"`[0-9a-f]{40}`（短号 ([0-9a-f]{7})）", readme)
        check("README short form == BACKEND_SHA[:7]",
              m is not None and m.group(1) == short,
              "%r != %r" % (m.group(1) if m else None, short))
        check("README stamp example backend short",
              ("backend=%s " % short) in readme)
        for rel, text in [("README.md", readme),
                          ("compile.sh", read("compile.sh")),
                          (".github/workflows/ci.yml", ci)]:
            dirs = sorted(set(re.findall(r"ocaml-sci-([0-9a-f]{7})\b",
                                         text)))
            check("%s backend dirs all %s" % (rel, short),
                  dirs == [short], "found %r" % dirs)
        compile_sh = read("compile.sh")
        check("compile.sh pin comment names short",
              ("backend pin is bear-ocaml-asm %s" % short) in compile_sh)

    ococ_row = re.search(
        r"\| ococ \|[^|]*\|[^|]*?([0-9a-f]{40})（(0\.1\.\d+)，"
        r"tag v[\d.]+-(0\.1\.\d+)）", readme)
    check("README ococ table row present", ococ_row is not None)
    if ococ_row:
        ococ_sha, ococ_ver, tag_ver = ococ_row.groups()
        check("README ococ tag version == ococ version",
              tag_ver == ococ_ver, "%r != %r" % (tag_ver, ococ_ver))
        recipe = one("README ococ checkout recipe present",
                     r"git -C ococ checkout ([0-9a-f]{40})", readme)
        check("README ococ checkout == table pin",
              recipe == ococ_sha, "%r != %r" % (recipe, ococ_sha))

        suffix = ococ_ver.rsplit(".", 1)[1]
        flatten_rel = "patches/flatten-ococ%s.sh" % suffix
        check("%s exists" % flatten_rel,
              os.path.exists(os.path.join(ROOT, flatten_rel)))
        if os.path.exists(os.path.join(ROOT, flatten_rel)):
            flatten = read(flatten_rel)
            ref = one("flatten REF present", r"^REF=([0-9a-f]{40})$",
                      flatten, re.M)
            check("flatten REF == README ococ pin",
                  ref == ococ_sha, "%r != %r" % (ref, ococ_sha))
            header = one("flatten header version present",
                         r"# Flatten ococ (0\.1\.\d+) \(([0-9a-f]{8})\)",
                         flatten)
            check("flatten header version == README ococ version",
                  header == ococ_ver, "%r != %r" % (header, ococ_ver))
            m = re.search(r"# Flatten ococ 0\.1\.\d+ \(([0-9a-f]{8})\)",
                          flatten)
            check("flatten header short == ococ pin[:8]",
                  m is not None and m.group(1) == ococ_sha[:8],
                  "%r != %r" % (m.group(1) if m else None, ococ_sha[:8]))
            named = sorted(set(re.findall(r"flatten-ococ\d+\.sh",
                                          flatten)))
            check("flatten usage names itself",
                  named == [os.path.basename(flatten_rel)],
                  "found %r" % named)
            patch = one("flatten patch pointer present",
                        r"(patches/komodo\d+-v\d+\.patch)", flatten)
            check("flatten patch exists",
                  patch is not None
                  and os.path.exists(os.path.join(ROOT, patch)),
                  repr(patch))

    print()
    if FAILS:
        print("version_pin_audit: %d FAIL" % len(FAILS))
        return 1
    print("version_pin_audit: all checks pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
