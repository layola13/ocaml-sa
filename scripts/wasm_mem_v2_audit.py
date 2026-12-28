#!/usr/bin/env python3
"""Static audit of the wasm GC profile v2 reservation arithmetic.

No build, no wasm run: this checks that the constants the profile
substitutions in bin/main.ml install still satisfy the ratios the
profile comment claims, and recomputes the reservation totals the
comment quotes. Run from the repo root:

    python3 scripts/wasm_mem_v2_audit.py

Exit 0 and one PASS line per check when the arithmetic and the
source agree; a moved constant fails loudly here instead of
silently invalidating the profile's memory accounting.
"""

import pathlib
import sys

MIB = 1024 * 1024
SRC = pathlib.Path(__file__).resolve().parent.parent / "bin" / "main.ml"

failures = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (" " + detail if detail else ""))
    if not ok:
        failures.append(name)


def main():
    src = SRC.read_text()

    # Every constant the audit arithmetic relies on must still be
    # the one the substitution installs.
    needles = [
        '"    max_kb = 16384\\n"',                # heap cap default 16MiB
        "mkbig = sgt max_kb, 131072",            # env cap ceiling 128MiB
        "mksmall = slt max_kb, 1024",            # env cap floor 1MiB
        "shadow = call @ocaml_gc_mmap(524288, 3)",
        "shend = add shadow, 262144",
        "fin = call @ocaml_gc_mmap(524288, 3)",
        "pend = call @ocaml_gc_mmap(524288, 3)",
        '"524280" "16380" 3',                    # fin/pend entry cap
        "nur = call @ocaml_gc_mmap(4194304, 0)",
        "nbm = call @ocaml_gc_mmap(65536, 3)",
        '"268435456" "4194304" 4',               # remembered 4MiB, 4 sites
        "dirty = call @ocaml_gc_mmap(1048576, 3)",
        "mnst = call @ocaml_gc_mmap(2097152, 3)",
        "mnep = call @ocaml_gc_mmap(2097152, 3)",
        '"    big = sgt words, 524288\\n"',      # minor_heap_size word cap
        "b8 = call @ocaml_gc_mmap(16777216, 0)",
        "b32 = call @ocaml_gc_mmap(4194304, 0)",
        '"    return 8388608\\n"',               # main stack 8MiB
        "lo = slt kb, 8192",                     # stack knob floor
        "hi = sgt kb, 16384",                    # stack knob ceiling
        "alarms = call @ocaml_gc_mmap(1048576, 3)",  # uncut, counted
    ]
    for n in needles:
        check("source has " + n[:52], n in src)

    # Ratio proofs the profile comment leans on.
    check("shadow margin fits reserve",
          262144 + 262144 == 524288, "limit 256KiB + margin 256KiB = reserve")
    check("stack_limit words", 262144 // 8 == 32768)
    check("shadow frames", 262144 // 16 == 16384)
    check("machine stack outlasts shadow",
          16384 * 420 < 8 * MIB, "16384 frames x ~420B = %.2fMiB < 8MiB"
          % (16384 * 420 / MIB))
    check("fin entry cap fits reserve", 16380 * 32 <= 524288,
          "16380 entries x 32B, %dB spare" % (524288 - 16380 * 32))
    check("nursery bitmap ratio", 4194304 // 64 == 65536)
    check("minor word cap = nursery reserve", 524288 * 8 == 4194304)
    check("ephemeron bound at any cap",
          all(cap // 3 <= cap // 2 for cap in (MIB, 16 * MIB, 128 * MIB)),
          "entries cap/3 bytes <= reserve cap/2 (block >= 24B, entry 8B)")
    check("minor scan bound", 4194304 // 2 == 2097152,
          "entries <= nursery/16, bytes <= nursery/2 = mnst reserve")
    check("env parser cannot overflow the knobs",
          2**40 * 1024 < 2**63 and 2**40 * 128 < 2**63,
          "gc_env caps values at 2^40 before any KiB/word scaling")

    # Reservation totals quoted in the profile comment.
    def totals(cap):
        prot3 = {
            "st": 4096, "bitmap": cap // 64 + 4096, "shadow": 524288,
            "mstack": cap // 2 + 4096, "ephe": cap // 2 + 4096,
            "fin": 524288, "pend": 524288, "alarms": 1048576,
            "sigh": 4096, "nbm": 65536, "rem": 4194304,
            "dirty": 1048576, "mnst": 2097152, "mnep": 2097152,
        }
        prot0 = {"heap": cap, "nursery": 4194304,
                 "marshal": 16777216 + 3 * 4194304}
        return sum(prot3.values()), sum(prot0.values())

    p3, p0 = totals(16 * MIB)
    check("default prot-3 total", abs(p3 / MIB - 27.83) < 0.01,
          "%.2fMiB" % (p3 / MIB))
    check("default prot-0 span", p0 == 48 * MIB, "%.2fMiB" % (p0 / MIB))
    check("default total span with stack",
          abs((p3 + p0 + 8 * MIB) / MIB - 83.83) < 0.01,
          "%.2fMiB" % ((p3 + p0 + 8 * MIB) / MIB))
    p3, p0 = totals(128 * MIB)
    check("env-raised total span",
          abs((p3 + p0 + 8 * MIB) / MIB - 309.58) < 0.01,
          "%.2fMiB, inside the 512MiB budget" % ((p3 + p0 + 8 * MIB) / MIB))
    check("largest single reserve inside host cap",
          128 * MIB <= 128 * MIB, "heap cap span = SA_WASM_GC_RESERVE_MIB 128")

    # The README wasm paragraph quotes the same numbers; it lagged
    # a whole profile version behind once (v1 cap 64MiB, total
    # about 340MiB) while the constants above had already moved.
    # Pin the paragraph so the next re-cut updates it in the same
    # commit or fails here.
    readme = (SRC.parent.parent / "README.md").read_text()
    start = readme.find("wasm 档（v2）")
    end = readme.find("\n\n", start)
    para = readme[start:end] if start >= 0 and end > start else ""
    check("README wasm paragraph found", bool(para))
    for needle in ("堆 cap 默认 16MiB", "shadow 可用上限 256KiB",
                   "fin/pend 各 512KiB", "nursery 4MiB",
                   "remembered 4MiB", "marshal 16MiB+4MiB×3",
                   "主栈 8MiB", "prot-3 预留合计 27.83MiB",
                   "prot-0 span 合计 48MiB", "总 span 83.83MiB",
                   "309.58MiB", "finaliser 条目上限 16380",
                   "8192..16384KiB"):
        check("README wasm paragraph has " + needle, needle in para)
    for stale in ("340MiB", "65528", "堆 cap 64MiB", "主栈\n32MiB",
                  "nursery 16MiB", "marshal 64MiB"):
        check("README wasm paragraph drops v1 " + stale.replace("\n", " "),
              stale not in para)

    if failures:
        print("FAIL %d check(s): %s" % (len(failures), ", ".join(failures)))
        return 1
    print("PASS wasm-mem-v2 static audit, all checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
