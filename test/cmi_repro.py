#!/usr/bin/env python3
"""The .cmi cache in the forkservers, held to byte reproducibility.

With OCAML_SA_CMI_CACHE=1 a forkserver loads each task's hot
project .cmi dependencies into Env's cache before it forks the
worker, so the pairing of tasks to servers decides who loaded what
first. The history would be in the
bytes three ways -- loading refreshes a signature's identifiers
with fresh stamps, cmi_crcs records every persistent unit the
process loaded, and declaration uids come from a counter -- and
the worker answers all three before anyone downstream reads the
file: it resets the uid counter, then rewrites the .cmi it wrote
with identifier stamps renumbered by first occurrence in the
signature and exactly the imports the graph guarantees.

What is asserted here is the property, not the speed: the same
project at one job and at four, with the server cache on at a threshold
that caches everything and with the pool off entirely, and with each cache layer deleted under the
others, writes the same .cmi bytes and the same SA chunks every
time. The project is shaped for the ways history could leak -- a
diamond so servers share hot dependencies, unrelated branches so
a server's cache holds units a later task never mentions,
includes and aliases so a dependency's refreshed identifiers land
in a dependent's signature, functors and destructive substitution,
GADTs, open types and extension constructors, polymorphic variants
with open and closed rows, inline records, recursive modules,
first-class modules, a lone interface, and interfaces over
implementations. Stock ocamlc also has to keep reading the
canonical files, CRCs included, and an unrelated unit's interface
edit must not move a neighbour's .cmi, which is the case a
snapshot design would have broken.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work_cmi_repro")
# Success-path check total, pinned: base/output/cmi-count/stock
# (4) + seven jobs/cache variants at build + .cmi + SA each (21)
# + warm (2) + fragments-deleted (3) + cmi-deleted (3) +
# unrelated-edit build, four neighbours, side moves, output (7).
# The summary otherwise only reports derived passed/failed, and
# the surface audit does not name build_it's per-label build
# check, so deleting it (12 runtime checks) shrank the gate
# silently; a dropped check must fail instead of passing with
# fewer claims about .cmi byte reproducibility.
EXPECTED_TOTAL = 40
passed, failed = 0, []


def check(name, ok, detail=""):
    global passed
    if ok:
        passed += 1
        print("ok   %s %s" % (name, detail))
    else:
        failed.append(name)
        print("FAIL %s %s" % (name, detail))


def run(cmd, env=None, cwd=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(cmd, capture_output=True, text=True, env=e, cwd=cwd)


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


FILES = {
    "base.ml": """\
type 'a tree = Leaf | Node of 'a tree * 'a * 'a tree
type _ gadt = Int : int gadt | Str : string gadt
type record = { mutable x : int; y : string }
type open_t = ..
type open_t += A of int | B
type t = C of { a : int; b : string } | D of int
exception Exn of int * string
module type S = sig
  type t
  val zero : t
  val add : t -> t -> t
  module Sub : sig val f : t -> int end
end
module type S1 = S with type t := int
module F (X : S) = struct
  type t = X.t list
  let run l = List.map X.Sub.f l
  module G = X.Sub
end
module M = struct
  type u = U of int
  let g (U n) = n
  let h = 3
end
let poly : 'a 'b. ('a -> 'b) -> 'a list -> 'b list = List.map
let variant = function `A n -> n | `B s -> String.length s | `C -> 0
let gad : type a. a gadt -> a = function Int -> 1 | Str -> "s"
let first_class (module X : S1) = X.Sub.f X.zero
module rec Rec : sig val f : int -> int end = struct
  let f n = if n <= 0 then 0 else Rec.f (n - 1) + 1
end
type 'a v2 = ([> `A of int ] as 'a)
type 'a v3 = ([< `A of int | `B ] as 'a)
let lbl ~a ?(b = 1) c = a + b + c
""",
    "mid.ml": """\
