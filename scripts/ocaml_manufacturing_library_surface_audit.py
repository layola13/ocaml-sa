#!/usr/bin/env python3
"""Audit: the OCaml manufacturing-library surface.

The construction audit pins building/site, the
robotics audit pins ROS/sensors and the
transportation audit pins GTFS/logistics, but
nothing pinned the established OCaml manufacturing
library surface (found 2026-12-29): MES/SCADA/PLC
control, production lines, quality SPC and
MRP/ERP planning are how factory software is
written, and a user project written against one
of them has no step here. Census: all 443 tracked
.ml name none of the manufacturing-library words
below (manufacturing/factory/assembly_line/
production_line/scada/plc/mes/erp/mrp/machining/
milling/lathe/cnc/welding/conveyor/
quality_control/spc/six_sigma/lean_manufacturing/
kanban/just_in_time/work_order/bill_of_materials/
throughput/yield_rate/defect_rate/oee/downtime/
uptime/shift_schedule/workcell/robot_arm/actuator/
industrial_automation/process_control/modbus/
opcua/profibus/ethercat/siemens/fanuc/kuka/
supply_chain/procurement/warehouse_management/
tooling/serial_number/inspection/tolerance/
calibration/maintenance/spare_parts/plant etc.),
quoted or bare; assembly/production/machine/batch/
lot/bom/BOM appear only exactly as censused --
compiler request-assembly, captured-output,
abstract-machine, batching and Unicode byte-order
mark senses, not a manufacturing library -- and no
tracked path carries a manufacturing token besides
this audit. The surface here is the vendored
stdlib core plus the SA extern host contract;
factory/line data is the host side of the
contract, deliberately. That shape should change
only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent manufacturing-library names appear
  nowhere in any tracked .ml, quoted included;
- assembly/production/machine/batch/lot/bom/BOM
  totals exactly as censused;
- no tracked manufacturing-token path besides
  this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_manufacturing_library_surface_audit.py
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

ZERO_WORDS = ['manufacturing', 'Manufacturing', 'factory', 'Factory', 'assembly_line', 'production_line', 'scada', 'SCADA', 'plc', 'PLC', 'mes', 'MES', 'erp', 'ERP', 'mrp', 'MRP', 'machining', 'Machining', 'milling', 'lathe', 'cnc', 'CNC', 'welding', 'conveyor', 'Conveyor', 'quality_control', 'spc', 'SPC', 'six_sigma', 'lean_manufacturing', 'kanban', 'Kanban', 'just_in_time', 'work_order', 'bill_of_materials', 'inventory_turnover', 'yield_rate', 'defect_rate', 'oee', 'OEE', 'downtime', 'uptime', 'shift_schedule', 'workcell', 'robot_arm', 'robotic_arm', 'actuator', 'industrial_automation', 'process_control', 'pid_controller', 'modbus', 'Modbus', 'opcua', 'opc_ua', 'profibus', 'ethercat', 'EtherCAT', 'siemens', 'Siemens', 'allen_bradley', 'rockwell', 'fanuc', 'Fanuc', 'kuka', 'Kuka', 'supply_chain', 'procurement', 'Procurement', 'warehouse_management', 'wms', 'WMS', 'tooling', 'Tooling', 'serial_number', 'inspection', 'Inspection', 'tolerance', 'Tolerance', 'calibration', 'Calibration', 'maintenance', 'Maintenance', 'spare_parts', 'plant', 'Plant', 'throughput', 'supplier_chain', 'sourcing']
QUOTED_ZERO = ['"manufacturing"', '"factory"', '"scada"', '"kanban"', '"conveyor"', '"machining"']
WORD_TOTALS = {'assembly': 1, 'production': 2, 'machine': 38, 'batch': 14, 'lot': 3, 'bom': 1, 'BOM': 16}
SELF = "scripts/ocaml_manufacturing_library_surface_audit.py"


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
check("absent manufacturing-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent manufacturing-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"manufacturing|factory|scada|kanban|conveyor", p.lower())
    and p != SELF)
check("no tracked manufacturing-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
