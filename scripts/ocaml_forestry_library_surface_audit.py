#!/usr/bin/env python3
"""Audit: the OCaml forestry library surface.

No earlier audit pinned the established forestry
library surface (found 2026-12-29): afforestation,
silviculture, timber harvesting, sawmills and forest
management are how forestry software is written, and
a user project written against one of them has no
step here; the agriculture audit pins the farming
surface and the environment audit pins the ecology
surface (deforestation/watershed already there;
the agriculture audit pins only the single words
forestry/timber/orchard/vineyard, avoided here),
none pins the forestry surface. Census: all 443
tracked .ml name none of the 170 forestry words below
(forester/forest/logging/sawmill/
lumber/afforestation/reforestation/silviculture/
arboriculture/wood/pulp/plantation/canopy/sapling/
seedling/stump/bark/trunk/foliage/pine/oak/spruce/
cedar/bamboo/harvester/feller/skidder/chainsaw/
thinning/clearcut/coppice/pollarding/grafting/
orchards/vineyards/wildfire/prescribed_burn/firebreak/
forest_fire/dendrochronology/tree_ring/biomass/
old_growth/riparian/stumpage/board_foot/cordwood/
firewood/charcoal/woodchip/pellet/resin/turpentine/
lignin/cellulose/xylem/phloem/cambium/heartwood/
sapwood/veneer/plywood/glulam/mass_timber/ranger/
forest_service/national_forest/timberland/woodland/
grove/thicket/underbrush/snag/deadwood/litterfall
etc.), quoted or bare; the ambiguous words appear
only exactly as censused -- tree/trees/branch/
branches/leaf/leaves only AST and compiler senses,
nursery only the GC nursery, pruning/slash/reserve/
reserves/log/root/roots/ring/stand/stands/survey/
inventory/density/height/growth/yield only compiler
and vendored senses -- and no tracked forestry-token
path exists besides this audit. The surface here is
the vendored stdlib core plus the SA extern host
contract; forestry tooling is the host side of the
contract, deliberately. That shape should change
only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent forestry-library names appear nowhere in
  any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked forestry-token path besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_forestry_library_surface_audit.py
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

ZERO_WORDS = ['forester', 'foresters', 'forest', 'forests', 'logging', 'logger', 'loggers', 'sawmill', 'sawmills', 'lumber', 'lumberjack', 'afforestation', 'reforestation', 'silviculture', 'arboriculture', 'arborist', 'wood', 'woods', 'wooden', 'pulp', 'paper_mill', 'plantation', 'plantations', 'canopy', 'understory', 'sapling', 'saplings', 'seedling', 'seedlings', 'stump', 'stumps', 'bark', 'trunk', 'trunks', 'foliage', 'pine', 'pines', 'oak', 'oaks', 'spruce', 'fir', 'cedar', 'redwood', 'sequoia', 'teak', 'mahogany', 'bamboo', 'harvester', 'feller', 'skidder', 'forwarder', 'chainsaw', 'axe', 'axes', 'thinning', 'clearcut', 'clearcutting', 'selective_cutting', 'coppice', 'coppicing', 'pollarding', 'grafting', 'nurseries', 'orchards', 'vineyards', 'wildfire', 'wildfires', 'prescribed_burn', 'firebreak', 'firebreaks', 'forest_fire', 'forest_fires', 'pest', 'pests', 'insecticide', 'herbicide', 'dendrochronology', 'tree_ring', 'tree_rings', 'biomass', 'carbon_sequestration', 'old_growth', 'second_growth', 'riparian', 'habitat_corridor', 'wildlife_corridor', 'biodiversity_loss', 'sustainable_forestry', 'fsc_certified', 'pefc', 'chain_of_custody', 'stumpage', 'board_foot', 'board_feet', 'cordwood', 'firewood', 'charcoal', 'woodchip', 'woodchips', 'pellet', 'pellets', 'bioenergy', 'resin', 'turpentine', 'rosin', 'tannin', 'lignin', 'cellulose', 'hemicellulose', 'xylem', 'phloem', 'cambium', 'heartwood', 'sapwood', 'knots', 'knot', 'grain', 'wood_grain', 'veneer', 'plywood', 'particleboard', 'fiberboard', 'mdf', 'osb', 'glulam', 'cross_laminated_timber', 'clt', 'mass_timber', 'log_home', 'cabin', 'cabins', 'lodge', 'lodges', 'ranger', 'rangers', 'forest_service', 'national_forest', 'state_forest', 'protected_forest', 'conservation_easement', 'timberland', 'woodland', 'woodlands', 'grove', 'groves', 'thicket', 'thickets', 'brush', 'underbrush', 'pile_burn', 'snag', 'snags', 'deadwood', 'coarse_woody_debris', 'litterfall', 'crown', 'crowns', 'plot', 'plots', 'stocking', 'basal_area', 'dbh', 'volume', 'site_index', 'rotation', 'age_class', 'species', 'stand_age', 'logs', 'rings']
QUOTED_ZERO = ['"forester"', '"lumber"', '"sawmill"', '"silviculture"', '"clearcut"', '"woodland"']
WORD_TOTALS = {'branch': 83, 'branches': 16, 'density': 7, 'growth': 16, 'height': 44, 'inventory': 5, 'leaf': 85, 'leaves': 96, 'log': 160, 'nursery': 56, 'pruning': 2, 'reserve': 14, 'reserves': 1, 'ring': 23, 'root': 207, 'roots': 52, 'slash': 3, 'stand': 10, 'stands': 30, 'survey': 1, 'tree': 81, 'trees': 7, 'yield': 10}
SELF = "scripts/ocaml_forestry_library_surface_audit.py"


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
check("absent forestry-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent forestry-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"forestry|timber|sawmill|silviculture|clearcut|woodland", p.lower())
    and p != SELF)
check("no tracked forestry-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
