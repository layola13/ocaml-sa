#!/usr/bin/env python3
"""Audit: the OCaml food/restaurant-library surface.

The retail audit pins e-commerce/cart, the hospitality
audit pins hotels/travel booking and the agriculture
audit pins farms/crops, but nothing pinned the
established OCaml food/restaurant library surface
(found 2026-12-29): restaurants/menus/recipes,
ingredients/cuisines and delivery platforms are how
food software is written, and a user project written
against one of them has no step here. Census: all 443
tracked .ml name none of the food-library words below
(restaurant/menu/recipe/chef/cuisine/ingredient/
catering/michelin/yelp/doordash/takeout/allergen/
vegan/cookbook etc.), quoted or bare; kitchen/waiter
appear only exactly as censused -- example-record and
condition-variable waiting senses, not a food library
-- and no tracked path carries a restaurant/recipe/
culinary token besides this audit (release_recipe is
the release procedure, not a recipe book). The surface
here is the vendored stdlib core plus the SA extern
host contract; menu and order data is the host side of
the contract, deliberately. That shape should change
only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent food-restaurant-library names appear nowhere
  in any tracked .ml, quoted included;
- kitchen/waiter totals exactly as censused;
- no tracked food-restaurant-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_food_restaurant_library_surface_audit.py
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

ZERO_WORDS = ['restaurant', 'restaurants', 'menu', 'menus', 'recipe', 'recipes', 'chef', 'chefs', 'cuisine', 'cuisines', 'ingredient', 'ingredients', 'dish', 'dishes', 'meal', 'meals', 'dining', 'diner', 'cafe', 'cafes', 'bakery', 'bakeries', 'coffee', 'tea', 'wine', 'beer', 'cocktail', 'cocktails', 'pizza', 'burger', 'burgers', 'sushi', 'ramen', 'pasta', 'salad', 'salads', 'dessert', 'desserts', 'lunch', 'dinner', 'brunch', 'catering', 'caterer', 'table_booking', 'waitress', 'bartender', 'barista', 'sommelier', 'michelin', 'yelp', 'opentable', 'grubhub', 'doordash', 'ubereats', 'deliveroo', 'just_eat', 'food_delivery', 'takeout', 'takeaway', 'allergen', 'allergens', 'nutrition_label', 'calorie_count', 'vegan', 'vegetarian', 'gluten_free', 'organic', 'farm_to_table', 'tasting_menu', 'prix_fixe', 'omakase', 'bistro', 'trattoria', 'tavern', 'pub', 'brewery', 'distillery', 'vineyard', 'winery', 'cellar', 'pantry', 'fridge', 'freezer', 'oven', 'stove', 'grill', 'fryer', 'recipe_book', 'cookbook', 'culinary', 'gastronomy', 'foodie', 'eatery', 'canteen', 'cafeteria', 'pizzeria', 'steakhouse', 'seafood', 'barbecue', 'bbq', 'noodle', 'noodles', 'dumpling', 'dumplings', 'taco', 'tacos', 'burrito', 'sandwich', 'sandwiches', 'soup', 'soups', 'appetizer', 'appetizers', 'entree', 'entrees', 'beverage', 'beverages', 'espresso', 'latte', 'cappuccino', 'matcha', 'smoothie', 'juice', 'juices', 'bakery_item', 'pastry', 'pastries', 'bread', 'breads', 'cheese', 'cheeses', 'chocolate', 'chocolates']
QUOTED_ZERO = ['"restaurant"', '"menu"', '"recipe"', '"chef"', '"cuisine"', '"catering"']
WORD_TOTALS = {'kitchen': 1, 'waiter': 10}
SELF = "scripts/ocaml_food_restaurant_library_surface_audit.py"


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
check("absent food-restaurant-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent food-restaurant-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"restaurant|recipe|culinary|food_restaurant", p.lower())
    and p not in (SELF, "scripts/release_recipe_audit.py"))
check("no tracked food-restaurant-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
