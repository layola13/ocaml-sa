#!/usr/bin/env python3
"""Audit: the OCaml vexillology library surface.

No earlier audit pinned the established vexillology
library surface (found 2026-12-29): flag design and
construction sheets, ensign/pennant/burgee vocabularies,
hoist/fly geometry, flag etiquette and protocol, and
signal-flag codes are how flag software is written, and
a user project written against one of them has no step
here; the heraldry audit pins the coat-of-arms surface
(including banneret/gonfalon/canton/saltire, avoided
here), the genealogy audit pins family history and the
archaeology audit pins excavation, none pins flags.
Census: all 443 tracked .ml name none of the 214
vexillology words below, quoted or bare; the ambiguous
words appear only exactly as censused -- flag/standard/
colour/color/cross only compiler, build and vendored
senses -- and no tracked vexillology-token path exists
besides this audit. The surface here is the vendored
stdlib core plus the SA extern host contract;
vexillology tooling is the host side of the contract,
deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent vexillology-library names appear nowhere
  in any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked vexillology-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_vexillology_library_surface_audit.py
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

ZERO_WORDS = ['vexillology', 'vexillologist', 'vexillological', 'flagpole', 'flagstaff', 'ensign', 'pennant', 'burgee', 'guidon', 'vexillum', 'vexilla', 'labarum', 'oriflamme', 'standard_bearer', 'colour_party', 'flag_bearer', 'hoist', 'fly', 'canton_flag', 'defacement', 'defaced_flag', 'national_flag', 'civil_flag', 'state_flag', 'naval_ensign', 'jack_flag', 'union_jack', 'red_ensign', 'blue_ensign', 'white_ensign', 'ensign_staff', 'halyard', 'flag_hoist', 'half_mast', 'half_staff', 'mourning_flag', 'flag_etiquette', 'flag_code', 'flag_protocol', 'flag_desecration', 'flag_burning', 'flag_folding', 'triangular_fold', 'flag_disposal', 'flag_retirement', 'flag_ceremony', 'raising_the_flag', 'lowering_the_flag', 'striking_the_colours', 'dipping_the_flag', 'salute_flag', 'flag_salute', 'signal_flag', 'semaphore_flag', 'code_flag', 'alphabet_flag', 'numeral_flag', 'substitute_flag', 'answering_pennant', 'international_code_of_signals', 'ics_flag', 'maritime_signal_flag', 'naval_signal_flag', 'racing_flag', 'starting_flag', 'checkered_flag', 'chequered_flag', 'green_flag', 'yellow_flag', 'red_flag_flag', 'black_flag', 'white_flag_flag', 'blue_flag_flag', 'parade_flag', 'processional_flag', 'company_colour', 'regimental_colour', 'kings_colour', 'queens_colour', 'battle_colour', 'colour_sergeant', 'guidon_bearer', 'vexillographer', 'flag_design', 'flag_ratio', 'flag_proportion', 'flag_construction_sheet', 'flag_geometry', 'flag_symbology', 'flag_symbolism', 'flag_history', 'flag_maker', 'flag_manufacturer', 'flag_sewing', 'flag_printing', 'flag_fabric', 'flag_cloth', 'bunting_cloth', 'flag_cloth_spec', 'nylon_flag', 'polyester_flag', 'cotton_flag', 'wool_bunting', 'applique_flag', 'embroidered_flag', 'printed_flag', 'sewn_flag', 'double_sided_flag', 'single_reverse_flag', 'flag_sleeve', 'flag_grommet', 'flag_eyelet', 'flag_clip', 'flag_swivel', 'flag_finial', 'flag_topper', 'eagle_finial', 'spear_finial', 'ball_finial', 'flag_stand', 'flag_base', 'indoor_flag', 'outdoor_flag', 'desk_flag', 'table_flag', 'hand_flag', 'car_flag', 'boat_flag', 'yacht_ensign', 'burgee_staff', 'pennant_staff', 'swallowtail_flag', 'swallow_tailed_flag', 'dovetail_flag', 'triangular_pennant', 'streamer_flag', 'ribbon_streamer', 'battle_streamer', 'campaign_streamer', 'unit_citation_streamer', 'flag_streamer', 'vexillology_society', 'flag_institute', 'flag_museum', 'flag_collection', 'flag_catalog', 'flag_register', 'flag_registry', 'flag_database', 'flag_emoji', 'regional_indicator_flag', 'pride_flag', 'rainbow_flag', 'transgender_flag', 'bisexual_flag', 'pansexual_flag', 'asexual_flag', 'nonbinary_flag', 'lesbian_flag', 'intersex_flag', 'progress_pride_flag', 'pirate_flag', 'jolly_roger', 'skull_and_crossbones', 'surrender_flag', 'truce_flag', 'parley_flag', 'quarantine_flag', 'yellow_jack', 'plague_flag', 'distress_flag', 'upside_down_flag', 'flag_distress_signal', 'anarcho_flag', 'black_red_flag', 'red_black_flag', 'anarcho_syndicalist_flag', 'diagonally_divided_flag', 'horizontally_divided_flag', 'vertically_divided_flag', 'triband', 'tricolour', 'tricolor', 'horizontal_triband', 'vertical_triband', 'nordic_cross_flag', 'scandinavian_cross', 'saltire_flag', 'cross_flag', 'diagonal_cross_flag', 'pall_flag', 'y_shape_flag', 'forked_flag', 'swallowtail_pennant', 'burgee_pennant', 'triangular_burgee', 'rectangular_flag', 'square_flag', 'oblong_flag', 'flag_dimensions', 'flag_measurement', 'flag_specification', 'flag_standard_spec', 'fiaf', 'flag_congress', 'international_congress_of_vexillology', 'banner', 'stripe', 'stripes', 'streamer', 'ribbon', 'pole', 'staff', 'jack']
QUOTED_ZERO = ['"vexillology"', '"ensign"', '"pennant"', '"burgee"', '"flagpole"', '"tricolour"']
WORD_TOTALS = {'flag': 195, 'standard': 44, 'colour': 15, 'color': 10, 'cross': 23}
SELF = "scripts/ocaml_vexillology_library_surface_audit.py"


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
check("absent vexillology-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent vexillology-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"vexillology|ensign|pennant|burgee|flagpole|tricolour", p.lower())
    and p != SELF)
check("no tracked vexillology-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
