#!/usr/bin/env python3
"""Audit: the OCaml numismatics library surface.

No earlier audit pinned the established numismatics
library surface (found 2026-12-29): coin catalogs and
mintmark vocabularies, die varieties and striking
errors, Sheldon-scale grading and slab encapsulation,
rarity/population reports and price guides are how coin
software is written, and a user project written against
one of them has no step here; the heraldry audit pins
the coat-of-arms surface, the vexillology audit pins
flags and the genealogy audit pins family history,
none pins coins. Census: all 443 tracked .ml name none
of the 294 numismatics words below, quoted or bare; the
ambiguous words appear only exactly as censused --
coins/mint/minted/minting/die/dies/proof/rare/common/
population/census/quarter/dollar/trade/standing/
walking/union/won/reverse only compiler, build and
vendored senses -- and no tracked numismatics-token
path exists besides this audit. The surface here is
the vendored stdlib core plus the SA extern host
contract; numismatics tooling is the host side of the
contract, deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent numismatics-library names appear nowhere
  in any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked numismatics-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_numismatics_library_surface_audit.py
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

ZERO_WORDS = ['numismatics', 'numismatist', 'numismatic', 'coinage', 'mintmark', 'mint_mark', 'coin_catalog', 'coin_collection', 'coin_collector', 'coin_grading', 'coin_grade', 'proof_coin', 'bullion_coin', 'commemorative_coin', 'circulation_coin', 'error_coin', 'doubled_die', 'off_center_strike', 'broadstrike', 'brockage', 'mule_coin', 'pattern_coin', 'trial_strike', 'restrike', 'overstrike', 'counterstamp', 'countermark', 'chopmark', 'privy_mark', 'die_variety', 'die_state', 'die_crack', 'die_clash', 'die_rotation', 'reeded_edge', 'plain_edge', 'lettered_edge', 'milled_edge', 'collar_strike', 'planchet', 'flan', 'blank_planchet', 'clipped_planchet', 'lamination_error', 'cud', 'die_chip', 'rim_cud', 'obverse', 'exergue', 'legend_inscription', 'denomination_face_value', 'seigniorage', 'debasement', 'clipping_coins', 'coin_hoard', 'hoard_find', 'metal_detecting_find', 'treasure_trove', 'coin_dealer', 'coin_auction', 'coin_show', 'coin_album', 'coin_slab', 'slabbed_coin', 'encapsulated_coin', 'certified_coin', 'pcgs', 'ngc', 'anacs', 'icg', 'sheldon_scale', 'mint_state', 'proof_like', 'deep_mirror_proof', 'cameo_proof', 'ultra_cameo', 'frosted_devices', 'mirrored_fields', 'cartwheel_luster', 'mint_luster', 'bag_mark', 'contact_mark', 'hairlines', 'whizzing', 'cleaned_coin', 'dipped_coin', 'toning', 'rainbow_toning', 'album_toning', 'artificial_toning', 'patina_coin', 'verdigris', 'bronze_disease', 'coin_disease', 'key_date', 'semi_key_date', 'common_date', 'rarity_scale', 'population_report', 'census_report', 'price_guide', 'greysheet', 'bluesheet', 'bid_ask_spread', 'melt_value', 'bullion_value', 'intrinsic_value', 'face_value_coin', 'legal_tender_coin', 'fiat_coin', 'gold_coin', 'silver_coin', 'copper_coin', 'bronze_coin', 'nickel_coin', 'zinc_coin', 'aluminium_coin', 'bimetallic_coin', 'clad_coinage', 'clad_layer', 'copper_core', 'nickel_clad', 'silver_clad', 'golden_dollar', 'sacagawea', 'morgan_dollar', 'peace_dollar', 'trade_dollar', 'seated_liberty', 'walking_liberty', 'standing_liberty', 'buffalo_nickel', 'indian_head', 'wheat_penny', 'lincoln_cent', 'mercury_dime', 'roosevelt_dime', 'barber_quarter', 'washington_quarter', 'state_quarter', 'kennedy_half', 'franklin_half', 'barber_half', 'flowing_hair', 'draped_bust', 'capped_bust', 'coronet_head', 'liberty_head', 'saint_gaudens', 'double_eagle', 'half_eagle', 'quarter_eagle', 'three_dollar_gold', 'stella_coin', 'four_dollar_stella', 'union_coin', 'fifty_dollar_union', 'sovereign_coin', 'guinea_coin', 'crown_coin', 'half_crown', 'florin_coin', 'shilling_coin', 'sixpence', 'threepence', 'halfpenny', 'farthing_coin', 'groat_coin', 'testoon', 'ducat_coin', 'florin_gold', 'sequin_coin', 'zecchino', 'scudo_coin', 'ecu_coin', 'louis_dor', 'napoleon_coin', 'franc_coin', 'mark_coin', 'pfennig', 'thaler', 'taler_coin', 'gulden', 'kreuzer', 'kopek', 'ruble_coin', 'drachma_coin', 'tetradrachm', 'stater_coin', 'didrachm', 'obol_coin', 'sestertius', 'dupondius', 'quadrans', 'solidus_coin', 'nomisma', 'histamenon', 'trachea_coin', 'follis_coin', 'dirham_coin', 'dinar_coin', 'fals_coin', 'rupee_coin', 'anna_coin', 'pice_coin', 'mohur', 'pagoda_coin', 'fanam', 'cash_coin', 'sycee', 'tael_coin', 'yen_coin', 'sen_coin', 'rin_coin', 'won_coin', 'yuan_coin', 'jiao_coin', 'fen_coin', 'peso_coin', 'real_coin', 'escudo_coin', 'peseta_coin', 'lira_coin', 'centesimo', 'leu_coin', 'ban_coin', 'lev_coin', 'stotinka', 'kuna_coin', 'lipa_coin', 'forint_coin', 'filler_coin', 'koruna_coin', 'haler_coin', 'zloty_coin', 'grosz_coin', 'krone_coin', 'ore_coin', 'krona_coin', 'markka_coin', 'penni_coin', 'coin', 'strike', 'struck', 'grade', 'grading', 'slab', 'tone', 'toned', 'cameo', 'frosted', 'luster', 'lustre', 'patina', 'rarity', 'guide', 'melt', 'silver', 'gold', 'copper', 'bronze', 'nickel', 'zinc', 'crown', 'florin', 'shilling', 'penny', 'cent', 'dime', 'eagle', 'liberty', 'buffalo', 'wheat', 'mercury', 'barber', 'seated', 'franklin', 'kennedy', 'washington', 'lincoln', 'roosevelt', 'sovereign', 'guinea', 'stella', 'solidus', 'aureus', 'denarius', 'cash', 'peso', 'franc', 'lira', 'yen', 'yuan', 'date']
QUOTED_ZERO = ['"numismatics"', '"mintmark"', '"planchet"', '"obverse"', '"seigniorage"', '"bullion"']
WORD_TOTALS = {'coins': 1, 'mint': 2, 'minted': 4, 'minting': 1, 'die': 20, 'dies': 32, 'proof': 5, 'rare': 1, 'common': 12, 'population': 7, 'census': 33, 'quarter': 3, 'dollar': 2, 'trade': 5, 'standing': 6, 'walking': 7, 'union': 26, 'won': 14, 'reverse': 16}
SELF = "scripts/ocaml_numismatics_library_surface_audit.py"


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
check("absent numismatics-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent numismatics-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"numismatics|mintmark|planchet|obverse|seigniorage|bullion", p.lower())
    and p != SELF)
check("no tracked numismatics-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
