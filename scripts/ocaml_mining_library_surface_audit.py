#!/usr/bin/env python3
"""Audit: the OCaml mining library surface.

No earlier audit pinned the established mining
library surface (found 2026-12-29): extraction,
mineral processing, smelting, tailings and mining
rights are how mining software is written, and a
user project written against one of them has no
step here; the energy audit pins the energy surface
and construction/manufacturing/logistics pin their
own, none pins the mining surface. Census: all 443
tracked .ml name none of the 112 mining words below
(mining/miner/mineral/ore/excavation/drill/
blasting/quarry/shaft/open_pit/tailings/slag/
smelting/refinery/beneficiation/flotation/
leaching/iron_ore/bauxite/rare_earth/gemstone/
limestone/granite/marble/pit/vein/lode/deposit/
assay/geology/geotechnical/borehole/prospecting/
mining_claim/concession/royalty/reclamation/
haulage/dragline/crushing/grinding/concentrator/
tailings_dam/subsidence/strata/ore_body/
overburden/gold/coal/copper/lithium/diamond/sand/
gravel/rock/tunnel/bench/mill/shovel etc.), quoted
or bare; the ambiguous words appear only exactly
as censused -- mine only the possessive/compiler
sense, seam/seams only code seams, reserve/reserves
only capacity reservation, aggregate/core/fault/
loader/waste/claim only compiler and vendored
senses -- and no tracked mining-token path exists
besides this audit. The surface here is the
vendored stdlib core plus the SA extern host
contract; mining tooling is the host side of the
contract, deliberately. That shape should change
only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent mining-library names appear nowhere in
  any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked mining-token path besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_mining_library_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BIN_ML = ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"]
STDLIB_ML = [
    "stdlib/arg.ml", "stdlib/array.ml", "stdlib/atomic.ml",
    "stdlib/bool.ml", "stdlib/buffer.ml", "stdlib/bytes.ml",
    "stdlib/camlinternalAtomic.ml", "stdlib/camlinternalFormat.ml", "stdlib/camlinternalFormatBasics.ml",
    "stdlib/char.ml", "stdlib/condition.ml", "stdlib/ephemeron.ml",
    "stdlib/event.ml", "stdlib/filename.ml", "stdlib/format.ml",
    "stdlib/fun.ml", "stdlib/hashtbl.ml", "stdlib/in_channel.ml",
    "stdlib/int.ml", "stdlib/list.ml", "stdlib/map.ml",
    "stdlib/marshal.ml", "stdlib/mutex.ml", "stdlib/obj.ml",
    "stdlib/option.ml", "stdlib/out_channel.ml", "stdlib/printexc.ml",
    "stdlib/printf.ml", "stdlib/queue.ml", "stdlib/random.ml",
    "stdlib/result.ml", "stdlib/scanf.ml", "stdlib/semaphore.ml",
    "stdlib/seq.ml", "stdlib/set.ml", "stdlib/stack.ml",
    "stdlib/string.ml", "stdlib/thread.ml", "stdlib/uchar.ml",
    "stdlib/unix.ml", "stdlib/weak.ml",
]

ZERO_WORDS = ['mining', 'miner', 'miners', 'mineral', 'minerals', 'ore', 'ores', 'excavation', 'excavator', 'drill', 'drilling', 'blasting', 'quarry', 'quarrying', 'shaft', 'shafts', 'tunnel_mining', 'underground_mining', 'open_pit', 'strip_mining', 'placer', 'tailings', 'slag', 'smelting', 'smelter', 'refinery', 'refining', 'beneficiation', 'flotation', 'leaching', 'heap_leaching', 'cyanide', 'gold_mining', 'coal_mining', 'copper_mining', 'iron_ore', 'bauxite', 'lithium_mining', 'rare_earth', 'uranium_mining', 'diamond_mining', 'gemstone', 'quarried', 'limestone', 'granite', 'marble', 'sand_gravel', 'pit', 'pits', 'vein', 'veins', 'lode', 'deposit', 'deposits', 'assay', 'assaying', 'geologist', 'geology', 'geotechnical', 'borehole', 'boreholes', 'core_sample', 'drill_core', 'mineral_exploration', 'prospecting', 'prospector', 'claim_staking', 'mining_claim', 'concession', 'concessions', 'royalty', 'royalties', 'reclamation', 'mine_closure', 'hoist', 'hoisting', 'haulage', 'haul_truck', 'dragline', 'conveyor_belt', 'crushing', 'crusher', 'grinding', 'concentrator', 'thickener', 'tailings_dam', 'acid_mine_drainage', 'rock_burst', 'subsidence', 'strata', 'stratum', 'ore_body', 'grade_tonnage', 'cut_off_grade', 'pit_slope', 'highwall', 'lowwall', 'waste_rock', 'overburden', 'spoil_heap', 'gold', 'coal', 'copper', 'lithium', 'diamond', 'sand', 'gravel', 'rock', 'tunnel', 'bench', 'mill', 'shovel']
QUOTED_ZERO = ['"mining"', '"mineral"', '"quarry"', '"tailings"', '"smelting"', '"borehole"']
WORD_TOTALS = {'aggregate': 3, 'claim': 9, 'core': 21, 'fault': 2, 'loader': 1, 'mine': 53, 'reserve': 14, 'reserves': 1, 'seam': 13, 'seams': 4, 'waste': 5}
SELF = "scripts/ocaml_mining_library_surface_audit.py"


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


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
stdlib_ml = sorted(p for p in tracked
                   if p.startswith("stdlib/")
                   and p.endswith(".ml"))
check("vendored stdlib .ml set exactly as censused",
      stdlib_ml == STDLIB_ML, str(stdlib_ml))
all_ml = [p for p in tracked if p.endswith(".ml")]
texts = {p: read_text(p) for p in all_ml}
zero_hits = collections.Counter()
for word in ZERO_WORDS:
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + word] += n
check("absent mining-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent mining-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"mining|mineral|quarry|excavat|smelt|tailings|borehole", p.lower())
    and p != SELF)
check("no tracked mining-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
