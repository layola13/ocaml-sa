#!/usr/bin/env python3
"""Audit: the OCaml archaeology library surface.

No earlier audit pinned the established archaeology
library surface (found 2026-12-29): stratigraphy and
context recording, Harris-matrix phasing, radiocarbon
and isotope dating, finds processing, geophysics and
heritage-asset registers are how excavation and
post-excavation software is written, and a user project
written against one of them has no step here; the
biology audit already pins archaeology/archaeological/
artifacts/fossil/fossils/paleontology/museum/archive,
the construction and mining audits pin excavation (and
mining stratum/strata/smelting/slag), forestry pins
dendrochronology, fashion pins brooch and photography
pins aerial_photography -- all avoided here -- and the
genealogy audit pins the family-history surface, none
pins the archaeology surface. Census: all 443 tracked
.ml name none of the 260 archaeology words below, quoted
or bare; the ambiguous words appear only exactly as
censused -- artifact/feature/survey/bone/sample/finds/
layer/context/plan/phase/site/section only compiler,
build and vendored senses -- and no tracked
archaeology-token path exists besides this audit. The
surface here is the vendored stdlib core plus the SA
extern host contract; archaeology tooling is the host
side of the contract, deliberately. That shape should
change only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent archaeology-library names appear nowhere
  in any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked archaeology-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_archaeology_library_surface_audit.py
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

ZERO_WORDS = ['archaeologist', 'excavate', 'artefact', 'stratigraphy', 'radiocarbon', 'carbon_dating', 'pottery', 'shard', 'sherd', 'lithic', 'flint', 'obsidian', 'microlith', 'handaxe', 'biface', 'tumulus', 'barrow', 'cairn', 'dolmen', 'menhir', 'megalith', 'henge', 'hillfort', 'settlement', 'prehistoric', 'neolithic', 'mesolithic', 'paleolithic', 'bronze_age', 'iron_age', 'stone_age', 'hominid', 'neanderthal', 'denisovan', 'australopithecus', 'palaeontology', 'dinosaur', 'trilobite', 'ammonite', 'amber', 'coprolite', 'petroglyph', 'pictograph', 'rock_art', 'cave_painting', 'burial_mound', 'grave_goods', 'hoard', 'midden', 'shell_midden', 'bone_tool', 'antler', 'ivory_carving', 'kiln', 'crucible', 'quern', 'grinding_stone', 'loom_weight', 'spindle_whorl', 'fibula', 'torc', 'armlet', 'beadwork', 'amber_bead', 'jet_bead', 'coin_hoard', 'denarius', 'sestertius', 'amphora', 'amphorae', 'terra_sigillata', 'samian', 'ware_glaze', 'roman_villa', 'mosaic_floor', 'hypocaust', 'bathhouse', 'aqueduct', 'villa_rustica', 'forum_basilica', 'temple_precinct', 'sanctuary_deposit', 'votive_offering', 'votive', 'votives', 'pilgrim_badge', 'reliquary', 'shrine', 'monastery_abbey', 'priory', 'grange', 'tithe_barn', 'manor_house', 'castle_motte', 'motte_and_bailey', 'keep_tower', 'drawbridge', 'portcullis', 'moat_ditch', 'earthwork', 'rampart', 'palisade', 'ditch_fill', 'pit_fill', 'posthole', 'stakehole', 'hearth_pit', 'oven_pit', 'well_shaft', 'cistern', 'cesspit', 'garderobe', 'midden_heap', 'fieldwalking', 'geophysics', 'magnetometry', 'resistivity_survey', 'ground_penetrating_radar', 'lidar_survey', 'cropmark', 'soilmark', 'parch_mark', 'ring_ditch', 'enclosure_ditch', 'cursus', 'causewayed_enclosure', 'long_barrow', 'round_barrow', 'chambered_tomb', 'passage_grave', 'court_tomb', 'wedge_tomb', 'portal_tomb', 'stone_circle', 'stone_row', 'standing_stone', 'recumbent_stone', 'cup_mark', 'cup_and_ring', 'rock_carving', 'ogham', 'runestone', 'rune_stone', 'inscription_epigraphy', 'epigraphy', 'numismatics', 'coin_die', 'mint_mark', 'moneyer', 'die_link', 'hoard_deposit', 'treasure_trove', 'portable_antiquities', 'finds_liaison', 'heritage_asset', 'scheduled_monument', 'listed_building', 'conservation_area', 'excavation_report', 'site_archive', 'context_record', 'context_sheet', 'harris_matrix', 'phasing_matrix', 'single_context', 'total_station', 'theodolite_survey', 'site_grid', 'trench_section', 'section_drawing', 'plan_drawing', 'finds_tray', 'finds_processing', 'wet_sieving', 'dry_sieving', 'flotation_sample', 'environmental_sample', 'pollen_sample', 'charcoal_sample', 'bone_sample', 'soil_sample', 'micromorphology', 'phytolith', 'starch_grain', 'residue_analysis', 'lipid_analysis', 'isotope_analysis', 'strontium_isotope', 'oxygen_isotope', 'ancient_dna', 'archaeogenetics', 'zooarchaeology', 'archaeozoology', 'archaeobotany', 'paleoethnobotany', 'anthracology', 'malacology', 'osteology', 'human_remains', 'cremated_bone', 'inhumation', 'cremation_burial', 'urn_burial', 'cist_burial', 'pit_burial', 'flexed_burial', 'crouched_burial', 'extended_burial', 'supine_burial', 'prone_burial', 'decapitated_burial', 'mass_grave', 'war_grave', 'battlefield_archaeology', 'conflict_archaeology', 'maritime_archaeology', 'underwater_archaeology', 'shipwreck', 'wreck_site', 'harbour_works', 'fish_trap', 'weir_structure', 'mill_pond', 'leat_channel', 'canal_lock', 'towpath', 'bridge_pier', 'ford_crossing', 'hollow_way', 'drove_road', 'trackway', 'corduroy_road', 'brushwood_trackway', 'crannog', 'lake_dwelling', 'pile_dwelling', 'terp_mound', 'tell_mound', 'mound_excavation', 'acropolis', 'agora', 'necropolis', 'catacomb_gallery', 'columbarium', 'ossuary', 'charnel_house', 'crypt_chamber', 'trench', 'stone', 'coin', 'roman', 'medieval', 'ancient', 'heritage', 'period', 'culture', 'industry', 'assemblage', 'ceramic', 'glass']
QUOTED_ZERO = ['"archaeologist"', '"stratigraphy"', '"radiocarbon"', '"neolithic"', '"harris_matrix"', '"numismatics"']
WORD_TOTALS = {'artifact': 1, 'feature': 1, 'survey': 1, 'bone': 9, 'sample': 12, 'finds': 18, 'layer': 34, 'context': 43, 'plan': 51, 'phase': 89, 'site': 105, 'section': 111}
SELF = "scripts/ocaml_archaeology_library_surface_audit.py"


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
check("absent archaeology-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent archaeology-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"archaeology|excavation|stratigraphy|radiocarbon|neolithic|harris_matrix", p.lower())
    and p != SELF)
check("no tracked archaeology-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
