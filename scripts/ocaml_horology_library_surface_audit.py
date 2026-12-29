#!/usr/bin/env python3
"""Audit: the OCaml horology library surface.

No earlier audit pinned the established horology
library surface (found 2026-12-29): movements and
calibres, escapements and balance assemblies,
tourbillons and complications, cases/dials/straps
and chronometer certification are how watch and
clock software is written, and a user project
written against one of them has no step here; the
numismatics audit pins coins, the philately audit
pins stamps and the heraldry audit pins coats of
arms, none pins timepieces. Census: all 443 tracked
.ml name none of the 780 horology words below, quoted
or bare; the ambiguous words appear only exactly as
censused -- watch/watches/clock only Unix and
vendored senses, alarm only signal senses, fork
only process senses, the rest only compiler, build
and vendored senses -- and no tracked
horology-token path exists besides this audit. The
surface here is the vendored stdlib core plus the
SA extern host contract; horology tooling is the
host side of the contract, deliberately. That shape
should change only deliberately, not drift in
unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent horology-library names appear nowhere in
  any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked horology-token path besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_horology_library_surface_audit.py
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
STDLIB_ML = ['stdlib/arg.ml', 'stdlib/array.ml', 'stdlib/atomic.ml', 'stdlib/bool.ml', 'stdlib/buffer.ml', 'stdlib/bytes.ml', 'stdlib/camlinternalAtomic.ml', 'stdlib/camlinternalFormat.ml', 'stdlib/camlinternalFormatBasics.ml', 'stdlib/char.ml', 'stdlib/condition.ml', 'stdlib/ephemeron.ml', 'stdlib/event.ml', 'stdlib/filename.ml', 'stdlib/format.ml', 'stdlib/fun.ml', 'stdlib/hashtbl.ml', 'stdlib/in_channel.ml', 'stdlib/int.ml', 'stdlib/list.ml', 'stdlib/map.ml', 'stdlib/marshal.ml', 'stdlib/mutex.ml', 'stdlib/obj.ml', 'stdlib/option.ml', 'stdlib/out_channel.ml', 'stdlib/printexc.ml', 'stdlib/printf.ml', 'stdlib/queue.ml', 'stdlib/random.ml', 'stdlib/result.ml', 'stdlib/scanf.ml', 'stdlib/semaphore.ml', 'stdlib/seq.ml', 'stdlib/set.ml', 'stdlib/stack.ml', 'stdlib/string.ml', 'stdlib/thread.ml', 'stdlib/uchar.ml', 'stdlib/unix.ml', 'stdlib/weak.ml']
ZERO_WORDS = ['horology', 'horologist', 'horological', 'watchmaking', 'clockmaking', 'watchmaker', 'clockmaker', 'timepiece', 'timepieces', 'wristwatch', 'pocket_watch', 'chronometer', 'chronograph', 'tourbillon', 'escapement', 'balance_wheel', 'hairspring', 'mainspring', 'barrel_arbor', 'pallet_fork', 'escape_wheel', 'impulse_jewel', 'pallet_jewel', 'roller_jewel', 'jewel_bearing', 'ruby_bearing', 'cap_jewel', 'hole_jewel', 'chaton', 'shock_protector', 'incabloc', 'kif_shock', 'regulator_index', 'regulator_pins', 'free_sprung', 'overcoil', 'breguet_overcoil', 'terminal_curve', 'stud_holder', 'balance_cock', 'balance_bridge', 'cock_bridge', 'going_train', 'gear_train', 'wheel_train', 'center_wheel', 'third_wheel', 'fourth_wheel', 'escape_pinion', 'cannon_pinion', 'minute_wheel', 'hour_wheel', 'motion_work', 'keyless_work', 'setting_lever', 'yoke_spring', 'clutch_wheel', 'winding_pinion', 'crown_wheel', 'ratchet_wheel', 'click_spring', 'barrel_bridge', 'train_bridge', 'pallet_bridge', 'dial_plate', 'mainplate', 'bridges_plate', 'three_quarter_plate', 'full_plate', 'half_plate', 'skeleton_watch', 'openworked', 'guilloche', 'engine_turned', 'sunburst_dial', 'fumed_dial', 'enamel_dial', 'grand_feu', 'cloisonne', 'champleve', 'lacquer_dial', 'mother_of_pearl', 'aventurine_dial', 'meteorite_dial', 'applied_index', 'printed_index', 'baton_index', 'arabic_numeral', 'roman_numeral', 'breguet_numeral', 'dauphine_hands', 'sword_hands', 'feuille_hands', 'cathedral_hands', 'alpha_hands', 'syringe_hands', 'snowflake_hands', 'mercedes_hands', 'pencil_hands', 'leaf_hands', 'moon_hands', 'blued_hands', 'polished_hands', 'faceted_hands', 'hour_hand', 'minute_hand', 'second_hand', 'sweep_hand', 'subdial', 'subsidiary_seconds', 'small_seconds', 'power_reserve', 'reserve_de_marche', 'date_window', 'date_aperture', 'cyclops_lens', 'magnifier_lens', 'quickset_date', 'instantaneous_date', 'semi_instantaneous', 'annual_calendar', 'perpetual_calendar', 'moonphase', 'moon_phase', 'equation_of_time', 'world_time', 'gmt_hand', 'dual_time', 'second_time_zone', 'flyback', 'rattrapante', 'split_seconds', 'monopusher', 'column_wheel', 'vertical_clutch', 'horizontal_clutch', 'automatic_winding', 'self_winding', 'rotor_winding', 'micro_rotor', 'peripheral_rotor', 'oscillating_weight', 'winding_rotor', 'ball_bearing_rotor', 'unidirectional_winding', 'bidirectional_winding', 'manual_winding', 'hand_winding', 'hacking_seconds', 'stop_seconds', 'zero_reset', 'flyback_chronograph', 'tachymeter', 'telemeter', 'pulsometer', 'tachymeter_scale', 'bezel_insert', 'rotating_bezel', 'unidirectional_bezel', 'bidirectional_bezel', 'dive_bezel', 'ceramic_bezel', 'sapphire_bezel', 'coin_edge', 'fluted_bezel', 'smooth_bezel', 'engine_turned_bezel', 'domed_bezel', 'box_sapphire', 'double_domed', 'sapphire_crystal', 'mineral_crystal', 'acrylic_crystal', 'hesalite', 'plexiglass', 'anti_reflective_coating', 'screw_down_crown', 'push_down_crown', 'onion_crown', 'diamond_crown', 'cabochon_crown', 'fluted_crown', 'signed_crown', 'crown_guards', 'crown_tube', 'caseback', 'display_back', 'exhibition_back', 'solid_caseback', 'screw_back', 'snap_back', 'hinged_caseback', 'hunter_case', 'demi_hunter', 'savonnette', 'lepine_case', 'officer_case', 'cushion_case', 'tonneau_case', 'rectangular_case', 'square_case', 'oval_case', 'round_case', 'asymmetric_case', 'lug_width', 'lug_to_lug', 'drilled_lugs', 'hooded_lugs', 'wire_lugs', 'spring_bar', 'spring_bars', 'strap_change', 'quick_release_strap', 'deployant_clasp', 'folding_clasp', 'tang_buckle', 'pin_buckle', 'ardillon_buckle', 'butterfly_clasp', 'oyster_bracelet', 'jubilee_bracelet', 'president_bracelet', 'beads_of_rice', 'milanese_mesh', 'shark_mesh', 'nato_strap', 'perlon_strap', 'rubber_strap', 'silicone_strap', 'alligator_strap', 'crocodile_strap', 'ostrich_strap', 'suede_strap', 'leather_strap', 'canvas_strap', 'bracelet_links', 'end_links', 'solid_end_links', 'hollow_end_links', 'screwed_links', 'pinned_links', 'push_pin_links', 'micro_adjustment', 'dive_extension', 'easylink', 'glidelock', 'comfort_extension', 'water_resistance', 'depth_rating', 'screw_down_pushers', 'pump_pushers', 'mushroom_pushers', 'rectangular_pushers', 'chronograph_pusher', 'reset_pusher', 'start_stop_pusher', 'pusher_guards', 'helium_escape_valve', 'saturation_diving', 'dive_watch', 'divers_watch', 'field_watch', 'pilot_watch', 'flieger_watch', 'marine_chronometer', 'deck_watch', 'railroad_watch', 'pocket_chronometer', 'carriage_clock', 'mantel_clock', 'wall_clock', 'grandfather_clock', 'longcase_clock', 'bracket_clock', 'lantern_clock', 'skeleton_clock', 'regulator_clock', 'precision_clock', 'pendulum_clock', 'pendulum_bob', 'pendulum_rod', 'rating_nut', 'suspension_spring', 'verge_escapement', 'anchor_escapement', 'recoil_escapement', 'deadbeat_escapement', 'grasshopper_escapement', 'cylinder_escapement', 'duplex_escapement', 'lever_escapement', 'co_axial_escapement', 'constant_force', 'remontoire', 'fusee_chain', 'chain_and_fusee', 'going_barrel', 'hanging_barrel', 'motor_barrel', 'mainspring_barrel', 'barrel_drum', 'barrel_cover', 'arbor_hook', 'bridle_spring', 'slipping_bridle', 'winding_stem', 'stem_winding', 'key_winding', 'key_set', 'fusee_key', 'crank_key', 'watch_key', 'clock_key', 'strike_train', 'striking_clock', 'chiming_clock', 'repeater_watch', 'minute_repeater', 'quarter_repeater', 'hour_strike', 'sonnerie', 'grande_sonnerie', 'petite_sonnerie', 'alarm_watch', 'alarm_clock', 'wake_up_alarm', 'snooze_alarm', 'vibrating_alarm', 'cuckoo_clock', 'black_forest_clock', 'quartz_watch', 'quartz_movement', 'quartz_crystal', 'stepping_motor', 'stepper_motor', 'tuning_fork_watch', 'accutron', 'tuning_fork_movement', 'spring_drive', 'kinetic_watch', 'eco_drive', 'solar_watch', 'atomic_watch', 'radio_controlled', 'gps_watch', 'smartwatch', 'smart_watch', 'fitness_tracker', 'heart_rate_monitor', 'blood_oxygen', 'sleep_tracking', 'step_counter', 'accelerometer_watch', 'gyroscope_watch', 'compass_watch', 'altimeter_watch', 'barometer_watch', 'thermometer_watch', 'depth_gauge', 'dive_computer', 'tide_watch', 'moon_watch', 'calendar_watch', 'day_date', 'triple_calendar', 'complete_calendar', 'bicompax', 'tricompax', 'panda_dial', 'reverse_panda', 'exotic_dial', 'paul_newman', 'daytona', 'submariner', 'speedmaster', 'seamaster', 'datejust', 'oyster_perpetual', 'aquanaut', 'nautilus', 'royal_oak', 'overseas', 'santos', 'tank_watch', 'reverso', 'calibre', 'caliber', 'movement_no', 'reference_number', 'serial_number', 'case_number', 'movement_number', 'caliber_number', 'jewel_count', 'jewelled', 'jewels_17', 'seventeen_jewels', 'twenty_one_jewels', 'adjusted_positions', 'temperature_adjusted', 'isochronism', 'isochronous', 'amplitude', 'lift_angle', 'beat_rate', 'vibrations_per_hour', 'vph', 'bph', 'frequency_hz', 'hertz_rate', 'daily_rate', 'seconds_per_day', 'chronometer_certified', 'cosc_certified', 'master_chronometer', 'metas_certified', 'geneva_seal', 'poincon_de_geneve', 'hallmark_case', 'gold_case', 'rose_gold', 'yellow_gold', 'white_gold', 'platinum_case', 'titanium_case', 'steel_case', 'ceramic_case', 'carbon_case', 'bronze_case', 'tantalum_case', 'palladium_case', 'silver_case', 'gold_filled', 'gold_plated', 'vermeil_case', 'bimetallic_case', 'two_tone_watch', 'diamond_set', 'gem_set', 'baguette_diamond', 'brilliant_cut_diamond', 'pave_dial', 'diamond_bezel', 'diamond_dial', 'sapphire_dial', 'ruby_dial', 'emerald_dial', 'onyx_dial', 'lapis_dial', 'turquoise_dial', 'coral_dial', 'malachite_dial', 'tiger_eye_dial', 'bloodstone_dial', 'agate_dial', 'jasper_dial', 'obsidian_dial', 'jade_dial', 'amber_dial', 'ivory_dial', 'porcelain_dial', 'ceramic_dial', 'carbon_fiber_dial', 'skeleton_dial', 'open_heart_dial', 'tourbillon_cage', 'tourbillon_bridge', 'flying_tourbillon', 'multi_axis_tourbillon', 'double_tourbillon', 'triple_tourbillon', 'inclined_tourbillon', 'gyrotourbillon', 'karussel_whirlwind', 'whirlwind_watch', 'orbital_tourbillon', 'mystery_watch', 'mystery_dial', 'jumping_hour', 'wandering_hour', 'retrograde_hand', 'retrograde_date', 'retrograde_seconds', 'bi_retrograde', 'sector_dial', 'regulator_dial', 'sector_time', 'disc_display', 'aperture_display', 'window_display', 'digital_display', 'analog_display', 'ana_digi', 'ana_digi_watch', 'lcd_watch', 'led_watch', 'e_ink_watch', 'flip_clock', 'flip_watch', 'jump_hour', 'wandering_hours', 'satellite_hour', 'orbital_hour', 'planetarium_watch', 'astronomical_watch', 'sidereal_time', 'solar_time', 'mean_time', 'apparent_time', 'local_mean_time', 'greenwich_mean_time', 'railway_time', 'standard_time', 'time_zone_watch', 'home_time', 'travel_time', 'reference_time', 'elapsed_time', 'split_time', 'lap_time', 'countdown_timer', 'regatta_timer', 'yacht_timer', 'parking_meter_watch', 'doctor_watch', 'pulsations_scale', 'respiration_scale', 'asthma_scale', 'decimal_time', 'decimal_watch', 'french_revolutionary_time', 'metric_time', 'swatch_time', 'internet_time', 'beats_time', 'decimal_hour', 'clocks', 'minutes', 'hours', 'springs', 'balances', 'jewel', 'jewels', 'crown', 'crowns', 'movement', 'movements', 'dial', 'dials', 'strap', 'straps', 'bracelet', 'bracelets', 'bezel', 'bezels', 'pusher', 'pushers', 'rotor', 'rotors', 'barrel', 'barrels', 'bridge', 'plate', 'plates', 'wheel', 'wheels', 'gear', 'gears', 'pinion', 'pinions', 'levers', 'pallet', 'pallets', 'pendulum', 'pendulums', 'calendars', 'date', 'moon', 'moons', 'frequency', 'frequencies', 'amplitudes', 'adjustment', 'adjustments', 'adjusted', 'certified', 'certificate', 'certificates', 'seal', 'seals', 'hallmark', 'hallmarks', 'gold', 'silver', 'platinum', 'titanium', 'steel', 'ceramic', 'carbon', 'bronze', 'diamond', 'diamonds', 'ruby', 'rubies', 'sapphire', 'sapphires', 'emerald', 'emeralds', 'pearl', 'pearls', 'enamel', 'lacquer', 'leather', 'rubber', 'canvas', 'mesh', 'clasp', 'clasps', 'buckle', 'buckles', 'lug', 'lugs', 'stem', 'stems', 'winding', 'wound', 'quickset', 'instantaneous', 'annual', 'perpetual', 'dual', 'hacking', 'diver', 'divers', 'pilot', 'marine', 'railroad', 'pocket', 'carriage', 'mantel', 'grandfather', 'lantern', 'regulator', 'strike', 'striking', 'chiming', 'repeater', 'snooze', 'cuckoo', 'quartz', 'crystal', 'stepper', 'kinetic', 'solar', 'radio', 'gps', 'smart', 'fitness', 'heart', 'blood', 'oxygen', 'compass', 'altimeter', 'barometer', 'thermometer', 'gauge', 'tide', 'exotic', 'temperature', 'geneva', 'tone', 'baguette', 'brilliant', 'pave', 'onyx', 'lapis', 'turquoise', 'coral', 'jade', 'amber', 'ivory', 'porcelain', 'fiber', 'cage', 'flying', 'inclined', 'mystery', 'jumping', 'wandering', 'retrograde', 'sector', 'aperture', 'analog', 'lcd', 'led', 'satellite', 'orbital', 'sidereal', 'apparent', 'greenwich', 'railway', 'regatta', 'yacht', 'doctor', 'respiration', 'metric', 'Horology', 'Watch', 'Clock', 'Chronometer', 'Tourbillon', 'Escapement', 'Breguet', 'Rolex', 'Omega', 'Patek', 'Cartier', 'Audemars', 'Jaeger', 'Vacheron', 'Lange', 'IWC', 'Panerai', 'Breitling', 'Heuer', 'Seiko', 'Citizen', 'Casio', 'Swatch', 'Tissot', 'Hamilton', 'Longines', 'Rado', 'Mido', 'Certina', 'Frederique', 'Maurice', 'Baume', 'Mercier', 'Raymond', 'Weil', 'Oris', 'Sinn', 'Damasko', 'Nomos', 'Glashutte', 'Sohne', 'Journe', 'Richard', 'Mille', 'Hublot', 'Zenith', 'Chopard', 'Piaget', 'Blancpain', 'Girard', 'Perregaux', 'Ulysse', 'Nardin', 'Parmigiani', 'Bovet', 'Jacob', 'Co', 'Franck', 'Muller', 'Harry', 'Winston', 'Graff', 'Chanel', 'Hermes', 'Louis', 'Vuitton', 'Gucci', 'Bulgari', 'Montblanc', 'Tudor', 'Grand', 'Credor', 'Spring', 'Drive']
QUOTED_ZERO = ['"horology"', '"tourbillon"', '"escapement"', '"chronometer"', '"wristwatch"', '"mainspring"']
WORD_TOTALS = {'watch': 2, 'watches': 3, 'clock': 6, 'time': 178, 'times': 51, 'second': 113, 'seconds': 19, 'minute': 1, 'hour': 3, 'spring': 1, 'balance': 3, 'hand': 113, 'hands': 44, 'case': 158, 'cases': 100, 'bridges': 2, 'lever': 1, 'anchor': 2, 'anchors': 1, 'alarm': 49, 'alarms': 13, 'calendar': 1, 'dates': 1, 'phase': 89, 'phases': 13, 'reserve': 14, 'reserves': 1, 'power': 7, 'powers': 1, 'rate': 10, 'rates': 3, 'link': 70, 'links': 17, 'key': 495, 'keys': 73, 'set': 395, 'setting': 8, 'settings': 3, 'quick': 4, 'instant': 3, 'world': 15, 'zone': 8, 'zones': 2, 'split': 97, 'column': 6, 'vertical': 9, 'horizontal': 7, 'automatic': 7, 'manual': 1, 'stop': 129, 'zero': 167, 'reset': 41, 'scale': 72, 'scales': 1, 'depth': 33, 'dive': 14, 'field': 187, 'deck': 17, 'wall': 15, 'bracket': 2, 'skeleton': 1, 'precision': 120, 'quarter': 3, 'stepping': 1, 'tuning': 2, 'fork': 128, 'atomic': 13, 'sleep': 16, 'step': 79, 'steps': 11, 'day': 13, 'days': 6, 'triple': 2, 'complete': 23, 'reference': 59, 'serial': 15, 'number': 161, 'numbers': 65, 'count': 236, 'counts': 87, 'position': 137, 'positions': 30, 'daily': 2, 'master': 38, 'rose': 1, 'yellow': 1, 'white': 14, 'two': 374, 'cut': 39, 'open': 132, 'double': 35, 'disc': 4, 'window': 34, 'digital': 2, 'flip': 13, 'astronomical': 4, 'mean': 12, 'local': 75, 'standard': 44, 'elapsed': 1, 'lap': 1, 'countdown': 6, 'timer': 13, 'parking': 1, 'decimal': 34, 'beats': 7}
SELF = "scripts/ocaml_horology_library_surface_audit.py"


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
# Token census: every pinned word is [a-z0-9_]+, so a token
# count is exactly the word-boundary count, in one pass.
tokens = collections.Counter()
for p in all_ml:
    tokens.update(re.findall(r"[A-Za-z0-9_]+", texts[p]))
zero_hits = {w: tokens[w] for w in ZERO_WORDS if tokens[w]}
check("absent horology-library names nowhere in tracked .ml",
      not zero_hits, str(zero_hits))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent horology-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    check("word total %s exactly as censused" % word,
          tokens[word] == expected,
          "%d != %d" % (tokens[word], expected))
paths = sorted(
    p for p in tracked
    if re.search(r"horology|tourbillon|escapement|chronometer|wristwatch|mainspring", p.lower())
    and p != SELF)
check("no tracked horology-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
