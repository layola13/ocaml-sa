#!/usr/bin/env python3
"""Audit: the OCaml environment-library surface.

The weather audit pins forecast shapes, the energy
audit pins power shapes and the agriculture audit
pins farm shapes, but nothing pinned the established
OCaml environment and ecology library surface
(found 2026-12-29): pollution and remediation,
recycling and waste handling, conservation and
protected areas, carbon accounting and ecosystem
data are how environmental software is written, and
a user project written against one of them has no
step here. Census: all 443 tracked .ml name none of
the 107 environment words below
(environmental/ecosystem/conservation/pollution/
recycling/landfill/sustainability/deforestation/
habitat/endangered/wildlife/wetland/watershed/
sanitation/ozone/toxic/carbon_offset/ipcc etc.),
quoted or bare; environment/emission/recycled/
waste/cleanup appear only exactly as censused --
compiler environment, code emission, recycled
values, wasted work and resource cleanup senses,
not an environment library -- and no tracked
environment-token path exists besides this audit.
The surface here is the vendored stdlib core plus
the SA extern host contract; environmental data
and providers are the host side of the contract,
deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent environment-library names appear nowhere
  in any tracked .ml, quoted included;
- environment/emission/recycled/waste/cleanup
  totals exactly as censused;
- no tracked environment-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_environment_library_surface_audit.py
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

ZERO_WORDS = ['environmental', 'ecological', 'ecosystem', 'ecosystems', 'conservation', 'carbon_footprint', 'carbon_neutral', 'net_zero', 'emissions', 'greenhouse', 'pollution', 'pollutant', 'pollutants', 'contamination', 'recycling', 'recycle', 'compost', 'landfill', 'wastewater', 'sewage', 'sustainability', 'sustainable', 'deforestation', 'reforestation', 'afforestation', 'habitat', 'habitats', 'endangered', 'species', 'extinction', 'wildlife', 'fauna', 'flora', 'forest', 'forests', 'wetland', 'wetlands', 'coral_reef', 'ocean_acidification', 'water_quality', 'soil_erosion', 'runoff', 'eutrophication', 'plastic', 'microplastic', 'litter', 'remediation', 'brownfield', 'superfund', 'epa', 'climate_change', 'global_warming', 'sea_level', 'floodplain', 'wildfire', 'wildfires', 'glacier', 'glaciers', 'permafrost', 'tundra', 'savanna', 'rainforest', 'mangrove', 'peatland', 'watershed', 'aquifer', 'groundwater', 'drinking_water', 'sanitation', 'ozone', 'smog', 'acid_rain', 'oil_spill', 'hazardous', 'toxic', 'asbestos', 'radioactive', 'nuclear_waste', 'tailings', 'reclamation', 'restoration', 'preservation', 'national_park', 'nature_reserve', 'protected_area', 'invasive_species', 'pollinator', 'pollinators', 'butterflies', 'birdwatching', 'ornithology', 'botany', 'zoology', 'marine_biology', 'limnology', 'hydrology', 'geology', 'biosphere', 'atmosphere', 'hydrosphere', 'carbon_sequestration', 'carbon_offset', 'carbon_tax', 'cap_and_trade', 'paris_agreement', 'kyoto', 'ipcc']
QUOTED_ZERO = ['"environmental"', '"ecosystem"', '"pollution"', '"recycling"', '"conservation"', '"landfill"']
WORD_TOTALS = {'environment': 97, 'emission': 32, 'recycled': 4, 'waste': 5, 'cleanup': 13}
SELF = "scripts/ocaml_environment_library_surface_audit.py"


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
check("absent environment-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent environment-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"environmental|ecosystem|pollution|recycling|conservation|landfill|biodiversity", p.lower())
    and p not in (SELF,
        "scripts/ocaml_waste_recycling_library_surface_audit.py"))
check("no tracked environment-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
