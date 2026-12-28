#!/usr/bin/env python3
"""Audit: the release recipe surfaces agree with each other.

Two places carry the shipped-program recipe outside the quickstart
proper, and neither was pinned:

- .github/workflows/ococ-release.yml deliberately duplicates
  ci.yml's BACKEND_SHA ("raise the pin in both places together"),
  but version_pin_audit only pinned the ci.yml copy, so the
  release workflow could silently keep building against the old
  backend. Its ococ pin is intentionally NOT the README baseline:
  it is the historical 0.1.24 experimental line, while README's
  layout section claimed its pins were "the same set" as the
  README's -- true for the backend, false for ococ.
- patches/ is the other half of the recipe (flatten script,
  komodo patch, catalog transform, plus the previous baseline
  kept as a historical recipe). README's layout line omitted
  catalog-raw-194.py, and its "21 files" claim for the current
  patch was prose nobody checked against the patch itself.

Pinned, 2026-12-28:
- ococ-release.yml BACKEND_SHA equals ci.yml's, its clone
  directories use the same short form, and it checks out
  "$BACKEND_SHA" rather than a spelled-out commit;
- the workflow's OCOC_SHA / OCOC_TAG / asset name / default
  release tag / header all name the same ococ version and short
  SHA, it checks out "$OCOC_SHA", and it verifies the tag points
  at the pinned commit;
- README's layout entry for ococ-release.yml says the backend
  pin is the shared one and the ococ pin is the historical
  version the workflow actually carries;
- every file in patches/ is named in README, each flatten
  script names a patch that exists, and README's file-count
  claim for the current komodo patch equals the number of
  files that patch touches.

Run: python3 scripts/release_recipe_audit.py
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


def one(name, pattern, text):
    m = re.search(pattern, text)
    check(name, m is not None, "pattern not found: %s" % pattern)
    return m.group(1) if m else None


ci = read(".github/workflows/ci.yml")
rel = read(".github/workflows/ococ-release.yml")
readme = read("README.md")

# The duplicated backend pin: both copies, one value.
ci_backend = one("ci.yml BACKEND_SHA present",
                 r"BACKEND_SHA:\s*([0-9a-f]{40})", ci)
rel_backend = one("ococ-release.yml BACKEND_SHA present",
                  r"BACKEND_SHA:\s*([0-9a-f]{40})", rel)
check("ococ-release BACKEND_SHA == ci BACKEND_SHA",
      rel_backend is not None and rel_backend == ci_backend,
      "ci=%s release=%s" % (ci_backend, rel_backend))
if ci_backend:
    dirs = set(re.findall(r"ocaml-sci-([0-9a-f]+)", rel))
    check("ococ-release clone dirs use the pin short form",
          dirs == {ci_backend[:7]}, "dirs=%s" % sorted(dirs))
check("ococ-release checks out $BACKEND_SHA",
      'git checkout "$BACKEND_SHA"' in rel)

# The workflow's own ococ pin, spelled five ways, one value.
ococ_sha = one("OCOC_SHA present", r"OCOC_SHA:\s*([0-9a-f]{40})", rel)
ococ_tag = one("OCOC_TAG present", r"OCOC_TAG:\s*(\S+)", rel)
asset = one("ASSET present", r"ASSET:\s*(\S+)", rel)
default_tag = one("default release_tag present",
                  r'default:\s*"([^"]+)"', rel)
version = None
if ococ_tag:
    m = re.search(r"-(0\.1\.\d+)$", ococ_tag)
    check("OCOC_TAG ends in an ococ version", m is not None,
          "tag=%s" % ococ_tag)
    version = m.group(1) if m else None
if ococ_sha and version:
    check("ASSET names version and short SHA",
          asset is not None and version in asset
          and ococ_sha[:7] in asset, "asset=%s" % asset)
    check("default release_tag names the version",
          default_tag is not None and version in default_tag,
          "default=%s" % default_tag)
    header = rel.split("name: ococ-release")[0]
    check("workflow header names version and short SHA",
          version in header and ococ_sha[:7] in header)
check("ococ-release checks out $OCOC_SHA",
      'git checkout "$OCOC_SHA"' in rel)
check("ococ-release verifies tag == pinned commit",
      'test "$(git rev-list -n 1 "$OCOC_TAG")" = "$OCOC_SHA"' in rel)

# README's layout entry must describe that split honestly: shared
# backend pin, historical ococ pin -- not "the same set" overall.
layout = readme.split("## 仓库里有什么", 1)[-1]
entry = re.search(r"ococ-release\.yml([^\n]*(?:\n[ ]+[^\n]*)*)", layout)
check("README layout names ococ-release.yml", entry is not None)
if entry and version:
    text = entry.group(1)
    check("README layout gives the workflow's ococ version",
          version in text, "entry: %s" % text.strip()[:120])
    check("README layout calls that ococ pin historical",
          "历史" in text, "entry: %s" % text.strip()[:120])
    check("README layout scopes the shared pin to the backend",
          "后端" in text, "entry: %s" % text.strip()[:120])

# patches/: every file named in README, flatten scripts pointing
# at patches that exist, and the file-count claim checked.
patch_files = sorted(os.path.basename(p) for p in
                     glob.glob(os.path.join(ROOT, "patches", "*"))
                     if os.path.isfile(p))
for name in patch_files:
    check("patches/%s named in README" % name, name in readme)
for script in sorted(glob.glob(os.path.join(
        ROOT, "patches", "flatten-ococ*.sh"))):
    text = read(os.path.relpath(script, ROOT))
    named = re.findall(r"patches/(komodo\d+-v\d+\.patch)", text)
    check("%s names an existing patch" % os.path.basename(script),
          bool(named) and all(
              os.path.isfile(os.path.join(ROOT, "patches", n))
              for n in named),
          "named=%s" % named)

claim = re.search(r"patches/(komodo\d+-v\d+\.patch)（(\d+) 个文件",
                  readme)
check("README claims a file count for the current patch",
      claim is not None)
if claim:
    patch_text = read(os.path.join("patches", claim.group(1)))
    touched = set(re.findall(r"^\+\+\+ b/(\S+)", patch_text, re.M))
    check("patch file count == README claim (%s)" % claim.group(2),
          len(touched) == int(claim.group(2)),
          "patch touches %d files" % len(touched))

print()
if FAILS:
    print("release_recipe_audit: %d FAIL" % len(FAILS))
    sys.exit(1)
print("release_recipe_audit: all checks pass "
      "(backend %s, workflow ococ %s, %d patch files)"
      % (ci_backend[:7], version, len(patch_files)))
