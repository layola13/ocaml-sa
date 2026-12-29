#!/usr/bin/env python3
"""Audit: the OCaml philately library surface.

No earlier audit pinned the established philately
library surface (found 2026-12-29): stamp catalogues
and catalogue numbers, perforation/watermark/gum
varieties, first day covers and postal history,
grading/centering and price guides are how stamp
software is written, and a user project written
against one of them has no step here; the numismatics
audit pins coins, the vexillology audit pins flags
and the heraldry audit pins coats of arms, none pins
stamps. Census: all 443 tracked .ml name none of the
474 philately words below, quoted or bare; the
ambiguous words appear only exactly as censused --
stamp/stamps/local_stamp only timestamp and compiler
senses, collector/collection only GC senses, the rest
only compiler, build and vendored senses -- and no
tracked philately-token path exists besides this
audit. The surface here is the vendored stdlib core
plus the SA extern host contract; philately tooling
is the host side of the contract, deliberately. That
shape should change only deliberately, not drift in
unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent philately-library names appear nowhere in
  any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked philately-token path besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_philately_library_surface_audit.py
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
ZERO_WORDS = ['philately', 'philatelist', 'philatelic', 'stamp_catalog', 'stamp_collection', 'stamp_collector', 'stamp_album', 'postage_stamp', 'revenue_stamp', 'commemorative_stamp', 'definitive_stamp', 'airmail_stamp', 'postage_due', 'special_delivery_stamp', 'coil_stamp', 'booklet_stamp', 'sheet_stamp', 'souvenir_sheet', 'miniature_sheet', 'stamp_sheet', 'stamp_block', 'plate_block', 'corner_block', 'gutter_pair', 'tete_beche', 'se_tenant', 'stamp_pair', 'strip_of_stamps', 'imperforate', 'perforated_stamp', 'perforation_gauge', 'rouletted_stamp', 'die_cut_stamp', 'self_adhesive_stamp', 'lick_and_stick', 'first_day_cover', 'fdc_cover', 'cachet_cover', 'event_cover', 'flown_cover', 'crash_cover', 'zeppelin_cover', 'catapult_cover', 'first_flight_cover', 'inaugural_flight_cover', 'paquebot_cover', 'ship_letter', 'stampless_cover', 'folded_letter', 'postal_history', 'postal_stationery', 'postal_card', 'postcard_maximum', 'maximum_card', 'aerogramme', 'air_letter', 'letter_sheet', 'wrapper_newspaper', 'newspaper_stamp', 'official_stamp', 'service_stamp', 'military_stamp', 'occupation_stamp', 'provisional_stamp', 'overprinted_stamp', 'surcharged_stamp', 'overprint', 'surcharge_stamp', 'inverted_overprint', 'double_overprint', 'missing_color', 'color_omitted', 'imperf_pair', 'watermark_stamp', 'watermark_variety', 'paper_variety', 'gum_variety', 'hinged_stamp', 'mint_hinged', 'never_hinged', 'lightly_hinged', 'hinge_remnant', 'original_gum', 'no_gum', 'regummed_stamp', 'disturbed_gum', 'foxing_stamp', 'toned_stamp', 'thinned_stamp', 'reperforated_stamp', 'repaired_stamp', 'cleaned_stamp', 'faded_stamp', 'oxidised_stamp', 'oxidized_stamp', 'perforation_fault', 'short_perforation', 'pulled_perforation', 'blind_perforation', 'missing_perforation', 'double_perforation', 'perforation_shift', 'color_shift', 'misregistered_stamp', 'registration_shift', 'albino_stamp', 'offset_stamp', 'setoff_stamp', 'dry_print', 'ink_smear', 'doctor_blade', 'paper_fold', 'pre_printing_fold', 'cracked_plate', 'plate_crack', 'plate_variety', 'plate_flaw', 'plate_number', 'plate_position', 'position_piece', 'marginal_inscription', 'selvedge', 'selvage', 'margin_stamp', 'gutter_margin', 'traffic_light', 'color_bar', 'registration_mark', 'crop_mark', 'plate_proof', 'trial_color_proof', 'essay_stamp', 'die_proof', 'large_die_proof', 'small_die_proof', 'india_paper_proof', 'card_proof', 'proof_stamp', 'specimen_stamp', 'cancelled_stamp', 'cancellation_mark', 'postmark', 'town_postmark', 'circular_date_stamp', 'cds_postmark', 'duplex_cancel', 'machine_cancel', 'slogan_cancel', 'meter_mark', 'postage_meter', 'indicia', 'meter_indicia', 'franking_machine', 'franked_mail', 'bulk_mail', 'presorted_mail', 'permit_imprint', 'business_reply_mail', 'postage_paid_imprint', 'return_address_label', 'address_label', 'forwarding_label', 'auxiliary_marking', 'endorsement_marking', 'postage_due_mark', 'insufficient_postage', 'dead_letter_office', 'returned_to_sender', 'undeliverable_mail', 'missent_marking', 'redirected_mail', 'forwarded_mail', 'express_mail', 'registered_mail', 'insured_mail', 'certified_mail', 'parcel_post', 'airmail_parcel', 'surface_mail', 'sea_mail', 'overland_mail', 'railway_post', 'travelling_post_office', 'sorting_office', 'distribution_office', 'exchange_office', 'foreign_mail', 'incoming_mail', 'outgoing_mail', 'transit_mail', 'transit_marking', 'arrival_marking', 'departure_marking', 'backstamp', 'receiving_mark', 'dispatch_marking', 'route_marking', 'instructional_marking', 'taxe_marking', 'postage_rate', 'rate_chart', 'stamp_catalogue', 'scott_catalogue', 'scott_number', 'michel_catalogue', 'michel_number', 'gibbons_catalogue', 'stanley_gibbons', 'yvert_catalogue', 'catalogue_value', 'catalog_value', 'face_value_stamp', 'denomination_stamp', 'stamp_denomination', 'stamp_issue', 'issue_date', 'first_issue', 'classic_stamp', 'victorian_stamp', 'edwardian_stamp', 'georgian_stamp', 'queen_victoria_stamp', 'penny_black', 'penny_red', 'twopenny_blue', 'mulready_envelope', 'basel_dove', 'zurich_stamp', 'geneva_stamp', 'mauritius_post_office', 'british_guiana_one_cent', 'treskilling_yellow', 'inverted_jenny', 'jenny_stamp', 'z_grill', 'benjamin_franklin_stamp', 'washington_stamp', 'lincoln_stamp', 'hawaiian_missionary', 'missionary_stamp', 'bullseye_stamp', 'dom_pedro_stamp', 'olho_de_boi', 'cape_triangular', 'triangular_stamp', 'woodblock_stamp', 'baden_stamp', 'bavaria_stamp', 'saxony_stamp', 'thurn_and_taxis', 'postal_union', 'universal_postal_union', 'upu_congress', 'international_reply_coupon', 'reply_coupon', 'postal_order', 'money_order', 'postal_savings', 'stamp_dealer', 'stamp_auction', 'stamp_show', 'stamp_exhibition', 'philatelic_exhibition', 'stamp_club', 'stamp_society', 'stamp_journal', 'stamp_magazine', 'stamp_newspaper', 'stamp_forum', 'stamp_market', 'stamp_price', 'stamp_value', 'stamp_grading', 'stamp_condition', 'centering_stamp', 'well_centered', 'fine_stamp', 'very_fine', 'extremely_fine', 'superb_stamp', 'gem_stamp', 'jumbo_stamp', 'sound_stamp', 'faulty_stamp', 'defective_stamp', 'rare_stamp', 'rarity_stamp', 'key_stamp', 'key_value_stamp', 'high_value_stamp', 'low_value_stamp', 'complete_set', 'stamp_set', 'short_set', 'long_set', 'part_set', 'definitive_set', 'commemorative_set', 'thematic_stamp', 'topical_stamp', 'thematic_collection', 'topical_collection', 'stamp_theme', 'stamp_topic', 'stamp_motif', 'stamp_design', 'stamp_artist', 'stamp_engraver', 'stamp_printer', 'stamp_printing', 'intaglio_printing', 'recess_printing', 'lithographed_stamp', 'photogravure_stamp', 'typographed_stamp', 'embossed_stamp', 'engraved_stamp', 'letterpress_stamp', 'offset_lithography', 'stamp_paper', 'wove_paper', 'laid_paper', 'granite_paper', 'chalky_paper', 'coated_paper', 'fluorescent_paper', 'phosphor_stamp', 'phosphor_bands', 'tagging_stamp', 'tagged_stamp', 'untagged_stamp', 'luminescent_stamp', 'glow_stamp', 'security_printing', 'microprinting_stamp', 'hidden_image', 'latent_image', 'stamp_security', 'stamp_forgery', 'forged_stamp', 'fake_stamp', 'facsimile_stamp', 'reprint_stamp', 'bogus_stamp', 'cinderella_stamp', 'label_stamp', 'charity_stamp', 'christmas_seal', 'easter_seal', 'red_cross_stamp', 'war_tax_stamp', 'tax_stamp', 'fiscal_stamp', 'documentary_stamp', 'consular_stamp', 'telegraph_stamp', 'telephone_stamp', 'railway_stamp', 'parcel_stamp', 'newspaper_tax', 'advertisement_stamp', 'carrier_stamp', 'city_delivery_stamp', 'private_post', 'pony_express', 'wells_fargo', 'stagecoach_mail', 'balloon_mail', 'balloon_post', 'pigeon_post', 'rocket_mail', 'submarine_mail', 'siege_mail', 'prisoner_of_war_mail', 'pow_mail', 'censored_mail', 'censor_marking', 'field_post', 'army_post', 'naval_post', 'ship_post', 'wreck_mail', 'disaster_mail', 'crash_mail', 'fire_damaged_mail', 'water_damaged_mail', 'salvaged_mail', 'recovered_mail', 'disinfected_mail', 'cholera_mail', 'plague_mail', 'quarantine_marking', 'fumigated_letter', 'slit_letter', 'disinfection_marking', 'lazaretto_marking', 'health_certificate', 'postal_censorship', 'civil_censorship', 'military_censorship', 'censor_tape', 'censor_label', 'opened_by_censor', 'examined_by_censor', 'passed_by_censor', 'postage', 'envelope', 'envelopes', 'postcard', 'postcards', 'cancel', 'airmail', 'parcel', 'meter', 'frank', 'franked', 'hinge', 'hinged', 'gum', 'perforation', 'perforations', 'watermark', 'catalogue', 'denomination', 'album', 'auction', 'dealer', 'exhibition', 'society', 'journal', 'magazine', 'rarity', 'grade', 'grading', 'centering', 'superb', 'faulty', 'theme', 'topic', 'artist', 'security', 'charity', 'seal', 'carrier', 'balloon', 'rocket', 'disaster', 'water', 'health', 'certificate', 'censorship', 'censor', 'mail', 'postal', 'office', 'offices', 'markings', 'endorsement', 'fiscal', 'documentary', 'telegraph', 'telephone', 'railway', 'newspaper', 'advertisement', 'stagecoach', 'submarine', 'siege', 'prisoner', 'war', 'army', 'naval', 'damaged', 'salvaged']
QUOTED_ZERO = ['"philately"', '"postage_stamp"', '"first_day_cover"', '"penny_black"', '"inverted_jenny"', '"postmark"']
WORD_TOTALS = {'local_stamp': 4, 'stamp': 49, 'stamps': 29, 'cover': 4, 'covers': 30, 'cancelled': 1, 'registered': 16, 'express': 1, 'catalog': 16, 'issue': 1, 'issued': 2, 'collector': 127, 'collection': 99, 'rare': 1, 'value': 438, 'price': 18, 'condition': 32, 'fine': 8, 'sound': 2, 'design': 15, 'printer': 55, 'printing': 55, 'paper': 2, 'forgery': 1, 'fake': 8, 'label': 344, 'local': 75, 'delivery': 5, 'private': 9, 'ship': 2, 'wreck': 1, 'fire': 6, 'opened': 15, 'examined': 2, 'passed': 15, 'letter': 9, 'letters': 8, 'post': 12, 'route': 15, 'routes': 13, 'rate': 10, 'rates': 3, 'due': 9, 'paid': 18, 'return': 752, 'sender': 3, 'address': 75, 'labels': 35, 'marking': 5, 'instruction': 25, 'instructions': 16, 'tax': 7, 'city': 5, 'field': 187, 'crash': 13, 'recovered': 2}
SELF = "scripts/ocaml_philately_library_surface_audit.py"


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
check("absent philately-library names nowhere in tracked .ml",
      not zero_hits, str(zero_hits))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent philately-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    check("word total %s exactly as censused" % word,
          tokens[word] == expected,
          "%d != %d" % (tokens[word], expected))
paths = sorted(
    p for p in tracked
    if re.search(r"philately|postage_stamp|first_day_cover|penny_black|inverted_jenny|postmark", p.lower())
    and p != SELF)
check("no tracked philately-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
