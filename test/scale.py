#!/usr/bin/env python3
"""The scale shapes a large real program has and a corpus does not.

The ococ probe found three of them in one afternoon: data tables as
flat array literals too big for any single function (outlining moves
the whole literal into a helper whose root it then is, so the helper
is the one that comes back too long), snapshots as thousands of
string literals under String.concat, and a main that grows by ten
lines per initialization chunk with no gate on it. The cases here
generate those shapes at the sizes that broke, run them against
stock 4.14.1, and read the generated SA as well, because a program
that prints the right answer out of a 4,897-line function has not
actually passed.
"""
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work", "scale")
shutil.rmtree(WORK, ignore_errors=True)
os.makedirs(WORK)
failures = []


def check(name, ok, detail=""):
    if not ok:
        failures.append(f"{name}: {detail}")


def functions(path):
    cur, out = None, {}
    for line in open(path):
        m = re.match(r"^@(\w+)\(", line)
        if m and not line.startswith("@const"):
            cur = m.group(1)
            out[cur] = 0
        elif cur and line.strip():
            out[cur] += 1
    return out


def run_case(name, source, project=None):
    """Compile stock and ours, compare stdout, hand back our .sa."""
    d = os.path.join(WORK, name)
    os.makedirs(d, exist_ok=True)
    if project:
        for fn, text in project.items():
            open(os.path.join(d, fn), "w").write(text)
        files = subprocess.run(["ocamldep", "-sort"] + sorted(project),
                               cwd=d, capture_output=True, text=True).stdout.split()
        stock = subprocess.run(["ocamlc", "-o", "stock"] + files, cwd=d,
                               capture_output=True, text=True)
        build = [os.path.join(HERE, "compile.sh"), "--project", d,
                 "-o", os.path.join(d, "prog")]
    else:
        src = os.path.join(d, name + ".ml")
        open(src, "w").write(source)
        stock = subprocess.run(["ocamlc", "-o", "stock", src], cwd=d,
                               capture_output=True, text=True)
        build = [os.path.join(HERE, "compile.sh"), src,
                 "-o", os.path.join(d, "prog")]
    if stock.returncode:
        failures.append(f"{name}: stock would not build\n{stock.stderr}")
        return None
    want = subprocess.run([os.path.join(d, "stock")], capture_output=True)
    for f in os.listdir(d):
        if f.endswith((".cmi", ".cmo")):
            os.remove(os.path.join(d, f))
    built = subprocess.run(build, capture_output=True, text=True)
    if built.returncode:
        failures.append(f"{name}: build failed\n{built.stdout}{built.stderr}")
        return None
    got = subprocess.run([os.path.join(d, "prog")], capture_output=True)
    check(name, got.stdout == want.stdout and got.returncode == want.returncode,
          f"stock {want.stdout!r} ours {got.stdout!r}")
    sa = os.path.join(d, "prog.sa")
    funcs = functions(sa)
    worst = max(funcs.items(), key=lambda kv: kv[1])
    check(name, worst[1] <= 2000, f"largest function {worst}")
    return sa, funcs


pairs = "; ".join(f'({i}, "s{i % 97}")' for i in range(2000))
floats = "; ".join(f"{i}.5" for i in range(500))
order = "; ".join(f"(order := {i} :: !order; {i})" for i in range(400))
cap = "; ".join(f"(k + {i}, s)" for i in range(600))
nested = "; ".join(
    "[|" + "; ".join(str(i * 1000 + j) for j in range(200)) + "|]"
    for i in range(10))
pieces = ["p%04d-abcdefghij" % i for i in range(3000)]
lit = lambda xs: "[" + "; ".join('"' + x + '"' for x in xs) + "]"
raising = "; ".join(
    f'(if {i} = 250 then failwith "boom" else {i})' for i in range(500))

