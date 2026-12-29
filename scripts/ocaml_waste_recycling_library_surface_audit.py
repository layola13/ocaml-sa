#!/usr/bin/env python3
"""Audit: the OCaml waste/recycling library surface.

No earlier audit pinned the established waste-management
and recycling library surface (found 2026-12-29):
collection routes, material recovery, composting,
landfill/incineration operations, hazardous and medical
waste manifests, wastewater utilities and circular-economy
tooling are how waste software is written, and a user
project written against one of them has no step here; the
environment audit pins the environment surface (recycling/
recycle/landfill/compost/wastewater/sewage/sanitation/
litter single words there, avoided here), the logistics
audit pins the logistics surface and the manufacturing
audit pins the manufacturing surface, none pins the
waste/recycling surface. Census: all 443 tracked .ml
name none of the 164 waste/recycling words below
(composting/incinerator/incineration/trash/rubbish/dumpster/curbside/segregation/hazardous_waste/medical_waste/electronic_waste/ewaste/e_waste/municipal_solid_waste/solid_waste/waste_management/waste_disposal/waste_collection/garbage_collection/trash_collection/recycling_center/recycling_bin/recycling_plant/material_recovery/mrf/transfer_station/landfill_gas/leachate/anaerobic_digestion/biogas/food_waste/organic_waste/yard_waste/green_waste/compost_bin/worm_bin/vermicompost/bokashi/plastic_recycling/glass_recycling/paper_recycling/metal_recycling/aluminum_can/scrap_metal/scrap_yard/junkyard/salvage/demolition_waste/construction_waste/rubble/debris/asbestos_removal/lead_abatement/soil_remediation/groundwater_remediation/bioremediation/oil_spill_cleanup/chemical_waste/toxic_waste/radioactive_waste etc.),
quoted or bare; the ambiguous words appear only exactly
as censused -- garbage only the GC sense, refuse only
the verb, sorting only list sorting and a corpus
comment, waste already pinned by the environment audit
and avoided here -- and no tracked waste-recycling-token
path exists besides this audit. The surface here is the
vendored stdlib core plus the SA extern host contract;
waste tooling is the host side of the contract,
deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent waste-recycling-library names appear nowhere
  in any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked waste-recycling-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_waste_recycling_library_surface_audit.py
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

ZERO_WORDS = ['composting', 'incinerator', 'incineration', 'trash', 'rubbish', 'dumpster', 'curbside', 'segregation', 'hazardous_waste', 'medical_waste', 'electronic_waste', 'ewaste', 'e_waste', 'municipal_solid_waste', 'solid_waste', 'waste_management', 'waste_disposal', 'waste_collection', 'garbage_collection', 'trash_collection', 'recycling_center', 'recycling_bin', 'recycling_plant', 'material_recovery', 'mrf', 'transfer_station', 'landfill_gas', 'leachate', 'anaerobic_digestion', 'biogas', 'food_waste', 'organic_waste', 'yard_waste', 'green_waste', 'compost_bin', 'worm_bin', 'vermicompost', 'bokashi', 'plastic_recycling', 'glass_recycling', 'paper_recycling', 'metal_recycling', 'aluminum_can', 'scrap_metal', 'scrap_yard', 'junkyard', 'salvage', 'demolition_waste', 'construction_waste', 'rubble', 'debris', 'asbestos_removal', 'lead_abatement', 'soil_remediation', 'groundwater_remediation', 'bioremediation', 'oil_spill_cleanup', 'chemical_waste', 'toxic_waste', 'radioactive_waste', 'waste_water', 'sewerage', 'septic_tank', 'grease_trap', 'stormwater', 'runoff_retention', 'biosolids', 'sludge', 'dewatering', 'digester', 'clarifier', 'trickling_filter', 'activated_sludge', 'membrane_bioreactor', 'reverse_osmosis_desalination', 'water_treatment', 'potable_water', 'water_utility', 'sewer_utility', 'sanitation_worker', 'street_sweeping', 'littering', 'illegal_dumping', 'fly_tipping', 'bulky_waste', 'white_goods', 'mattress_recycling', 'textile_recycling', 'clothing_donation', 'bottle_deposit', 'deposit_return', 'container_deposit', 'reverse_vending', 'single_stream', 'dual_stream', 'source_separation', 'waste_audit', 'waste_diversion', 'zero_waste', 'circular_economy', 'upcycling', 'downcycling', 'reuse_center', 'repair_cafe', 'freecycle', 'ewaste_recycling', 'battery_recycling', 'tire_recycling', 'oil_recycling', 'paint_recycling', 'fluorescent_lamp', 'mercury_waste', 'sharps_container', 'biohazard_waste', 'pathological_waste', 'pharmaceutical_waste', 'chemotherapy_waste', 'autoclave_sterilization', 'waste_manifest', 'manifest_tracking', 'cradle_to_grave', 'rcra', 'landfill_liner', 'landfill_cap', 'groundwater_monitoring', 'methane_capture', 'flare_stack', 'waste_to_energy', 'refuse_derived_fuel', 'rdf', 'pellet_fuel', 'pyrolysis', 'gasification', 'plasma_arc', 'torrefaction', 'hydrothermal_liquefaction', 'black_soldier_fly_larvae', 'insect_protein_waste', 'spent_grain', 'whey_permeate', 'rendering_plant', 'tallow', 'bone_meal', 'blood_meal', 'feather_meal', 'fish_meal', 'manure_management', 'slurry_pit', 'lagoon_treatment', 'digestate', 'biochar_production', 'charcoal_kiln', 'wood_waste', 'sawdust_pellet', 'bark_mulch', 'mulch_production', 'chipper_shredder', 'stump_grinding', 'tree_waste', 'leaf_collection', 'christmas_tree_recycling', 'pumpkin_compost', 'coffee_grounds', 'eggshell_compost']
QUOTED_ZERO = ['"composting"', '"incineration"', '"dumpster"', '"leachate"', '"biosolids"', '"upcycling"']
WORD_TOTALS = {'garbage': 45, 'refuse': 26, 'sorting': 3}
SELF = "scripts/ocaml_waste_recycling_library_surface_audit.py"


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
check("absent waste-recycling-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent waste-recycling-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"waste_recycling|composting|incineration|dumpster|leachate|biosolids|upcycling", p.lower())
    and p != SELF)
check("no tracked waste-recycling-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
