#!/usr/bin/env python3
"""Audit: the OCaml transportation-library surface.

The geospatial audit pins geojson/GDAL and the
robotics audit pins ROS/sensors, but nothing
pinned the established OCaml transportation /
logistics library surface (found 2026-12-29):
GTFS/transit feeds, airlines/flights, railways,
shipping/freight, fleet/warehouse and route
planning are how transport software is written,
and a user project written against one of them
has no step here. Census: all 443 tracked .ml
name none of the transportation library words
below (logistics/freight/airline/airport/
aviation/gtfs/transit/subway/railway/train/
taxi/ferry/maritime/vessel/warehouse/fleet/
vehicle/truck/courier/parcel/shipment/routing/
navigation/gps/traffic/highway/timetable/
passenger/customs/tariff/supply_chain etc.),
quoted or bare; Transport/shipping/cargo/flight/
port/container/containers/inventory/delivery/
Delivery/tracking/route/routes/toll/road/roads/
parking/reservation/Reservation/dispatch/driver/
fuel appear only exactly as censused -- compiler
in-flight, socket-port, container, route and
driver senses, not a transportation library --
and no tracked path carries a transportation
token besides this audit. The surface here is
the vendored stdlib core plus the SA extern host
contract; transport data is the host side of
the contract, deliberately. That shape should
change only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent transportation-library names appear
  nowhere in any tracked .ml, quoted included;
- Transport/shipping/cargo/flight/port/container/
  containers/inventory/delivery/Delivery/tracking/
  route/routes/toll/road/roads/parking/reservation/
  Reservation/dispatch/driver/fuel totals exactly
  as censused;
- no tracked transportation-token path besides
  this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_transportation_library_surface_audit.py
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

ZERO_WORDS = ['transportation', 'logistics', 'Logistics', 'Shipping', 'freight', 'Freight', 'Cargo', 'airline', 'Airline', 'airlines', 'Flight', 'flights', 'airport', 'Airport', 'aircraft', 'Aircraft', 'aviation', 'Aviation', 'pilot', 'Pilot', 'runway', 'gtfs', 'GTFS', 'transit', 'Transit', 'subway', 'Subway', 'railway', 'Railway', 'railroad', 'Railroad', 'train', 'Train', 'trains', 'locomotive', 'bus', 'Bus', 'buses', 'taxi', 'Taxi', 'uber', 'Uber', 'lyft', 'rideshare', 'ferry', 'Ferry', 'maritime', 'Maritime', 'vessel', 'Vessel', 'Port', 'harbor', 'Harbor', 'Container', 'warehouse', 'Warehouse', 'Inventory', 'fleet', 'Fleet', 'vehicle', 'Vehicle', 'vehicles', 'truck', 'Truck', 'trucks', 'courier', 'Courier', 'deliveries', 'parcel', 'Parcel', 'parcels', 'shipment', 'Shipment', 'shipments', 'Route', 'routing', 'Routing', 'navigation', 'Navigation', 'gps', 'GPS', 'traffic', 'Traffic', 'congestion', 'Toll', 'highway', 'Highway', 'Road', 'bridge', 'Bridge', 'tunnel', 'Tunnel', 'Parking', 'itinerary', 'Itinerary', 'booking', 'Booking', 'ticket', 'Ticket', 'tickets', 'passenger', 'Passenger', 'passengers', 'timetable', 'Timetable', 'customs', 'Customs', 'tariff', 'Tariff', 'tariffs', 'supply_chain', 'last_mile', 'Dispatch', 'Driver', 'drivers', 'mileage', 'Fuel', 'diesel', 'gasoline', 'electric_vehicle', 'charging_station']
QUOTED_ZERO = ['"gtfs"', '"airline"', '"railway"', '"logistics"', '"freight"', '"fleet"']
WORD_TOTALS = {'Transport': 2, 'shipping': 3, 'cargo': 1, 'flight': 12, 'port': 57, 'container': 21, 'containers': 4, 'inventory': 5, 'delivery': 5, 'Delivery': 1, 'tracking': 2, 'route': 15, 'routes': 13, 'toll': 2, 'road': 12, 'roads': 1, 'parking': 1, 'reservation': 24, 'Reservation': 1, 'dispatch': 7, 'driver': 54, 'fuel': 4}
SELF = "scripts/ocaml_transportation_library_surface_audit.py"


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
check("absent transportation-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent transportation-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"transportation|logistics|shipping|freight|airline|flight|railway|gtfs|transit|fleet|courier|parcel", p.lower())
    and p not in (SELF,
        "scripts/ocaml_logistics_supply_chain_library_surface_audit.py",
        "scripts/type_transition_contract_audit.py"))
check("no tracked transportation-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
