#!/usr/bin/env python3
"""Audit: the OCaml agriculture-library surface.

The energy audit pins power/energy and the
geospatial audit pins geojson/GDAL, but nothing
pinned the established OCaml agriculture / food
library surface (found 2026-12-29): crops,
irrigation, livestock, farm management and food
supply are how agriculture software is written,
and a user project written against one of them
has no step here. Census: all 443 tracked .ml
name none of the agriculture library words below
(agriculture/farm/irrigation/livestock/harvest/
tractor/fertilizer/pesticide/soil/greenhouse/
cattle/dairy/poultry/wheat/corn/rice/soybean/
vineyard/orchard/pasture/ranch/agronomy/
horticulture/aquaculture/fishery/forestry/
timber/food/recipe/restaurant/grocery/
nutrition/cuisine/chef/diet/organic/vegan/
acre/hectare/animal etc.), quoted or bare;
crop/seed/seeds/kitchen/yield/Yield/yields/
field/Field/fields appear only exactly as
censused -- compiler crop, random seed, kitchen
sink, yield and record-field senses, not an
agriculture library -- and no tracked path
carries an agriculture token besides this audit.
The surface here is the vendored stdlib core
plus the SA extern host contract; agriculture
data is the host side of the contract,
deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent agriculture-library names appear nowhere
  in any tracked .ml, quoted included;
- crop/seed/seeds/kitchen/yield/Yield/yields/
  field/Field/fields totals exactly as censused;
- no tracked agriculture-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_agriculture_library_surface_audit.py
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

ZERO_WORDS = ['agriculture', 'Agriculture', 'agricultural', 'farm', 'Farm', 'farms', 'farming', 'farmer', 'Farmer', 'farmers', 'Crop', 'crops', 'irrigation', 'Irrigation', 'livestock', 'Livestock', 'harvest', 'Harvest', 'harvesting', 'tractor', 'Tractor', 'fertilizer', 'Fertilizer', 'pesticide', 'Pesticide', 'herbicide', 'soil', 'Soil', 'Seed', 'planting', 'greenhouse', 'Greenhouse', 'barn', 'Barn', 'cattle', 'Cattle', 'dairy', 'Dairy', 'poultry', 'Poultry', 'wheat', 'Wheat', 'corn', 'Corn', 'rice', 'Rice', 'soybean', 'Soybean', 'vineyard', 'Vineyard', 'orchard', 'Orchard', 'pasture', 'Pasture', 'ranch', 'Ranch', 'agronomy', 'Agronomy', 'horticulture', 'Horticulture', 'aquaculture', 'Aquaculture', 'fishery', 'Fishery', 'fisheries', 'forestry', 'Forestry', 'timber', 'Timber', 'lumber', 'food', 'Food', 'foods', 'recipe', 'Recipe', 'recipes', 'restaurant', 'Restaurant', 'grocery', 'Grocery', 'supermarket', 'Supermarket', 'nutrition', 'Nutrition', 'calorie', 'calories', 'ingredient', 'ingredients', 'cuisine', 'Cuisine', 'chef', 'Chef', 'baking', 'cooking', 'Kitchen', 'meal', 'meals', 'diet', 'Diet', 'organic', 'Organic', 'vegan', 'Vegan', 'gluten', 'acre', 'acres', 'hectare', 'hectares', 'plant', 'Plant', 'plants', 'animal', 'Animal', 'animals', 'cow', 'cows', 'pig', 'pigs', 'chicken', 'chickens', 'sheep', 'goat', 'goats', 'horse', 'horses']
QUOTED_ZERO = ['"agriculture"', '"farm"', '"livestock"', '"harvest"', '"food"', '"recipe"']
WORD_TOTALS = {'crop': 7, 'seed': 50, 'seeds': 3, 'kitchen': 1, 'yield': 10, 'Yield': 1, 'yields': 1, 'field': 187, 'Field': 1, 'fields': 133}
SELF = "scripts/ocaml_agriculture_library_surface_audit.py"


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
check("absent agriculture-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent agriculture-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"agriculture|farm|livestock|harvest|irrigation|food", p.lower())
    and p not in (SELF,
        "scripts/ocaml_food_restaurant_library_surface_audit.py"))
check("no tracked agriculture-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
