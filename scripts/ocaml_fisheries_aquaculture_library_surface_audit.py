#!/usr/bin/env python3
"""Audit: the OCaml fisheries/aquaculture library surface.

No earlier audit pinned the established fisheries and
aquaculture library surface (found 2026-12-29):
capture fishing, fish farming, hatcheries, quotas and
seafood handling are how fisheries software is written,
and a user project written against one of them has no
step here; the agriculture audit pins the farming
surface (only the single words aquaculture/fishery/
fisheries there, avoided here), the food_restaurant
audit pins the dining surface and the biology_genomics
audit pins the biology surface, none pins the
fisheries/aquaculture surface. Census: all 443
tracked .ml name none of the 300 fisheries words below
(fisherman/fishing/angler/trawler/longline/seine/
gillnet/hatchery/fish_farm/broodstock/fry/fingerling/
smolt/roe/shrimp/lobster/oyster/seaweed/kelp/salmon/
tuna/bycatch/overfishing/fish_stock/marine_reserve/
closed_season/seafood/aerator/dissolved_oxygen/
pellet_feed/sea_lice/fish_ladder/estuary/telemetry/
otolith/cpue/codend/mesh_size/turtle_excluder/
pot_trap/cast_net/live_bait/fly_tying/waders/skiff/
outboard_motor/livewell/downrigger/jigging/
ice_fishing/mangrove/seagrass/intertidal/benthic/
pelagic/eutrophication/hypoxia/algal_bloom/
depuration/fish/cage/pond/tank/vessel/ocean/sea/
marine/river/lake/water/tide/salinity/oxygen/algae/
species/habitat/harvest/market/permit/larva/egg/
embryo/disease/parasite/vaccine/sediment/nutrient
etc.), quoted or bare; the ambiguous words appear
only exactly as censused -- spawn/spawning only
process spawning, quota only build/memory quotas,
feeding/tagging/popping/net/trap/traps/feed/catch/
catches/landing/ship/ships/stream/current/wave/
depth/migration/yield/license/hatch/escape/waste/
pot/scale/tags only compiler and vendored senses --
and no tracked fisheries-token path exists besides
this audit. The surface here is the vendored stdlib
core plus the SA extern host contract; fisheries
tooling is the host side of the contract, deliberately.
That shape should change only deliberately, not drift
in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent fisheries-library names appear nowhere in
  any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked fisheries-token path besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_fisheries_aquaculture_library_surface_audit.py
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

ZERO_WORDS = ['fisherman', 'fishermen', 'fishing', 'angler', 'angling', 'trawler', 'trawling', 'longline', 'purse_seine', 'seine', 'gillnet', 'driftnet', 'fishnet', 'netting', 'harpoon', 'spearfishing', 'fly_fishing', 'bait', 'lure', 'tackle', 'rod', 'reel', 'hook', 'line_sink', 'sinker', 'bobber', 'creel', 'waders', 'hatchery', 'fish_farm', 'fishpond', 'pond_culture', 'cage_culture', 'pen_culture', 'raceway', 'recirculating_aquaculture', 'ras', 'broodstock', 'fry', 'fingerling', 'smolt', 'alevin', 'roe', 'caviar', 'fishmeal', 'fish_oil', 'krill', 'plankton', 'shrimp', 'prawn', 'crab', 'lobster', 'oyster', 'mussel', 'clam', 'scallop', 'abalone', 'seaweed', 'kelp', 'algae_culture', 'tilapia', 'salmon', 'trout', 'catfish', 'carp', 'bass', 'cod', 'tuna', 'herring', 'sardine', 'anchovy', 'mackerel', 'halibut', 'catch_limit', 'total_allowable_catch', 'bycatch', 'discard', 'overfishing', 'fish_stock', 'stock_assessment', 'marine_reserve', 'no_take_zone', 'closed_season', 'size_limit', 'creel_limit', 'bag_limit', 'fishing_license', 'fishing_permit', 'vessel_monitoring', 'vms', 'ais_transponder', 'observer_program', 'seafood', 'traceability', 'cold_chain', 'icing', 'freezing_at_sea', 'live_well', 'aerator', 'aeration', 'dissolved_oxygen', 'water_quality', 'ammonia', 'nitrite', 'pellet_feed', 'feed_conversion', 'fcr', 'stocking_density', 'disease_parasite', 'sea_lice', 'delousing', 'vaccination', 'broodstock_management', 'selective_breeding', 'triploid', 'monosex', 'sex_reversal', 'hormone_treatment', 'effluent', 'nutrient_loading', 'benthic_impact', 'escapee', 'genetic_introgression', 'wild_salmon', 'river_restoration', 'fish_passage', 'fish_ladder', 'dam_removal', 'habitat_restoration', 'estuary', 'nursery_ground', 'spawning_ground', 'migration_corridor', 'telemetry', 'acoustic_tag', 'pit_tag', 'otolith', 'scale_ageing', 'length_frequency', 'catch_per_unit_effort', 'cpue', 'survey_trawl', 'acoustic_survey', 'echo_sounder', 'sonar_fish_finder', 'gps_plotter', 'chartplotter', 'winch_drum', 'trawl_door', 'otter_board', 'codend', 'mesh_size', 'diamond_mesh', 'square_mesh', 'escape_panel', 'turtle_excluder', 'ted', 'bycatch_reduction_device', 'brd', 'longline_set', 'pot_trap', 'crab_pot', 'lobster_trap', 'eel_trap', 'fyke_net', 'cast_net', 'dip_net', 'gaff', 'landing_net', 'stringer', 'live_bait', 'chum_bag', 'burley', 'berley', 'groundbait', 'boilie', 'carp_bait', 'fly_tying', 'dry_fly', 'wet_fly', 'nymph_fly', 'streamer_fly', 'tippet', 'leader_line', 'fly_line', 'backing_line', 'wading_boots', 'chest_waders', 'float_tube', 'kick_boat', 'bass_boat', 'center_console', 'skiff', 'dory', 'dinghy', 'outboard_motor', 'trolling_motor', 'depth_finder', 'fish_finder', 'livewell', 'baitwell', 'rod_holder', 'downrigger', 'planer_board', 'outrigger', 'kite_fishing', 'deep_dropping', 'jigging', 'trolling_casting', 'surf_casting', 'ice_fishing', 'spear_gun', 'freediving', 'scuba_harvest', 'abalone_diving', 'urchin_diving', 'geoduck', 'clam_digging', 'oyster_reef', 'reef_restoration', 'mangrove', 'seagrass', 'salt_marsh', 'tidal_flat', 'intertidal', 'subtidal', 'benthic', 'pelagic', 'demersal', 'littoral', 'limnetic', 'profundal', 'eutrophication', 'hypoxia', 'algal_bloom', 'red_tide', 'harmful_algal_bloom', 'shellfish_toxin', 'paralytic_shellfish_poisoning', 'vibrio', 'norovirus', 'depuration', 'relaying', 'shellfish_sanitation', 'growing_area', 'classification_area', 'prohibited_area', 'conditionally_approved', 'restricted_area', 'fish', 'cage', 'pond', 'tank', 'vessel', 'boat', 'ocean', 'sea', 'marine', 'coastal', 'river', 'lake', 'water', 'tide', 'temperature', 'salinity', 'oxygen', 'algae', 'bloom', 'species', 'habitat', 'survival', 'mortality', 'recruitment', 'harvest', 'market', 'permit', 'regulation', 'conservation', 'restoration', 'monitoring', 'sex', 'male', 'female', 'juvenile', 'adult', 'larva', 'larvae', 'egg', 'eggs', 'embryo', 'embryos', 'disease', 'parasite', 'vaccine', 'sediment', 'nutrient', 'carbon', 'nitrogen', 'phosphorus', 'discharge']
QUOTED_ZERO = ['"fisherman"', '"hatchery"', '"broodstock"', '"bycatch"', '"seafood"', '"estuary"']
WORD_TOTALS = {'spawn': 70, 'spawning': 3, 'quota': 7, 'feeding': 3, 'tagging': 4, 'popping': 1, 'net': 5, 'trap': 7, 'traps': 4, 'feed': 6, 'catch': 20, 'catches': 19, 'landing': 8, 'ship': 2, 'ships': 5, 'stream': 37, 'current': 104, 'wave': 1, 'depth': 33, 'migration': 9, 'yield': 10, 'license': 1, 'hatch': 1, 'escape': 20, 'waste': 5, 'pot': 4, 'scale': 72, 'tags': 59}
SELF = "scripts/ocaml_fisheries_aquaculture_library_surface_audit.py"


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
check("absent fisheries-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent fisheries-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"fisheries|aquaculture|hatchery|broodstock|bycatch|seafood", p.lower())
    and p != SELF)
check("no tracked fisheries-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
