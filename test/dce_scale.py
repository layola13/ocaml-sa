#!/usr/bin/env python3
"""Scale readings for dead-code elimination, on synthetic programs
shaped like the real target rather than like hello.

The target is a few hundred thousand lines flattened into one .sa,
so the questions here are not whether elimination works on a small
program -- test/dce.py answers that -- but whether the analysis
itself stays linear and what a data module costs. Three shapes:

- A long chain of functions nobody calls, and the same chain called
  from the end. A chain is the worst case for an analysis that
  iterates to a fixpoint in rounds, because every round learns one
  more link; a worklist should not care how deep it is.
- A catalog-shaped data module: thousands of string literals in one
  list, concatenated at initialization, the way the target embeds
  its model snapshot. Used, it is real code and stays. Unused but
  still concatenated, it also stays, because the concatenation is a
  call and calls are effects -- the reading makes that cost visible
  instead of leaving it as a surprise at link time.
- The same literals as a plain list nobody reads, which is pure
  allocation and should vanish entirely.

This is a readings script, not a gate: it prints times and line
counts and fails only when a program gives the wrong answer or a
shape that should disappear does not. Run it when the analysis or
the generator's scale behaviour changes, and put the numbers in
RESULT.
"""
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work", "dce_scale")
os.makedirs(WORK, exist_ok=True)
COMPILER = os.path.join(HERE, "_build", "default", "bin", "main.exe")


def run(cmd, env=None, timeout=600):
    e = dict(os.environ)
    e.update(env or {})
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, timeout=timeout, env=e)
    return p, time.time() - t0


STATS_RE = re.compile(r"dce\[[a-z]+\]: (\d+) -> (\d+) lines,")

# Calibrated on the RESULT readings at the default sizes: the dead
# chain went 160,607 -> 5,037 lines and the pure list 336,512 ->
# 4,639, while the live chain and the used concat kept over 70%.
# The ceiling keeps a small DCE_SCALE_N/DCE_SCALE_DATA run honest:
# what remains after elimination is mostly the stdlib floor, so a
# vanish shape must land under it however small the input was.
VANISH_CEILING = 12000

# Five shapes: dead chain vanish, live chain stay, data list
# vanish, concat used stay, concat unused stay.  Pinned so a
# dropped shape fails instead of shrinking the readings.
EXPECTED_SHAPES = 5


def shrink_ok(expect, before, after):
    if expect == "vanish":
        return after * 10 < before or (after < before and after < VANISH_CEILING)
    if expect == "stay":
        return after * 2 > before
    return False


def measure(name, source, build=False, expect=None):
    path = os.path.join(WORK, name + ".ml")
    with open(path, "w") as fh:
        fh.write(source)
    full, t_full = run([COMPILER, "--no-dce", path, "-o",
                        os.path.join(WORK, name + "_full.sa")])
    if full.returncode != 0:
        print(f"{name}: frontend failed\n{full.stderr.decode()[-600:]}")
        return None
    got, t_dce = run([COMPILER, "--dce-stats", path, "-o",
                      os.path.join(WORK, name + ".sa")])
    if got.returncode != 0:
        print(f"{name}: dce failed\n{got.stderr.decode()[-600:]}")
        return None
    stats = got.stderr.decode().strip()
    line = (f"{name}: frontend {t_full:.2f}s, with dce {t_dce:.2f}s; {stats}")
    verdict = True
    if expect is not None:
        m = STATS_RE.search(stats)
        if m is None:
            line += f"; NO STATS LINE for expect={expect}"
            verdict = False
        elif not shrink_ok(expect, int(m.group(1)), int(m.group(2))):
            line += f"; SHAPE DID NOT {expect.upper()}"
            verdict = False
    if build:
        p, t_build = run([os.path.join(HERE, "compile.sh"), path, "-o",
                          os.path.join(WORK, name)])
        if p.returncode != 0:
            print(line + f"; BUILD FAILED {p.stderr.decode()[-400:]}")
            return None
        out, _ = run([os.path.join(WORK, name)], timeout=60)
        ref, _ = run(["ocaml", path], timeout=120)
        ok = out.stdout == ref.stdout and out.returncode == ref.returncode
        line += (f"; whole compile {t_build:.2f}s, "
                 f"{'matches stock' if ok else 'WRONG ANSWER'} "
                 f"{out.stdout[:80]!r}")
        print(line)
        return ok and verdict
    print(line)
    return verdict


def chain(n, live):
    lines = ["let f0 x = x + 1"]
    for i in range(1, n):
        lines.append(f"let f{i} x = f{i-1} (x + 1)")
    if live:
        lines.append(f"let () = print_int (f{n-1} 0); print_newline ()")
    else:
        lines.append('let () = print_endline "chain unused"')
    return "\n".join(lines) + "\n"


def catalog(n, mode):
    # 100-character literals, distinct, the shape of a base64 snapshot
    # split across lines.
    lits = []
    for i in range(n):
        body = (f"{i:06d}" * 20)[:100]
        lits.append(f'      "{body}";')
    joined = "\n".join(lits)
    if mode == "list":
        return (f"let data =\n    [\n{joined}\n    ]\n"
                'let () = print_endline "data unused"\n')
    use = ('let () = print_int (String.length snapshot); print_newline ()\n'
           if mode == "used" else 'let () = print_endline "snapshot unused"\n')
    return (f'let snapshot =\n  String.concat ""\n    [\n{joined}\n    ]\n'
            + use)


def main():
    n = int(os.environ.get("DCE_SCALE_N", "3000"))
    d = int(os.environ.get("DCE_SCALE_DATA", "8000"))
    results = [
        measure(f"chain_dead_{n}", chain(n, live=False), build=True,
                expect="vanish"),
        measure(f"chain_live_{n}", chain(n, live=True), build=True,
                expect="stay"),
        measure(f"data_list_{d}", catalog(d, "list"), build=True,
                expect="vanish"),
        measure(f"data_concat_used_{d}", catalog(d, "used"), build=True,
                expect="stay"),
        measure(f"data_concat_unused_{d}", catalog(d, "unused"),
                expect="stay"),
    ]
    if len(results) != EXPECTED_SHAPES:
        print(f"dce-scale: FAIL {len(results)} shapes, "
              f"expected {EXPECTED_SHAPES}")
        sys.exit(1)
    if any(r is not True for r in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
