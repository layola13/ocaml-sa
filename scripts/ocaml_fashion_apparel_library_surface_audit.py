#!/usr/bin/env python3
"""Audit: the OCaml fashion/apparel library surface.

The retail audit pins storefront/cart shapes, the
marketing audit pins campaign shapes and the
hospitality audit pins hotel/travel shapes, but
nothing pinned the established OCaml fashion/
apparel library surface (found 2026-12-29):
garment sizing and pattern making, textile and
fabric handling, fashion-week/runway catalogues,
footwear/jewellery and cosmetics/skincare are how
fashion software is written, and a user project
written against one of them has no step here.
Census: all 443 tracked .ml name none of the 213
fashion/apparel words below (apparel/garment/
textile/fabric/sewing/tailoring/couture/boutique/
wardrobe/outfit/runway/designer/luxury/
merchandising/size_chart/sizing/fit_model/
pattern_making/draping/embroidery/knitting/
weaving/dyeing/lookbook/fast_fashion/thrift/
sneaker/footwear/handbag/jewelry/watchmaking/
eyewear/sunglasses/cosmetics/makeup/skincare/
perfume/fragrance/lipstick/mascara/nail_polish/
haircare/salon/barber/spa/fashion_week/menswear/
womenswear/activewear/swimwear/lingerie/
streetwear/tuxedo/blazer/hoodie/jeans/dress/
shirt/leather/cotton/wool/silk/denim/polyester/
cashmere/zipper/collar/sleeve/scarf/gloves/
heels/sandals/boots/earrings/necklace/bracelet/
diamond/pearl/ruby/emerald/sapphire/gold/silver/
moisturizer/cleanser/serum/sunscreen/shampoo/
manicure/pedicure/massage/aromatherapy etc.),
quoted or bare; fashion/clothing/uniform/button/
needle/stitch/seam/seams/belt/tie/ties/sock/facial
appear only exactly as censused -- ad-hoc fashion
and clothing metaphors, uniform value shapes,
notty button/needle/seam names, tie-breaking,
socket shorthand and facial in grapheme prose,
not a fashion library -- and no tracked fashion/
apparel-token path exists besides this audit. The
surface here is the vendored stdlib core plus the
SA extern host contract; catalogue and product
data is the host side of the contract,
deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent fashion/apparel-library names appear
  nowhere in any tracked .ml, quoted included;
- fashion/clothing/uniform/button/needle/stitch/
  seam/seams/belt/tie/ties/sock/facial totals
  exactly as censused;
- no tracked fashion/apparel-token path besides
  this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_fashion_apparel_library_surface_audit.py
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

ZERO_WORDS = ['apparel', 'garment', 'garments', 'textile', 'textiles', 'fabric', 'fabrics', 'sewing', 'tailoring', 'couture', 'boutique', 'boutiques', 'wardrobe', 'wardrobes', 'outfit', 'outfits', 'runway', 'runways', 'designer', 'designers', 'luxury', 'merchandising', 'size_chart', 'sizing', 'fit_model', 'pattern_making', 'draping', 'embroidery', 'knitting', 'weaving', 'dyeing', 'lookbook', 'capsule_collection', 'fast_fashion', 'sustainable_fashion', 'thrift', 'vintage_clothing', 'sneaker', 'sneakers', 'footwear', 'handbag', 'handbags', 'jewelry', 'jewellery', 'watchmaking', 'eyewear', 'sunglasses', 'cosmetics', 'makeup', 'skincare', 'perfume', 'fragrance', 'lipstick', 'foundation', 'mascara', 'nail_polish', 'haircare', 'salon', 'barber', 'spa', 'garment_dye', 'season_collection', 'resale_platform', 'yoga_studio', 'pilates', 'fashion_week', 'fashion_show', 'fashion_designer', 'fashion_house', 'fashion_brand', 'fashion_industry', 'clothing_line', 'clothing_brand', 'clothing_store', 'menswear', 'womenswear', 'childrenswear', 'activewear', 'sportswear', 'swimwear', 'lingerie', 'underwear', 'outerwear', 'streetwear', 'workwear', 'uniforms', 'dress_code', 'black_tie', 'evening_gown', 'wedding_dress', 'bridal', 'groom', 'tuxedo', 'tuxedos', 'blazer', 'blazers', 'hoodie', 'hoodies', 'sweater', 'sweaters', 'cardigan', 'jeans', 'trousers', 'shorts', 'leggings', 'blouse', 'blouses', 'skirt', 'dress', 'dresses', 'shirt', 'shirts', 'pants', 'shoes', 'shoe', 'hat', 'hats', 'coat', 'coats', 'leather', 'cotton', 'wool', 'silk', 'denim', 'polyester', 'nylon', 'linen', 'velvet', 'satin', 'chiffon', 'cashmere', 'tweed', 'corduroy', 'suede', 'fur', 'faux_fur', 'zipper', 'zippers', 'buttons', 'needles', 'stitches', 'stitching', 'hem', 'hems', 'collar', 'collars', 'cuff', 'cuffs', 'sleeve', 'sleeves', 'pocket', 'pockets', 'scarves', 'glove', 'gloves', 'mitten', 'mittens', 'socks', 'stockings', 'tights', 'heels', 'sandals', 'boots', 'boot', 'loafers', 'stilettos', 'pumps', 'flats', 'ballet_flats', 'earrings', 'necklace', 'necklaces', 'bracelet', 'bracelets', 'anklet', 'brooch', 'pendant', 'pendants', 'gemstone', 'gemstones', 'diamond', 'diamonds', 'pearl', 'pearls', 'ruby', 'rubies', 'emerald', 'emeralds', 'sapphire', 'sapphires', 'gold', 'silver', 'platinum', 'moisturizer', 'cleanser', 'toner', 'serum', 'sunscreen', 'exfoliator', 'shampoo', 'conditioner', 'hair_dye', 'haircut', 'haircuts', 'manicure', 'pedicure', 'facials', 'massage', 'massages', 'aromatherapy', 'essential_oils', 'bath_bomb', 'candle_making']
QUOTED_ZERO = ['"apparel"', '"garment"', '"boutique"', '"runway"', '"cosmetics"', '"skincare"']
WORD_TOTALS = {'fashion': 1, 'clothing': 2, 'uniform': 6, 'button': 7, 'needle': 23, 'stitch': 6, 'seam': 13, 'seams': 4, 'belt': 1, 'tie': 8, 'ties': 8, 'sock': 13, 'facial': 2}
SELF = "scripts/ocaml_fashion_apparel_library_surface_audit.py"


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
check("absent fashion/apparel-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent fashion/apparel-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"fashion|apparel|garment|textile|boutique|cosmetics|skincare|runway", p.lower())
    and p != SELF)
check("no tracked fashion/apparel-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
