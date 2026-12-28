#!/usr/bin/env python3
"""Audit: docs/DESIGN.md's roadmap does not claim landed work is unbuilt.

README sends readers to docs/DESIGN.md for positioning and the
roadmap. But the roadmap heading kept its day-one wording (found
2026-12-28): none of it implemented yet, basic syntax first, then
the standard library -- while its own items are marked done, and
the items contradict each other: item 1 is done yet still missing
cyclic values (README's feature section claims let rec cyclic
values), item 5 refuses float arrays by name pending the float
section (item 6 lands them unboxed, tag 254), item 7 refuses
functors loudly for a later section (item 8 lands them), and the
four standard-library tiers carry no done marker at all though
Printf, Map/Set and the IO surface shipped long ago. A reader
following the roadmap concludes the language core and stdlib are
still unbuilt.

Pinned, 2026-12-28:
- the roadmap heading claims the landed state, never the
  none-implemented wording, and points at README's feature
  section as the current surface;
- no item still claims cyclic values, float arrays or functors
  are missing or refused;
- each standard-library tier is marked done;
- README's feature section still claims cyclic values, functors
  and objects/classes, so the design page cannot drift ahead of
  the shipped surface either.

Run: python3 scripts/design_roadmap_claim_audit.py
"""
import os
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


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


design = read("docs/DESIGN.md")
check("roadmap heading does not claim nothing is implemented",
      "都还没实现" not in design)
check("roadmap heading claims the landed state",
      "## 路线图（基础语法与标准库已落地" in design)
check("roadmap points at README as the current surface",
      "当前面以 README" in design)
check("no item still misses cyclic values",
      "还差环值" not in design)
check("no item still refuses float arrays by name",
      "浮点数组 tag 254 按名字拒绝" not in design)
check("no item still refuses functors for a later section",
      "响亮拒绝留后面的节" not in design)
for tier in ("1. Stdlib 本体（完成）", "2. List、String（完成）",
             "3. Hashtbl、Map（完成）", "4. IO 和系统面（完成）"):
    check("stdlib tier marked done: %s" % tier, tier in design)

readme = read("README.md")
check("README still claims cyclic values", "let rec 的环值" in readme)
check("README still claims functors and objects",
      "函子、递归模块、第一类模块、对象和类" in readme)
check("README still routes readers to DESIGN",
      "docs/DESIGN.md" in readme)

print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
