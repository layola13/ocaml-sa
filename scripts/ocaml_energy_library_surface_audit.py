#!/usr/bin/env python3
"""Audit: the OCaml energy-library surface.

The transportation audit pins GTFS/logistics and
the geospatial audit pins geojson/GDAL, but
nothing pinned the established OCaml energy /
power library surface (found 2026-12-29):
solar/wind generation, batteries, the electric
grid, petroleum/gas/coal, nuclear and renewable
energy are how energy software is written, and a
user project written against one of them has no
step here. Census: all 443 tracked .ml name none
of the energy library words below (energy/solar/
photovoltaic/wind/turbine/battery/electricity/
voltage/kilowatt/petroleum/oil/coal/nuclear/
renewable/hydroelectric/geothermal/biomass/
carbon/methane/utility/inverter/charger/
transformer/substation/refinery/uranium/reactor/
smart_meter/tariff/consumption/outage/blackout
etc.), quoted or bare; grid/current/Current/
emission/charging/generator/pipeline/demand/
supply/capacity/load/Load/peak appear only
exactly as censused -- compiler current, code
emission, generator, pipeline, demand-driven
loading and load senses, not an energy library --
and no tracked path carries an energy token
besides this audit. The surface here is the
vendored stdlib core plus the SA extern host
contract; energy data is the host side of the
contract, deliberately. That shape should change
only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent energy-library names appear nowhere in
  any tracked .ml, quoted included;
- grid/current/Current/emission/charging/
  generator/pipeline/demand/supply/capacity/load/
  Load/peak/utilities totals exactly as censused;
- no tracked energy-token path besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_energy_library_surface_audit.py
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

ZERO_WORDS = ['energy', 'Energy', 'solar', 'Solar', 'photovoltaic', 'Photovoltaic', 'wind', 'Wind', 'turbine', 'Turbine', 'turbines', 'battery', 'Battery', 'batteries', 'Batteries', 'Grid', 'electricity', 'Electricity', 'electrical', 'Electrical', 'voltage', 'Voltage', 'kilowatt', 'megawatt', 'gigawatt', 'watt', 'Watt', 'ampere', 'Ampere', 'petroleum', 'Petroleum', 'oil', 'Oil', 'gasoline', 'diesel', 'coal', 'Coal', 'nuclear', 'Nuclear', 'renewable', 'Renewable', 'renewables', 'hydroelectric', 'Hydroelectric', 'geothermal', 'Geothermal', 'biomass', 'Biomass', 'emissions', 'carbon', 'Carbon', 'methane', 'Methane', 'propane', 'natural_gas', 'powerplant', 'power_plant', 'utility', 'Utility',  'inverter', 'Inverter', 'charger', 'Charger', 'Generator', 'transformer', 'Transformer', 'substation', 'Substation', 'transmission', 'Transmission', 'Pipeline', 'refinery', 'Refinery', 'drilling', 'offshore', 'onshore', 'fracking', 'uranium', 'Uranium', 'plutonium', 'reactor', 'Reactor', 'solar_panel', 'smart_meter', 'meter', 'Meter', 'tariff', 'Tariff', 'consumption', 'Consumption', 'Demand', 'Supply', 'Capacity', 'Peak', 'outage', 'Outage', 'blackout', 'Blackout', 'hydro', 'Hydro', 'hydrogen', 'Hydrogen', 'fuel_cell', 'wind_farm', 'power_grid', 'electric_vehicle']
QUOTED_ZERO = ['"energy"', '"solar"', '"battery"', '"nuclear"', '"petroleum"', '"renewable"']
WORD_TOTALS = {'grid': 5, 'current': 104, 'Current': 2, 'emission': 32, 'charging': 1, 'generator': 47, 'pipeline': 15, 'demand': 6, 'supply': 2, 'capacity': 12, 'load': 1295, 'Load': 1, 'peak': 16, 'utilities': 2}
SELF = "scripts/ocaml_energy_library_surface_audit.py"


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
check("absent energy-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent energy-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"energy|solar|battery|electric|petroleum|nuclear|renewable|power_grid|wind_farm", p.lower())
    and p != SELF)
check("no tracked energy-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
