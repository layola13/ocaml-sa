#!/usr/bin/env python3
"""Audit: the OCaml geospatial-library surface.

The scientific audit pins the GSL/Lacaml absence and
the gui/image/game audits pin the media and game
library absence, but nothing pinned the established
OCaml geospatial library surface (found 2026-12-29):
geojson/GDAL/PROJ bindings are how OCaml programs
handle maps, coordinates and projections, and a user
project written against one of them has no step here.
Census: all 443 tracked .ml name none of the
geospatial library words below (geojson/GDAL/PROJ/
latitude/longitude/gps/leaflet/mapbox/shapefile/
postgis etc.), quoted or bare; bearing/location/
Location/locations/maps appear only exactly as
censused -- frontend source-location and English
senses, not a geospatial library (map/Map are the
stdlib functor sense, covered by the map audit) --
no tracked geo file (geojson/shp/kml/gpx/tif) and no
tracked path carries a geospatial-library token
besides this audit.
The surface here is the vendored stdlib numeric core
plus arrays over the SA extern host contract;
projection/GIS kernels are the host side of the
contract, deliberately.
That shape should change only deliberately, not
drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent geospatial-library names appear nowhere in
  any tracked .ml, quoted names included;
- the words bearing/location/Location/locations/maps
  count exactly as censused;
- no tracked geospatial-library-token path besides
  this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_geospatial_library_surface_audit.py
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

ZERO_WORDS = ['geojson', 'Geojson', 'GeoJSON', 'gdal', 'Gdal', 'GDAL', 'proj', 'Proj', 'PROJ', 'latitude', 'Latitude', 'longitude', 'Longitude', 'gps', 'GPS', 'geospatial', 'Geospatial', 'cartography', 'Cartography', 'leaflet', 'Leaflet', 'mapbox', 'Mapbox', 'openstreetmap', 'OpenStreetMap', 'osm', 'OSM', 'geocoding', 'Geocoding', 'geocode', 'Geocode', 'coordinates', 'Coordinates', 'coordinate', 'Coordinate', 'wgs84', 'WGS84', 'mercator', 'Mercator', 'shapefile', 'Shapefile', 'kml', 'KML', 'gpx', 'GPX', 'geotiff', 'GeoTIFF', 'raster', 'Raster', 'gis', 'GIS', 'spatial', 'Spatial', 'topology', 'Topology', 'polygon', 'Polygon', 'polygons', 'geolocation', 'Geolocation', 'altitude', 'Altitude', 'compass', 'Compass', 'Bearing', 'haversine', 'Haversine', 'vincenty', 'Vincenty', 'proj4', 'Proj4', 'postgis', 'PostGIS', 'spatialite', 'SpatiaLite']
QUOTED_ZERO = ['"geojson"', '"gdal"', '"proj"', '"leaflet"', '"mapbox"', '"geospatial"']
WORD_COUNTS = {'bearing': {'bin/dce.ml': 1, 'bin/main.ml': 2, 'stdlib/unix.ml': 1, 'test/corpus/109_alloc_cuts.ml': 1}, 'location': {'bin/main.ml': 6, 'stdlib/printexc.ml': 3, 'test/corpus/57_polyvariant_patterns.ml': 1}, 'Location': {'bin/main.ml': 44, 'bin/spawn_plan.ml': 9}, 'locations': {'bin/main.ml': 5, 'stdlib/printexc.ml': 4}, 'maps': {'bin/dce.ml': 1, 'bin/main.ml': 5, 'bin/spawn_plan.ml': 2, 'stdlib/unix.ml': 1, 'test/printexc_notty/tcattr.ml': 1}}
SELF = "scripts/ocaml_geospatial_library_surface_audit.py"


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
check("absent geospatial-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent geospatial-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_COUNTS.items()):
    counts = {}
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            counts[p] = n
    check("word count %s exactly as censused" % word,
          counts == expected, str(counts))
paths = sorted(
    p for p in tracked
    if re.search(r"geojson|gdal|geospatial|shapefile|leaflet|mapbox", p.lower())
    and p != SELF)
check("no tracked geospatial-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
