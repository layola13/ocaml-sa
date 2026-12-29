#!/usr/bin/env python3
"""Audit: the OCaml logistics/supply-chain-library surface.

The transportation audit pins vehicle/route shapes, the
retail audit pins storefront shapes and the manufacturing
audit pins factory shapes, but nothing pinned the
established OCaml logistics/supply-chain library surface
(found 2026-12-29): warehouse management (WMS),
inventory/reorder planning, shipment tracking, freight
and customs are how goods software is written, and a
user project written against one of them has no step
here. Census: all 443 tracked .ml name none of the 212
logistics/supply-chain words below (logistics/
supply_chain/warehouse/shipment/freight/pallet/
barcode/sku/courier/parcel/customs/tariff/procurement/
supplier/purchase_order/waybill/consignee/depot/
fulfillment/stocktake/lead_time/cold_chain/intermodal/
last_mile/fleet/telematics/cross_dock/putaway/carton/
rfid/conveyor/inbound/outbound/incoterms/reefer/
hazmat/shelf_life/traceability/quarantine/bonded/
demurrage/sortation/locker/drone_delivery etc.),
quoted or bare; inventory/shipping/cargo/dispatch/
dispatched/container/containers/vendor/delivery/
delivered/reorder/slotting/manifest/tms/lane/lanes/hub
appear only exactly as censused -- compiler inventories,
code shipping, dispatch tables, value containers, vendor
strings, signal delivery, manifest files and SIMD lanes,
not a logistics library -- and no tracked
logistics/supply-chain-token path exists besides this
audit. The surface here is the vendored stdlib core plus
the SA extern host contract; goods data and carrier/
warehouse-system access is the host side of the
contract, deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent logistics-supply-chain-library names appear
  nowhere in any tracked .ml, quoted included;
- inventory/shipping/cargo/dispatch/dispatched/
  container/containers/vendor/delivery/delivered/
  reorder/slotting/manifest/tms/lane/lanes/hub totals
  exactly as censused;
- no tracked logistics-supply-chain-token path besides
  this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_logistics_supply_chain_library_surface_audit.py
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

ZERO_WORDS = ['logistics', 'supply_chain', 'supplychain', 'warehouse', 'warehousing', 'shipment', 'shipments', 'freight', 'pallet', 'pallets', 'forklift', 'barcode', 'barcodes', 'sku', 'skus', 'picking', 'packing', 'courier', 'couriers', 'parcel', 'parcels', 'customs', 'tariff', 'tariffs', 'procurement', 'supplier', 'suppliers', 'vendors', 'purchase_order', 'purchase_orders', 'requisition', 'deliveries', 'tracking_number', 'waybill', 'bill_of_lading', 'lading', 'consignor', 'consignee', 'depot', 'depots', 'distribution_center', 'fulfillment', 'fulfilment', 'stockroom', 'stocktake', 'reorder_point', 'lead_time', 'safety_stock', 'cold_chain', 'refrigerated', 'truckload', 'less_than_truckload', 'intermodal', 'drayage', 'transshipment', 'cross_dock', 'crossdocking', 'last_mile', 'route_optimization', 'fleet', 'fleets', 'telematics', 'geofence', 'proof_of_delivery', 'returns_management', 'reverse_logistics', 'damaged_goods', 'shortage', 'shortages', 'overstock', 'understock', 'cycle_count', 'bin_location', 'putaway', 'wave_picking', 'batch_picking', 'zone_picking', 'carton', 'cartons', 'crate', 'crates', 'shrink_wrap', 'label_printer', 'shipping_label', 'manifests', 'packing_list', 'asn', 'edi_856', 'gtin', 'upc', 'ean', 'rfid', 'rfid_tag', 'rfid_tags', 'conveyor', 'conveyors', 'sorter', 'sorters', 'dock_door', 'loading_dock', 'unloading', 'inbound', 'outbound', 'inbound_logistics', 'outbound_logistics', 'third_party_logistics', '3pl', '4pl', 'freight_forwarder', 'freight_forwarding', 'customs_broker', 'import_duty', 'export_duty', 'harmonized_code', 'incoterms', 'fob', 'cif', 'exw', 'ddp', 'dhl', 'fedex', 'ups', 'usps', 'maersk', 'hapag', 'cosco', 'evergreen', 'container_ship', 'bulk_carrier', 'tanker_port', 'port_terminal', 'stevedore', 'demurrage', 'detention', 'chassis', 'intermodal_container', 'teu', 'feu', 'twenty_foot', 'forty_foot', 'reefer', 'reefers', 'hazardous_materials', 'hazmat', 'dangerous_goods', 'msds', 'safety_data_sheet', 'shelf_life', 'expiry_date', 'expiration_date', 'lot_number', 'batch_number', 'serial_number', 'traceability', 'recall', 'recalls', 'quarantine', 'quarantined', 'bonded_warehouse', 'free_trade_zone', 'bonded', 'duty_free', 'bonded_goods', 'transit_time', 'dwell_time', 'turnaround_time', 'on_time_delivery', 'otif', 'fill_rate', 'order_accuracy', 'perfect_order_rate', 'warehouse_management', 'wms', 'transportation_management', 'yard_management', 'yard', 'yms', 'dock_scheduling', 'appointment_scheduling', 'carrier', 'carriers', 'carrier_selection', 'rate_shopping', 'freight_rate', 'freight_rates', 'origin_destination', 'od_pair', 'hub_and_spoke', 'hubs', 'spoke', 'spokes', 'sortation', 'sortation_center', 'delivery_station', 'locker', 'lockers', 'pickup_point', 'pickup_points', 'drop_off', 'drop_off_point', 'vending_machine', 'parcel_locker', 'smart_locker', 'drone_delivery', 'autonomous_delivery', 'sidewalk_robot', 'delivery_robot', 'quantity', 'quantities', 'transit', 'dwell', 'appointment']
QUOTED_ZERO = ['"logistics"', '"warehouse"', '"shipment"', '"freight"', '"supply_chain"', '"customs"']
WORD_TOTALS = {'inventory': 5, 'shipping': 3, 'cargo': 1, 'dispatch': 7, 'dispatched': 1, 'container': 21, 'containers': 4, 'vendor': 4, 'delivery': 5, 'delivered': 3, 'reorder': 2, 'slotting': 1, 'manifest': 20, 'tms': 5, 'lane': 2, 'lanes': 2, 'hub': 1}
SELF = "scripts/ocaml_logistics_supply_chain_library_surface_audit.py"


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
check("absent logistics-supply-chain-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent logistics-supply-chain-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"logistics|supply_chain|warehouse|shipment|freight|inventory|courier|parcel|customs", p.lower())
    and p != SELF)
check("no tracked logistics-supply-chain-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
