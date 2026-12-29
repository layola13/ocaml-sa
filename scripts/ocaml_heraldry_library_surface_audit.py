#!/usr/bin/env python3
"""Audit: the OCaml heraldry library surface.

No earlier audit pinned the established heraldry
library surface (found 2026-12-29): blazon parsing,
tincture and ordinary/charge vocabularies, quartering
and impalement marshaling, crest/supporter achievement
rendering and armorial registers are how heraldic
software is written, and a user project written against
one of them has no step here; the genealogy audit pins
the family-history surface and the archaeology audit
pins the excavation surface, neither pins heraldry.
Census: all 443 tracked .ml name none of the 214
heraldry words below, quoted or bare; the ambiguous
words appear only exactly as censused -- base/cross/
star/sun/rose/ship/anchor/stag/bear/dog/cat/fox/order/
charge/ordinary/label/quarter/proper/colour/field/
point/honor only compiler, build and vendored senses
-- and no tracked heraldry-token path exists besides
this audit. The surface here is the vendored stdlib
core plus the SA extern host contract; heraldry
tooling is the host side of the contract, deliberately.
That shape should change only deliberately, not drift
in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent heraldry-library names appear nowhere
  in any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked heraldry-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_heraldry_library_surface_audit.py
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

ZERO_WORDS = ['herald', 'heraldry', 'heraldic', 'blazon', 'blazonry', 'armorial', 'coat_of_arms', 'escutcheon', 'inescutcheon', 'crest', 'motto', 'banneret', 'gonfalon', 'pennant_oriflamme', 'tincture', 'argent', 'gules', 'azure', 'vert', 'sable', 'purpure', 'ermine', 'vair', 'counter_ermine', 'potent', 'chequy', 'lozengy', 'bendy', 'paly', 'barry', 'chevron', 'chief', 'canton', 'bordure', 'orle', 'label_cadency', 'mullet_crescent', 'martlet', 'annulet', 'fleur_de_lis', 'lion_rampant', 'lion_passant', 'eagle_displayed', 'griffin', 'wyvern', 'unicorn_supporter', 'dragon_supporter', 'supporters', 'compartment', 'mantling', 'lambrequin', 'helm_torise', 'torse', 'wreath', 'crest_coronet', 'coronet', 'ducal_coronet', 'mural_crown', 'naval_crown', 'celestial_crown', 'order_insignia', 'garter_order', 'thistle_order', 'bath_order', 'star_order', 'ribbon_bar', 'medal_ribbon', 'badge_heraldic', 'charge_heraldic', 'ordinary_heraldic', 'fess', 'pale', 'bend', 'sinister_bend', 'saltire', 'cross_pattee', 'cross_crosslet', 'cross_moline', 'pall_heraldic', 'pile_heraldic', 'gyron', 'quartering', 'impalement', 'marshaling', 'augmentation', 'canton_charge', 'chief_charge', 'base_charge', 'dexter', 'sinister_chief', 'honor_point', 'nombril_point', 'fess_point', 'nombril', 'dexter_base', 'sinister_base', 'inescutcheon_charge', 'shield_heraldic', 'heater_shield', 'kite_shield', 'targe', 'pavise', 'buckler', 'escutcheon_plate', 'achievement_of_arms', 'armiger', 'armigerous', 'grant_of_arms', 'letters_patent_heraldic', 'visitation_heraldic', 'pedigree_roll', 'armorial_bearing', 'heraldic_tincture', 'metal_tincture', 'colour_tincture', 'fur_tincture', 'stain_tincture', 'proper_tincture', 'counterchanged', 'voided', 'fimbriated', 'cotised', 'engrailed', 'indented', 'embattled', 'dancetty', 'wavy_nebuly', 'raguly', 'dovetailed', 'potent_counterpotent', 'vair_ancient', 'erminois', 'pean', 'or_heraldic', 'argent_field', 'gules_field', 'azure_field', 'vert_field', 'sable_field', 'purpure_field', 'murrey', 'sanguine', 'tenne', 'orange_tincture', 'brunatre', 'heraldic_beast', 'heraldic_bird', 'heraldic_fish', 'heraldic_monster', 'heraldic_plant', 'heraldic_flower', 'heraldic_star', 'heraldic_moon', 'heraldic_sun', 'heraldic_cross', 'heraldic_sword', 'heraldic_key', 'heraldic_tower', 'heraldic_castle', 'heraldic_ship', 'heraldic_anchor', 'heraldic_wheel', 'heraldic_harp', 'heraldic_rose', 'heraldic_thistle', 'heraldic_shamrock', 'heraldic_leek', 'heraldic_daffodil', 'heraldic_lion', 'heraldic_eagle', 'heraldic_stag', 'heraldic_boar', 'heraldic_wolf', 'heraldic_bear', 'heraldic_horse', 'heraldic_dog', 'heraldic_cat', 'heraldic_owl', 'heraldic_falcon', 'heraldic_crow', 'heraldic_swan', 'heraldic_peacock', 'heraldic_dolphin', 'heraldic_whale', 'heraldic_salmon', 'heraldic_bee', 'heraldic_butterfly', 'heraldic_dragon', 'heraldic_griffin', 'heraldic_unicorn', 'heraldic_phoenix', 'heraldic_mermaid', 'heraldic_centaur', 'heraldic_sphinx', 'heraldic_hydra', 'heraldic_chimera', 'heraldic_basilisk', 'heraldic_cockatrice', 'heraldic_yale', 'heraldic_panther', 'heraldic_tiger', 'heraldic_leopard', 'heraldic_elephant', 'heraldic_camel', 'heraldic_fox', 'heraldic_rabbit', 'heraldic_squirrel', 'heraldic_hedgehog', 'heraldic_beaver', 'heraldic_otter', 'heraldic_badger', 'heraldic_lynx', 'heraldic_marten', 'heraldic_ermine_stoat']
QUOTED_ZERO = ['"heraldry"', '"blazon"', '"escutcheon"', '"tincture"', '"armorial"', '"coat_of_arms"']
WORD_TOTALS = {'base': 397, 'cross': 23, 'star': 2, 'sun': 1, 'rose': 1, 'ship': 2, 'anchor': 2, 'stag': 21, 'bear': 58, 'dog': 7, 'cat': 54, 'fox': 4, 'order': 320, 'charge': 2, 'ordinary': 133, 'label': 344, 'quarter': 3, 'proper': 1, 'colour': 15, 'field': 187, 'point': 85, 'honor': 1}
SELF = "scripts/ocaml_heraldry_library_surface_audit.py"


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
check("absent heraldry-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent heraldry-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"heraldry|blazon|escutcheon|tincture|armorial|coat_of_arms", p.lower())
    and p != SELF)
check("no tracked heraldry-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
