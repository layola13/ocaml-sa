#!/usr/bin/env python3
"""AI-style CLI programs, run for real against stock.

Each program in test/cli is the kind of thing an AI writes when
asked for a small tool -- pipelines, folds, Printf tables,
Option/Result chains, Arg, file work -- because that is the code
this compiler will actually be fed. Every program runs in two
fresh sandboxes with the same fixture, once under stock 4.14.1 and
once as our binary, and stdout, stderr, the exit code and the whole
directory afterwards have to match. argv.(0) differs, so error
messages get it normalised out.
"""
import filecmp
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work", "cli")

FIXTURE = {
    "a.txt": "the cat sat\non the mat\nthe dog watched the cat\n",
    "b.txt": "one two\nthree\n",
    "app.log": "DEBUG starting up\nINFO ready\nWARN disk is nearly full\n"
               "ERROR connection refused\nINFO retrying\n"
               "this line has no level\nERROR giving up\n",
    "sales.csv": "name,category,amount\napples,fruit,12.50\n"
                 "pears,fruit,3.25\nnails,hardware,40\n"
                 "screws,hardware,not-a-number\nbroken,row\n"
                 "plums,fruit,0.1\n",
    "notes.txt": "the cat and the dog\nthe cat slept\nCATS everywhere\n",
    "src/main.ml": "let () = print_endline \"hi\"\n",
    "src/lib/util.ml": "let id x = x\n" * 200,
    "src/README": "readme\n" * 50,
}

RUNS = {
    "wc": [["a.txt"], ["a.txt", "b.txt", "missing.txt"]],
    "log_filter": [["app.log"], ["-l", "WARN", "app.log"], ["-l", "DEBUG", "app.log"]],
    "csv_sum": [["sales.csv"]],
    "tree": [["src"]],
    "replace": [["cat", "fox", "notes.txt"], ["zebra", "x", "a.txt"], []],
    "top_words": [["a.txt"], ["-n", "3", "notes.txt"], ["--version"], ["-help"]],
}

# Roster totals, pinned so a deleted program or run cannot shrink
# the gate silently: 6 programs, 14 runs (wc 2 + log_filter 3 +
# csv_sum 1 + tree 1 + replace 3 + top_words 4).
EXPECTED_PROGRAMS = 6
EXPECTED_RUNS = 14


def sandbox(path):
    shutil.rmtree(path, ignore_errors=True)
    for name, text in FIXTURE.items():
        p = os.path.join(path, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write(text)


def tree(path):
    out = {}
    for root, _, files in os.walk(path):
        for f in files:
            p = os.path.join(root, f)
            out[os.path.relpath(p, path)] = open(p, "rb").read()
    return out


def main():
    total_runs = sum(len(v) for v in RUNS.values())
    if len(RUNS) != EXPECTED_PROGRAMS or total_runs != EXPECTED_RUNS:
        print(f"cli: FAIL roster {len(RUNS)} programs/{total_runs} runs, "
              f"expected {EXPECTED_PROGRAMS}/{EXPECTED_RUNS}")
        return 1
    os.makedirs(WORK, exist_ok=True)
    programs = sorted(RUNS)
    runs = failed = 0
    for name in programs:
        src = os.path.join(HERE, "test", "cli", name + ".ml")
        binary = os.path.join(WORK, name)
        build = subprocess.run([os.path.join(HERE, "compile.sh"), src, "-o", binary],
                               capture_output=True, text=True)
        if build.returncode != 0:
            print(f"  {name}: build failed\n{build.stdout[-800:]}{build.stderr[-800:]}")
            failed += 1
            continue
        refbin = binary + ".ref"
        subprocess.run(["ocamlc", "-o", refbin, src], check=True,
                       capture_output=True)
        for args in RUNS[name]:
            runs += 1
            results = []
            for label, exe in (("ref", refbin), ("got", binary)):
                box = os.path.join(WORK, f"{name}.box.{label}")
                sandbox(box)
                r = subprocess.run([exe] + args, cwd=box, capture_output=True,
                                   timeout=30)
                results.append((r.stdout.replace(exe.encode(), b"PROG"),
                                r.stderr.replace(exe.encode(), b"PROG"),
                                r.returncode, tree(box)))
            if results[0] != results[1]:
                failed += 1
                print(f"  {name} {args}: differs")
                for what, a, b in zip(("stdout", "stderr", "exit", "tree"),
                                      results[0], results[1]):
                    if a != b:
                        print(f"    {what}: stock {a!r:.400}\n            ours  {b!r:.400}")
    print(f"cli: {len(programs)} programs, {runs} runs against stock, "
          f"{failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
