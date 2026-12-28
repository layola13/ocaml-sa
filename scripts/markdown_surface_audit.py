#!/usr/bin/env python3
"""Audit: tracked markdown keeps its shape (titles, fences, links).

The markdown surface itself was unpinned (found 2026-12-28): 28
tracked .md files, 26 of them opening with their only level-one
heading and never skipping a heading level (deepest is level
three), the two exceptions being the vendored notty/uutf LICENSE
files with no heading at all. Code fences appear in exactly one
file (docs/SIGNALS-BEAR.md, eight fence lines forming four pairs,
no language tag), no file uses setext headings, and no file
carries a bracket link -- path pointers are plain text, which
docs_catalog_audit already pins to real files.
docs_catalog_audit pins the README index and those pointers, but
not the markdown shape: a second level-one heading, a skipped
level, an unpaired fence swallowing the rest of a document, or
the LICENSE exception set drifting would surface only when a
reader renders the page.

Pinned, 2026-12-28:
- markdown census at least the current 28;
- files with no heading are exactly the two vendored LICENSEs;
- every other file's first line is its only level-one heading;
- heading levels never skip and never go past level three;
- no setext headings; code fences are paired per file, appear
  only in docs/SIGNALS-BEAR.md, and carry no language tag;
- no bracket links anywhere in tracked markdown;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/markdown_surface_audit.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
NO_HEADING = {
    "libraries/notty/LICENSE.md",
    "libraries/uutf/LICENSE.md",
}
FENCE_FILES = {"docs/SIGNALS-BEAR.md"}
HEADING = re.compile(r"^(#{1,6}) \S")
LINK = re.compile(r"\]\(")


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


tracked = subprocess.check_output(
    ["git", "ls-files"], cwd=ROOT, text=True).splitlines()
md = [rel for rel in tracked if rel.endswith(".md")]
check("markdown census at least 28 (%d)" % len(md), len(md) >= 28)

no_heading = set()
bad_first = []
bad_h1 = []
bad_skip = []
bad_deep = []
setext = []
fence_files = set()
bad_fence = []
links = []
for rel in md:
    lines = read(rel).splitlines()
    levels = []
    fences = 0
    in_fence = False
    for line in lines:
        if line.startswith("```"):
            fences += 1
            in_fence = not in_fence
            if line.strip() != "```":
                bad_fence.append(rel)
            continue
        if in_fence:
            continue
        m = HEADING.match(line)
        if m:
            levels.append(len(m.group(1)))
        if re.match(r"^(===+|---+)$", line):
            setext.append(rel)
        if LINK.search(line):
            links.append(rel)
    if fences:
        fence_files.add(rel)
        if fences % 2:
            bad_fence.append(rel)
    if not levels:
        no_heading.add(rel)
        continue
    if not lines or not re.match(r"# \S", lines[0]):
        bad_first.append(rel)
    if levels.count(1) != 1:
        bad_h1.append(rel)
    if any(b > a + 1 for a, b in zip(levels, levels[1:])):
        bad_skip.append(rel)
    if max(levels) > 3:
        bad_deep.append(rel)

check("headingless markdown is exactly the two vendored LICENSEs",
      no_heading == NO_HEADING, "found %s" % sorted(no_heading))
check("every titled file opens with its level-one heading",
      not bad_first, "found %s" % bad_first)
check("every titled file has exactly one level-one heading",
      not bad_h1, "found %s" % bad_h1)
check("heading levels never skip", not bad_skip,
      "found %s" % bad_skip)
check("no heading past level three", not bad_deep,
      "found %s" % bad_deep)
check("no setext headings", not setext, "found %s" % setext)
check("code fences only in docs/SIGNALS-BEAR.md",
      fence_files == FENCE_FILES, "found %s" % sorted(fence_files))
check("code fences paired and untagged", not bad_fence,
      "found %s" % bad_fence)
check("no bracket links in tracked markdown", not links,
      "found %s" % links)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/markdown_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/markdown_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