include Base.M
module A2 = Base
module G = Base.F (struct
  type t = int
  let zero = 0
  let add = ( + )
  module Sub = struct let f x = x + 1 end
end)
type t = Base.record
type 'a t2 = 'a Base.tree
let use r = r.Base.x + g (U 3) + h
type Base.open_t += C of string
exception E2 = Base.Exn
module type S2 = Base.S with type t = int
module H (X : S2) = struct let v = X.add X.zero X.zero end
type v = [ `A of int | `B of string | `C ]
let run l = G.run l
""",
    "side.ml": """\
(* An unrelated branch: a server that served this first holds it
   in cache when Mid's task arrives, and Mid's .cmi must not say
   so. *)
type t = D of float | E of (int * string) list
module M = struct
  let x = 1
  let y = List.map string_of_int [ 1; 2 ]
  type u = U of string
end
let l : (string, int) Hashtbl.t = Hashtbl.create 16
let s = String.concat "," M.y
module F (X : sig type t end) = struct type t = X.t option let none = None end
let n = 7
""",
    "side2.ml": """\
include Side.M
let m = Side.n + x
type t = Side.t
module G = Side.F (struct type t = int end)
let v : G.t = Some m
""",
    "store.mli": """\
type t = private { a : int; b : Base.record }
val make : Base.record -> t
module M : sig val g : Mid.t -> int end
module type S = Base.S with type t = string
type _ g = A : int g | B : string g
val poly : 'a. 'a Base.tree -> int
type v = [ `X of int | `Y ]
exception E of Base.record
""",
    "store.ml": """\
type t = { a : int; b : Base.record }
let make b = { a = b.Base.x; b }
module M = struct let g r = Mid.use r end
module type S = Base.S with type t = string
type _ g = A : int g | B : string g
let rec poly = function
  | Base.Leaf -> 0
  | Base.Node (l, _, r) -> 1 + poly l + poly r
type v = [ `X of int | `Y ]
exception E of Base.record
""",
    "lone.mli": """\
module type Shared = sig
  type t
  val show : t -> string
  module Inner : sig val n : int end
end
type 'a box = { v : 'a }
""",
    "top.ml": """\
include Mid
module N = Mid.G
let a = Mid.use { Base.x = 1; y = "a" }
let b = Base.gad Base.Int
type 'a s = 'a Mid.t2
module I = Mid.H (struct
  type t = int
  let zero = 0
  let add = ( + )
  module Sub = struct let f x = x end
end)
let c = I.v
let d = Store.M.g { Base.x = 2; y = "b" }
module type Sh = Lone.Shared
let e = Side2.m
let f = Base.Rec.f 4
""",
    "main.ml": """\
let () =
  Printf.printf "%d %d %d %d %s\\n" Top.a Top.b Top.d Top.f
    (String.concat "," (List.map string_of_int (Top.run [ 1; 2 ])))
""",
}


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    proj = os.path.join(WORK, "proj")
    os.makedirs(proj)
    for name, text in FILES.items():
        write(os.path.join(proj, name), text)
    out = os.path.join(WORK, "prog")
    build = os.path.join(proj, "_ocaml_sa_build")

    def snapshot():
        cmis = {f: open(os.path.join(build, f), "rb").read()
                for f in sorted(os.listdir(build)) if f.endswith(".cmi")}
        d = out + ".units"
        chunks = {f: open(os.path.join(d, f), "rb").read()
                  for f in sorted(os.listdir(d)) if f.endswith(".sa")}
        return cmis, chunks

    def build_it(label, env, cold=True):
        if cold:
            shutil.rmtree(build, ignore_errors=True)
            shutil.rmtree(out + ".units", ignore_errors=True)
            for suffix in ("", ".sa", ".sa.idx"):
                try:
                    os.remove(out + suffix)
                except FileNotFoundError:
                    pass
        r = run([os.path.join(HERE, "compile.sh"), "--separate",
                 "--project", proj, "-o", out], env)
        check(label + " build", r.returncode == 0,
              r.stderr[-400:] if r.returncode else "")
        if r.returncode:
            return None
        return snapshot()

    base = build_it("jobs2", {"OCAML_SA_JOBS": "2"})
    if base is None:
        print("cmi-repro: %d passed, %d failed" % (passed, len(failed)))
        return 1
    check("output", run([out]).stdout == "7 1 8 4 2,3\n",
          repr(run([out]).stdout))
    check("every unit wrote a .cmi", len(base[0]) == 8,
          ",".join(sorted(base[0])))

    # Stock ocamlc reads the canonical files, CRCs included: the
    # kept import list and the recomputed own CRC have to mean the
    # same thing to the official checker.
    ref = os.path.join(WORK, "ref")
    os.makedirs(ref)
    ok = True
    for f in ("mid.ml", "top.ml", "main.ml", "store.ml"):
        rr = run(["ocamlc", "-c", "-no-keep-locs", "-I", build,
                  "-stop-after", "typing",
                  "-o", os.path.join(ref, f[:-3] + ".cmo"), "./" + f],
                 cwd=proj)
        ok = ok and rr.returncode == 0
        if rr.returncode:
            print(rr.stderr[-300:])
    check("stock ocamlc reads the canonical .cmi files", ok)

    for label, env in (
            ("jobs1", {"OCAML_SA_JOBS": "1"}),
            ("jobs4", {"OCAML_SA_JOBS": "4"}),
            ("cmi-cache", {"OCAML_SA_JOBS": "2",
                           "OCAML_SA_CMI_CACHE": "1",
                           "OCAML_SA_CMI_HOT": "1"}),
            ("cmi-cache-jobs1", {"OCAML_SA_JOBS": "1",
                                 "OCAML_SA_CMI_CACHE": "1",
                                 "OCAML_SA_CMI_HOT": "1"}),
            ("cmi-cache-jobs4", {"OCAML_SA_JOBS": "4",
                                 "OCAML_SA_CMI_CACHE": "1",
                                 "OCAML_SA_CMI_HOT": "1"}),
            ("no-pool", {"OCAML_SA_JOBS": "2",
                         "OCAML_SA_NO_WORKER_POOL": "1"}),
            ("no-cache-at-all", {"OCAML_SA_JOBS": "3",
                                 "OCAML_SA_NO_CACHE": "1"})):
        snap = build_it(label, env)
        check(label + " .cmi bytes identical", snap and snap[0] == base[0])
        check(label + " SA chunks identical", snap and snap[1] == base[1])

    # Hot layers deleted one at a time. Fragments gone under good
    # .cmi files rechecks and regenerates every unit; .cmi files
    # gone under good fragments is the type-only path. Neither may
    # move a byte, which is where a history-dependent cache would
    # show itself as a cold build that disagrees with a hot one.
    snap = build_it("warm", {"OCAML_SA_JOBS": "2"}, cold=False)
    check("warm bytes identical", snap == base)
    shutil.rmtree(os.path.join(build, ".unit-cache"), ignore_errors=True)
    os.remove(os.path.join(build, ".frontend-key"))
    snap = build_it("fragments-deleted", {"OCAML_SA_JOBS": "4"}, cold=False)
    check("fragments-deleted .cmi identical", snap and snap[0] == base[0])
    check("fragments-deleted SA identical", snap and snap[1] == base[1])
    for f in os.listdir(build):
        if f.endswith(".cmi"):
            os.remove(os.path.join(build, f))
    os.remove(os.path.join(build, ".frontend-key"))
    snap = build_it("cmi-deleted", {"OCAML_SA_JOBS": "1"}, cold=False)
    check("cmi-deleted .cmi identical", snap and snap[0] == base[0])
    check("cmi-deleted SA identical", snap and snap[1] == base[1])

    # An unrelated unit's interface edit. Side grows a value, so
    # Side and its dependents move; Base, Mid and Store do not
    # depend on Side, and their .cmi bytes must not move even
    # though a server may well have Side's new .cmi in cache when
    # it serves them.
    with open(os.path.join(proj, "side.ml"), "a") as f:
        f.write("let extra = 11\n")
    snap = build_it("unrelated-edit", {"OCAML_SA_JOBS": "2"})
    if snap:
        for unit in ("base.cmi", "mid.cmi", "store.cmi", "lone.cmi"):
            check("unrelated edit leaves %s" % unit,
                  snap[0][unit] == base[0][unit])
        check("unrelated edit moves side.cmi",
              snap[0]["side.cmi"] != base[0]["side.cmi"])
        check("unrelated edit output",
              run([out]).stdout == "7 1 8 4 2,3\n")

    if passed + len(failed) != EXPECTED_TOTAL:
        failed.append("case total %d != %d"
                      % (passed + len(failed), EXPECTED_TOTAL))
        print("FAIL case total %d != %d"
              % (passed + len(failed) - 1, EXPECTED_TOTAL))
    print("cmi-repro: %d passed, %d failed%s"
          % (passed, len(failed), (" " + ",".join(failed)) if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