big = f"""
let a = [|{pairs}|]
let fa = [|{floats}|]
let order = ref []
let oa = [|{order}|]
let make k s = [|{cap}|]
let nested = [|{nested}|]
let snap = String.concat "" {lit(pieces)}
let sep = String.concat "-" {lit(pieces[:500])}
let chain = {" ^ ".join('"c%03d"' % i for i in range(400))}
let tail () = String.concat "" {lit(pieces[:1000])}
let notfolded x = String.concat "" ["pre-"; x; "-post"]
module I64 = Int64
module A = struct module I = Int32 end
let sha_like x =
  let module I = Int32 in
  let ( +: ) = I.add in
  let ( ^: ) = I.logxor in
  let ( &: ) = I.logand in
  let ( |: ) = I.logor in
  let ( ~: ) = I.lognot in
  let rol x n = I.logor (I.shift_left x n) (I.shift_right_logical x (32 - n)) in
  rol (x +: (x ^: ~:x) &: x |: 7l) 5
let sum s = let n = ref 0 in String.iter (fun c -> n := !n + Char.code c) s; !n
let () =
  Printf.printf "%d %d %s %.1f\\n" (Array.length a) (fst a.(1999))
    (snd a.(1999)) fa.(499);
  (* Right to left, across chunk boundaries too. *)
  Printf.printf "order %d %d %d\\n" (List.hd !order) (List.nth !order 399) oa.(399);
  let c = make 1000 "x" in
  Printf.printf "cap %d %s nested %d\\n" (fst c.(599)) (snd c.(3)) nested.(9).(199);
  (try let _ = [|{raising}|] in print_endline "no exn"
   with Failure m -> Printf.printf "exn %s\\n" m);
  Printf.printf "%d %d %d %d %s\\n" (String.length snap) (sum snap)
    (String.length sep) (sum chain) (notfolded "MID");
  let x = tail () and y = tail () in
  Printf.printf "fresh %b eq %b\\n" (x == y) (x = y);
  Printf.printf "%ld %Ld %ld\\n" (sha_like 123456789l) (I64.mul 6L 7L)
    (A.I.add 1l 2l);
  let module L = Lazy in
  (try ignore (L.force (lazy (raise L.Undefined))); print_endline "no"
   with L.Undefined -> print_endline "lazy-undefined");
  Gc.full_major ();
  Printf.printf "gc %d %s %.1f\\n" (fst a.(777)) (snd a.(777)) fa.(123)
"""
got = run_case("big", big)
if got:
    sa, funcs = got
    text = open(sa).read()
    longest = max(len(l) for l in text.splitlines())
    check("big", longest > 40000,
          f"the snapshot should be one const, longest line {longest}")

# A dead table goes whole: the fill helpers are pure and the block
# threads through their results, so nothing roots them.
src = os.path.join(WORK, "dead.ml")
open(src, "w").write(f'let a = [|{pairs}|]\nlet () = print_endline "hi"\n')
subprocess.run([os.path.join(HERE, "_build/default/bin/main.exe"), src,
                "-o", os.path.join(WORK, "dead.sa")], check=True)
check("dead", "array_fill" not in open(os.path.join(WORK, "dead.sa")).read(),
      "a dead 2000-entry table survived elimination")

# One unit with far more initialization chunks than main should hold,
# each chunk carrying a register the next one needs, so the segment
# boundary falls inside the unit and the carry has to cross it.
items = ["let x0 = 0"]
for i in range(1, 700):
    arr = "; ".join(str(j) for j in range(40))
    items.append(f'let x{i} = x{i-1} + Array.length [|{arr}|] '
                 f'+ String.length "abc{i % 10}"')
items.append('let () = Printf.printf "%d %d\\n" x699 x350')
got = run_case("chunks", "\n".join(items) + "\n")
if got:
    sa, funcs = got
    segs = [n for n in funcs if n.startswith("ocaml_init_segment_")]
    check("chunks", bool(segs), "no segment functions")
    check("chunks", funcs["main"] < 600, f"main is {funcs['main']} lines")

# Many units, the shape the probe measured at 1,532 lines of main for
# 87 modules.
project = {}
for i in range(130):
    if i == 0:
        project[f"u{i:03d}.ml"] = "let v = 1\nlet t = [|0;1;2|]\n"
    else:
        project[f"u{i:03d}.ml"] = (f"let v = U{i-1:03d}.v + 1\n"
                                    f"let t = [|{i}; U{i-1:03d}.v|]\n"
                                    f'let s = "unit{i}"\n')
project["main.ml"] = ('let () = Printf.printf "%d %d %s %d\\n" '
                      "U129.v U129.t.(0) U065.s U000.v\n")
got = run_case("many", None, project)
if got:
    sa, funcs = got
    segs = [n for n in funcs if n.startswith("ocaml_init_segment_")]
    check("many", bool(segs), "no segment functions")
    check("many", funcs["main"] < 600, f"main is {funcs['main']} lines")

if failures:
    print("\n".join(failures))
    sys.exit(1)
print("scale: big tables, a folded snapshot, aliases, 700 chunks in "
      "one unit and 130 units all match stock, every function under 2000")
