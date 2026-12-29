#!/usr/bin/env python3
"""Audit: the OCaml weather-library surface.

The energy audit pins power/energy, the geospatial
audit pins geojson/GDAL and the agriculture audit
pins farm/crop, but nothing pinned the established
OCaml weather/climate library surface (found
2026-12-29): forecasts, meteorological observation,
GRIB/NetCDF grids and storm warnings are how
weather software is written, and a user project
written against one of them has no step here.
Census: all 443 tracked .ml name none of the
weather-library words below (weather/climate/
forecast/meteorology/temperature/humidity/rainfall/
precipitation/snowfall/dewpoint/celsius/fahrenheit/
kelvin/thermometer/hygrometer/anemometer/grib/
netcdf/openweathermap/accuweather/noaa/ecmwf/
hurricane/tornado/cyclone/typhoon/blizzard/drought/
heatwave/monsoon/pollen/uv_index/air_quality/
climatology/isotherm/isobar/thunderstorm/lightning/
hail/fog/frost/snowpack/sunrise/sunset/solstice/
equinox/seasonal/rainy/sunny/cloudy/drizzle etc.),
quoted or bare; avalanche appears only exactly as
censused -- the splitmix64 hash-avalanche sense in
bin/dce.ml, not a weather library -- and no tracked
path carries a weather token besides this audit.
The surface here is the vendored stdlib core plus
the SA extern host contract; forecast/observation
data is the host side of the contract, deliberately.
That shape should change only deliberately, not
drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent weather-library names appear nowhere in
  any tracked .ml, quoted included;
- avalanche total exactly as censused;
- no tracked weather-token path besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_weather_library_surface_audit.py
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

ZERO_WORDS = ['weather', 'Weather', 'climate', 'Climate', 'forecast', 'Forecast', 'meteorology', 'meteorological', 'Meteorological', 'temperature', 'humidity', 'rainfall', 'precipitation', 'snowfall', 'wind_speed', 'barometric', 'pressure_hpa', 'dewpoint', 'dew_point', 'celsius', 'fahrenheit', 'kelvin', 'thermometer', 'hygrometer', 'anemometer', 'satellite_imagery', 'storm', 'hurricane', 'tornado', 'cyclone', 'typhoon', 'blizzard', 'drought', 'heatwave', 'monsoon', 'el_nino', 'la_nina', 'grib', 'GRIB', 'netcdf', 'NetCDF', 'openweathermap', 'weatherapi', 'accuweather', 'noaa', 'NOAA', 'ecmwf', 'ECMWF', 'metoffice', 'wunderground', 'climacell', 'pollen', 'uv_index', 'air_quality', 'aqi', 'ozone_layer', 'greenhouse_emissions', 'carbon_footprint', 'climatology', 'paleoclimate', 'isotherm', 'isobar', 'cold_front', 'warm_front', 'thunderstorm', 'lightning', 'hail', 'fog', 'mist', 'frost', 'freeze_thaw', 'snowpack', 'wildfire_smoke', 'tide_chart', 'moon_phase', 'sunrise', 'sunset', 'solstice', 'equinox', 'season', 'seasons', 'seasonal', 'rainy', 'sunny', 'cloudy', 'overcast', 'drizzle', 'shower', 'showers']
QUOTED_ZERO = ['"weather"', '"climate"', '"forecast"', '"hurricane"', '"celsius"', '"netcdf"']
WORD_TOTALS = {'avalanche': 6}
SELF = "scripts/ocaml_weather_library_surface_audit.py"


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
check("absent weather-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent weather-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"weather|climate|forecast|hurricane|netcdf", p.lower())
    and p != SELF)
check("no tracked weather-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
