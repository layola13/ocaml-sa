#!/usr/bin/env python3
"""Audit: the ococ patch set is internally well-formed, both generations.

release_recipe_audit pins patches/ from the outside (every file
named in README, flatten scripts pointing at patches that exist,
README's 21-files claim against the current patch's +++ count),
but the patches' internal shape was unpinned (found 2026-12-28).
A truncated patch, an a/ header paired with the wrong b/ file, a
path escaping the flattened tree, or the two flatten scripts
drifting apart would surface only when a reader follows the
README quick-start and patch -p1 fails -- or worse, half-applies.

Pinned, 2026-12-28:
- patches/ holds exactly the two generations: flatten-ococ192.sh
  + komodo192-v74.patch (historical recipe) and
  flatten-ococ194.sh + komodo194-v75.patch + catalog-raw-194.py
  (current recipe), all tracked;
- each patch touches exactly 21 files, the same 21 in both
  generations, every --- a/ header paired in order with the
  +++ b/ header of the same path, no absolute path, no .. escape,
  no /dev/null create/delete, and at least 100 hunk headers whose
  @@ ranges parse;
- the two flatten scripts are identical once version, REF and
  patch/script names are normalized, so a fix to one generation's
  flatten logic cannot silently skip the other;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/patch_surface_audit.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
EXPECTED = {
    "patches/catalog-raw-194.py",
    "patches/flatten-ococ192.sh",
    "patches/flatten-ococ194.sh",
    "patches/komodo192-v74.patch",
    "patches/komodo194-v75.patch",
}
PATCHES = ["patches/komodo192-v74.patch", "patches/komodo194-v75.patch"]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


tracked = subprocess.check_output(
    ["git", "ls-files", "patches/"], cwd=ROOT, text=True).splitlines()
check("patches/ tracked set is exactly the two generations",
      set(tracked) == EXPECTED, str(sorted(set(tracked) ^ EXPECTED)))

touched_sets = []
for rel in PATCHES:
    text = read(rel)
    a_side = re.findall(r"^--- a/(\S+)", text, re.M)
    b_side = re.findall(r"^\+\+\+ b/(\S+)", text, re.M)
    touched_sets.append(set(b_side))
    check("%s touches exactly 21 files" % rel, len(b_side) == 21,
          str(len(b_side)))
    check("%s --- a/ pairs in order with +++ b/" % rel,
          a_side == b_side,
          "a=%s b=%s" % (a_side, b_side))
    check("%s has no duplicate touched file" % rel,
          len(set(b_side)) == len(b_side))
    escapes = [p for p in a_side + b_side
               if p.startswith("/") or ".." in p.split("/")]
    check("%s paths stay inside the flattened tree" % rel,
          escapes == [], str(escapes))
    check("%s creates/deletes nothing (/dev/null absent)" % rel,
          "/dev/null" not in text)
    hunks = re.findall(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@",
                       text, re.M)
    hunk_lines = re.findall(r"^@@ ", text, re.M)
    check("%s hunk headers all parse (>=100)" % rel,
          len(hunks) == len(hunk_lines) and len(hunks) >= 100,
          "parsed %d of %d" % (len(hunks), len(hunk_lines)))

check("both generations touch the same 21 files",
      touched_sets[0] == touched_sets[1],
      str(sorted(touched_sets[0] ^ touched_sets[1])))


def normalize_flatten(rel):
    text = read(rel)
    text = re.sub(r"0\.1\.\d+", "V", text)
    text = re.sub(r"komodo\d+-v\d+", "PATCH", text)
    text = re.sub(r"flatten-ococ\d+", "FLAT", text)
    text = re.sub(r"[0-9a-f]{40}", "SHA", text)
    text = re.sub(r"\b[0-9a-f]{8}\b", "SHORT", text)
    text = re.sub(r"\b\d{3}\b", "N", text)
    return text


check("flatten scripts identical modulo version/REF/names",
      normalize_flatten("patches/flatten-ococ192.sh")
      == normalize_flatten("patches/flatten-ococ194.sh"))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/patch_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/patch_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
