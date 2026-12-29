#!/usr/bin/env python3
"""Audit: the OCaml astronomy/space-library surface.

The scientific audit pins GSL/BLAS/FFTW numerics, the
geospatial audit pins geojson/GDAL and the weather
audit pins forecasts/GRIB, but nothing pinned the
established OCaml astronomy/space library surface
(found 2026-12-29): star catalogues/ephemerides,
telescope control, orbital mechanics and FITS/WCS
handling are how astronomy software is written, and
a user project written against one of them has no
step here. Census: all 443 tracked .ml name none of
the astronomy/space words below (astronomy/telescope/
planet/galaxy/nebula/asteroid/comet/orbit/satellite/
spacecraft/astronaut/nasa/constellation/cosmology/
exoplanet/pulsar/quasar etc.), quoted or bare;
astronomical/star/iss/universe/sun/fits appear only
exactly as censused -- budget metaphor, star-operator
and printf senses, a generated SA variable, the
stock-universe sense, a corpus string and the
ordinary verb -- not an astronomy library -- and no
tracked path carries an astronomy/space token
besides this audit. The surface here is the vendored
stdlib core plus the SA extern host contract;
catalogue and ephemeris data is the host side of
the contract, deliberately. That shape should change
only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent astronomy-space-library names appear
  nowhere in any tracked .ml, quoted included;
- astronomical/star/iss/universe/sun/fits totals
  exactly as censused;
- no tracked astronomy-space-token path besides
  this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_astronomy_space_library_surface_audit.py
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

ZERO_WORDS = ['astronomy', 'astronomer', 'telescope', 'telescopes', 'observatory', 'planet', 'planets', 'planetary', 'stars', 'stellar', 'galaxy', 'galaxies', 'nebula', 'supernova', 'asteroid', 'asteroids', 'comet', 'comets', 'meteor', 'meteors', 'orbit', 'orbits', 'orbital', 'satellite', 'satellites', 'spacecraft', 'rocket', 'rockets', 'astronaut', 'astronauts', 'cosmonaut', 'nasa', 'esa', 'spacex', 'lunar', 'solar_eclipse', 'eclipse', 'eclipses', 'constellation', 'constellations', 'zodiac', 'astrology', 'horoscope', 'cosmology', 'astrophysics', 'exoplanet', 'exoplanets', 'pulsar', 'pulsars', 'quasar', 'quasars', 'black_hole', 'black_holes', 'dark_matter', 'cosmic', 'cosmos', 'universes', 'milky_way', 'mars', 'venus', 'jupiter', 'saturn', 'mercury', 'neptune', 'uranus', 'pluto', 'moons', 'suns', 'earth', 'earths', 'gravity', 'gravitational', 'relativity', 'spacetime', 'light_year', 'light_years', 'parsec', 'parsecs', 'redshift', 'blueshift', 'doppler', 'kepler', 'hubble', 'webb', 'spitzer', 'chandra', 'wcs', 'astrometry', 'photometry', 'spectroscopy', 'spectrograph', 'coronagraph', 'perihelion', 'aphelion', 'solstice', 'equinox', 'zenith', 'nadir', 'azimuth', 'altitude', 'declination', 'right_ascension', 'ecliptic', 'celestial', 'ephemeris', 'almanac', 'planetarium', 'stargazing', 'meteor_shower', 'aurora', 'auroras', 'magnetosphere', 'ionosphere', 'exosphere', 'troposphere', 'stratosphere', 'mesosphere', 'thermosphere']
QUOTED_ZERO = ['"astronomy"', '"telescope"', '"planet"', '"galaxy"', '"orbit"', '"satellite"']
WORD_TOTALS = {'astronomical': 4, 'star': 2, 'iss': 6, 'universe': 2, 'sun': 1, 'fits': 51}
SELF = "scripts/ocaml_astronomy_space_library_surface_audit.py"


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
check("absent astronomy-space-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent astronomy-space-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"astronom|telescope|planet|galaxy|cosmos|spaceflight|astronomy_space", p.lower())
    and p != SELF)
check("no tracked astronomy-space-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
