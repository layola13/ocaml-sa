#!/usr/bin/env python3
"""Audit: the OCaml electronics/embedded-library surface.

The robotics audit pins ROS/sensor shapes, the
manufacturing audit pins SCADA/PLC shapes and the
platform-target audit pins target triples, but nothing
pinned the established OCaml electronics/embedded
library surface (found 2026-12-29): GPIO/I2C/SPI/UART
bus access, Arduino/Raspberry Pi and microcontroller
support, and circuit simulation (SPICE) are how
embedded software is written, and a user project
written against one of them has no step here. Census:
all 443 tracked .ml name none of the
electronics/embedded words below (electronics/
microcontroller/arduino/raspberry/gpio/i2c/spi/uart/
pwm/adc/dac/transistor/capacitor/resistor/schematic/
pcb/spice/kicad/verilog/vhdl/fpga/stm32/esp32/firmware/
bootloader/oscilloscope/voltage/ohm/impedance/hertz/
analog/waveform/ethernet/wifi/bluetooth/zigbee/lora/
nfc/rfid/antenna/modem/router etc.), quoted or bare;
embedded/relay/circuit/circuits/arm/charging/current/
signal/signals/digital/baud/rf/receiver/switch/
switches/hub appear only exactly as censused --
embedded data, short-circuit evaluation, target
architecture names, current state, Unix signals,
generated SA names and switch dispatch, not an
electronics library -- and the only circuit-token
tracked path besides this audit is the short-circuit
corpus probe. The surface here is the vendored stdlib
core plus the SA extern host contract; device and bus
access is the host side of the contract, deliberately.
That shape should change only deliberately, not drift
in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent electronics-embedded-library names appear
  nowhere in any tracked .ml, quoted included;
- embedded/relay/circuit/circuits/arm/charging/
  current/signal/signals/digital/baud/rf/receiver/
  switch/switches/hub totals exactly as censused;
- no tracked electronics-embedded-token path besides
  this audit and the short-circuit corpus probe;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_electronics_embedded_library_surface_audit.py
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

ZERO_WORDS = ['electronics', 'electronic', 'microcontroller', 'microcontrollers', 'arduino', 'raspberry', 'gpio', 'i2c', 'spi', 'uart', 'usart', 'pwm', 'adc', 'dac', 'sensor', 'sensors', 'actuator', 'actuators', 'servo', 'servos', 'stepper', 'motor', 'motors', 'relays', 'transistor', 'transistors', 'diode', 'diodes', 'capacitor', 'capacitors', 'resistor', 'resistors', 'inductor', 'inductors', 'schematic', 'schematics', 'pcb', 'pcbs', 'spice', 'ngspice', 'kicad', 'eagle', 'altium', 'verilog', 'vhdl', 'fpga', 'fpgas', 'asic', 'asics', 'stm32', 'esp32', 'esp8266', 'avr', 'pic', 'cortex', 'riscv', 'risc_v', 'mcu', 'mcus', 'soc', 'socs', 'firmware', 'bootloader', 'bootloaders', 'oscilloscope', 'multimeter', 'soldering', 'breadboard', 'jumper', 'jumpers', 'led', 'leds', 'lcd', 'oled', 'tft', 'touchscreen', 'keypad', 'buzzer', 'battery', 'batteries', 'lithium_ion', 'charger', 'chargers', 'voltage', 'voltages', 'currents', 'ampere', 'amperes', 'watt', 'watts', 'ohm', 'ohms', 'impedance', 'capacitance', 'inductance', 'frequency', 'frequencies', 'hertz', 'khz', 'mhz', 'ghz', 'analog', 'waveform', 'waveforms', 'parity', 'stop_bits', 'flow_control', 'serial_port', 'serial_ports', 'usb_c', 'thunderbolt', 'hdmi', 'ethernet', 'wifi', 'bluetooth', 'zigbee', 'lora', 'lorawan', 'nfc', 'rfid', 'antenna', 'antennas', 'radio', 'radios', 'transmitter', 'transmitters', 'receivers', 'modem', 'modems', 'router', 'routers', 'hubs']
QUOTED_ZERO = ['"gpio"', '"arduino"', '"microcontroller"', '"spice"', '"firmware"', '"raspberry"']
WORD_TOTALS = {'embedded': 10, 'relay': 6, 'circuit': 5, 'circuits': 1, 'arm': 45, 'charging': 1, 'current': 104, 'signal': 122, 'signals': 33, 'digital': 2, 'baud': 2, 'rf': 6, 'receiver': 5, 'switch': 55, 'switches': 11, 'hub': 1}
SELF = "scripts/ocaml_electronics_embedded_library_surface_audit.py"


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
check("absent electronics-embedded-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent electronics-embedded-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"electronic|embedded|arduino|raspberry|gpio|microcontroller|firmware|circuit", p.lower())
    and p not in (SELF, "test/corpus/06_short_circuit.ml"))
check("no tracked electronics-embedded-token path besides this audit and short-circuit probe",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
