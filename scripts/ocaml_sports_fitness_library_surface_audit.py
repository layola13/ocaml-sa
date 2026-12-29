#!/usr/bin/env python3
"""Audit: the OCaml sports/fitness-library surface.

The healthcare audit pins FHIR/HL7 and the hospitality
audit pins hotel/travel booking, but nothing pinned
the established OCaml sports/fitness library surface
(found 2026-12-29): matches/teams/athletes, Strava/
Garmin/Fitbit activity data and training/heart-rate/
calorie tracking are how sports software is written,
and a user project written against one of them has no
step here. Census: all 443 tracked .ml name none of
the sports-fitness-library words below (sports/
fitness/athlete/football/soccer/basketball/baseball/
tennis/golf/hockey/olympics/marathon/triathlon/
workout/gym/yoga/swimming/wrestling/stadium/
tournament/championship/scoreboard/standings/
playoffs/coach/players/teams/racing/medal/doping/
strava/garmin/fitbit/heart_rate/calories/pedometer/
weightlifting/crossfit/pilates/treadmill/dumbbell/
barbell/squat/deadlift/cardio/endurance/stamina/
nutrition/protein/hydration/wearable/cycling
etc.), quoted or bare; exercise/boxing/league/referee/
player/race/steps/running appear only exactly as censused --
compiler/test senses (value boxing, GC referee,
race conditions, loop steps), not a sports library --
and no tracked path carries a sports token besides
this audit. The surface here is the vendored stdlib
core plus the SA extern host contract; activity and
match data is the host side of the contract,
deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent sports-fitness-library names appear nowhere
  in any tracked .ml, quoted included;
- exercise/boxing/league/referee/player/race/steps/
  running
  totals exactly as censused;
- no tracked sports-fitness-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_sports_fitness_library_surface_audit.py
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

ZERO_WORDS = ['sports', 'Sport', 'Sports', 'fitness', 'Fitness', 'athlete', 'athletes', 'Athlete', 'football', 'soccer', 'basketball', 'baseball', 'tennis', 'golf', 'hockey', 'olympics', 'olympic', 'Olympic', 'marathon', 'triathlon', 'workout', 'workouts', 'gym', 'yoga', 'swimming', 'wrestling', 'stadium', 'tournament', 'tournaments', 'championship', 'scoreboard', 'standings', 'playoffs', 'coach', 'players', 'teams', 'racing', 'medal', 'medals', 'doping', 'strava', 'Strava', 'garmin', 'Garmin', 'fitbit', 'Fitbit', 'heart_rate', 'calories', 'pedometer', 'weightlifting', 'crossfit', 'CrossFit', 'pilates', 'treadmill', 'dumbbell', 'barbell', 'squat', 'deadlift', 'bench_press', 'pullup', 'pushup', 'plank', 'cardio', 'endurance', 'stamina', 'flexibility', 'mobility', 'nutrition', 'protein', 'supplement', 'supplements', 'hydration', 'sleep_tracker', 'wearable', 'wearables', 'gps_watch', 'cycling', 'sprinter', 'goalkeeper', 'striker', 'midfielder', 'quarterback', 'pitcher', 'batting', 'innings', 'touchdown', 'home_run', 'slam_dunk', 'knockout', 'sparring', 'judo', 'karate', 'taekwondo', 'fencing', 'archery', 'rowing', 'canoeing', 'kayaking', 'climbing', 'bouldering', 'surfing', 'skiing', 'snowboarding', 'skateboarding', 'volleyball', 'badminton', 'rugby', 'cricket', 'lacrosse', 'softball', 'bowling', 'boxing_gloves', 'training_plan', 'personal_trainer', 'bodybuilding', 'powerlifting', 'olympic_lifting', 'vo2max', 'lactate', 'recovery_score', 'strain_score']
QUOTED_ZERO = ['"sports"', '"fitness"', '"football"', '"strava"', '"garmin"', '"marathon"']
WORD_TOTALS = {'exercise': 2, 'boxing': 2, 'league': 1, 'referee': 10, 'player': 4, 'race': 16, 'steps': 11, 'running': 84}
SELF = "scripts/ocaml_sports_fitness_library_surface_audit.py"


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
check("absent sports-fitness-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent sports-fitness-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"sports|fitness|football|strava|garmin|marathon", p.lower())
    and p != SELF)
check("no tracked sports-fitness-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
