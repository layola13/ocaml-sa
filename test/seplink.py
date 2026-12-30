#!/usr/bin/env python3
"""Separate linking, tested where an object boundary could show.

The splitter's claim is that the boundary is invisible: slots,
exception identifiers and DCE are all decided before the cut, and
the only things that cross an object are direct calls to the runtime
and code pointers inside vtables. So the cases here aim at exactly
those crossings, plus the two ways the backend's prelude could
quietly multiply state -- a second heap would still run, and a stub
shadowing an init chunk would exit 99 instead of initializing.

Stock 4.14.1 is the referee for program output, as everywhere else.
The single-file build is a second comparison where it earns its
keep, because a boundary bug that stock and ours shared by accident
would still show up as a difference between the two link shapes.
Structural checks read the manifest: a build that quietly fell back
to one object would pass every output test alone.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work_seplink")
passed, failed = 0, []
# Success-path check total, pinned so a check cannot silently
# vanish: separate project 6 (compare, manifest, runtime,
# one-heap, cache reuse, cached runs) + fine chunks 2 + no-DCE 1
# + uncaught 1 + the 9 test/projects 9 + segmented pair 4
# (compare + segments-in-runtime each) + asm guards 4 + object
# and prelude guards 6 (3 object labels, string data, 2 prelude)
# + ELF guards 8 (good, 6 labels, not-ELF) + direct-.o 7.
# Deleting one_heap_one_start once left the file compiling with
# no audit referencing it; the total gate now fails loud.
EXPECTED_TOTAL = 48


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
    return subprocess.run(cmd, capture_output=True, env=e, cwd=cwd)


def build(project, out, env=None, separate=True):
    cmd = [os.path.join(HERE, "compile.sh")]
    if separate:
        cmd.append("--separate")
    cmd += ["--project", project, "-o", out]
    r = run(cmd, env)
    if r.returncode != 0:
        print(r.stdout.decode(errors="replace"))
        print(r.stderr.decode(errors="replace"))
    return r.returncode == 0


def stock(project, out, unix=False):
    d = out + ".refdir"
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(project, d)
    for junk in ("_ocaml_sa_build",):
        shutil.rmtree(os.path.join(d, junk), ignore_errors=True)
    files = subprocess.run(
        "shopt -s nullglob; ocamldep -sort ./*.ml ./*.mli",
        shell=True, executable="/bin/bash", cwd=d,
        capture_output=True, text=True).stdout.split()
    cmd = ["ocamlc", "-o", "refbin"] + (["unix.cma"] if unix else []) + files
    r = subprocess.run(cmd, cwd=d, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        return None
    return os.path.join(d, "refbin")


def compare(name, binary, ref, args=()):
    a = run([binary] + list(args))
    b = run([ref] + list(args))
    ok = (a.stdout, a.stderr, a.returncode) == (b.stdout, b.stderr, b.returncode)
    check(name, ok, "(%d bytes, exit %d)" % (len(a.stdout), a.returncode)
          if ok else "\n  got %r %r %d\n  ref %r %r %d"
          % (a.stdout[:400], a.stderr[:200], a.returncode,
             b.stdout[:400], b.stderr[:200], b.returncode))
    return a


# One project that crosses every boundary on purpose. Init effects
# print in dependency order, a ref and a Hashtbl live in slots one
# unit writes and another reads, an exception declared in one unit
# is raised in a second and caught in a third, a functor applied
# across units carries a runtime block, a local exception draws from
# the buffer's counter on both sides, sqrt is a builtin only user
# code mentions (the runtime object has to declare it anyway), Unix
# pulls in the big vendored unit and its sa_std tables, and enough
# garbage goes through the collector that a second heap or a second
# modstate table would not survive the run.
PROJECT = {
    "state.ml": """
let () = print_string "init state\\n"
exception Boom of int * string
let counter = ref 0
let table : (string, int) Hashtbl.t = Hashtbl.create 16
let shared_literal = "the same literal in two units"
let bump n = counter := !counter + n; !counter
let remember k v = Hashtbl.replace table k v
let recall k = Hashtbl.find_opt table k
""",
    "make.ml": """
let () = print_string "init make\\n"
module type ITEM = sig val tag : string val weight : int -> int end
module Box (I : ITEM) = struct
  exception Too_heavy of int
  let seen = ref 0
  let pack n =
    incr seen;
    if I.weight n > 100 then raise (Too_heavy n);
    (I.tag, I.weight n, !seen)
end
let fresh_exception n =
  let exception Local of int in
  try raise (Local n) with Local m -> m + 1
""",
    "work.ml": """
let () = print_string "init work\\n"
module Stones = Make.Box (struct
  let tag = "stones"
  let weight n = n * 7
end)
let shared_literal = "the same literal in two units"
let go () =
  let a = State.bump 40 in
  let b = State.bump 2 in
  State.remember "answer" (a + b);
  let packed = Stones.pack 9 in
  let heavy = try ignore (Stones.pack 50); "none"
    with Stones.Too_heavy n -> Printf.sprintf "heavy %d" n in
  let boom = try raise (State.Boom (3, "from work"))
    with State.Boom (n, s) -> Printf.sprintf "%s %d" s n in
  (packed, heavy, boom, Make.fresh_exception 10, Make.fresh_exception 20)
let garbage () =
  let acc = ref 0 in
  for i = 1 to 40000 do
    let xs = List.init 20 (fun j -> (i + j, string_of_int (i * j))) in
    acc := !acc + List.length xs + String.length (snd (List.hd xs))
  done;
  Gc.full_major ();
  !acc
let root x = sqrt x +. Float.floor (x /. 3.0)
""",
    "main.ml": """
let () =
  let ((tag, w, seen), heavy, boom, l1, l2) = Work.go () in
  Printf.printf "%s %d %d | %s | %s | %d %d\\n" tag w seen heavy boom l1 l2;
  Printf.printf "counter %d answer %s\\n" !State.counter
    (match State.recall "answer" with Some n -> string_of_int n | None -> "-");
  Printf.printf "literal %b %s\\n"
    (State.shared_literal = Work.shared_literal) Work.shared_literal;
  Printf.printf "root %.6f garbage %d\\n" (Work.root 144.0) (Work.garbage ());
  let st = Unix.stat "/" in
  Printf.printf "unix %b %b %s\\n" (st.Unix.st_kind = Unix.S_DIR)
    (Unix.getpid () > 0) (Filename.basename (Unix.getcwd () ^ "/x"));
  let lazy_v = lazy (State.bump 1000) in
  Printf.printf "lazy %d %d\\n" (Lazy.force lazy_v) (Lazy.force lazy_v);
  let m = Marshal.to_string ([ (1, "a"); (2, "b") ], 3.5) [] in
  let (xs, f) = Marshal.from_string m 0 in
  Printf.printf "marshal %d %.1f\\n" (List.length xs) f;
  print_string "done\\n"
""",
}


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    proj = os.path.join(WORK, "proj")
    os.makedirs(proj)
    for name, src in PROJECT.items():
        open(os.path.join(proj, name), "w").write(src)
    ref = stock(proj, os.path.join(WORK, "ref"), unix=True)
    if ref is None:
        print("stock build failed; the case itself is wrong")
        return 1

    out = os.path.join(WORK, "prog")
    if build(proj, out):
        compare("separate_project", out, ref)
        man = json.load(open(out + ".units/manifest.json"))
        names = [c["name"] for c in man["chunks"]]
        check("manifest_units",
              all(u in names for u in ("runtime", "State", "Make", "Work",
                                       "Main", "Unix", "Ocaml_sa_runtime")),
              "(%d objects: %s)" % (len(names), " ".join(names)))
        runtime = man["chunks"][0]
        check("runtime_is_one_object",
              runtime["runtime"] and not runtime["inits"]
              and sum(1 for c in man["chunks"] if c["runtime"]) == 1)
        # The heap and the sa_std tables exist in exactly one object.
        # This is the check that catches the failure mode which runs.
        holders = []
        objects = [c["name"] for c in man["chunks"]]
        if man.get("runtime_prelude"):
            objects.append("runtime-prelude")
        for name in objects:
            if man.get("asm_mode") == "object+direct-o" \
                    and name != "runtime-prelude":
                # No .s text in direct mode; the defined symbols
                # of the object itself are the evidence.
                nm = subprocess.run(
                    ["nm", "--defined-only",
                     os.path.join(out + ".units", name + ".o")],
                    capture_output=True, text=True).stdout
                defined = {l.split()[-1] for l in nm.splitlines()
                           if len(l.split()) >= 3}
                if defined & {"sa_heap", "sa_modstate_tab", "_start"}:
                    holders.append(name)
                continue
            s = open(os.path.join(out + ".units", name + ".s")).read()
            if "\nsa_heap:" in s or "\nsa_modstate_tab:" in s or "\n_start:" in s:
                holders.append(name)
        # Object mode puts the prelude in its own --runtime object;
        # the legacy strip kept it inside the runtime chunk. Either
        # way exactly one object holds the heap and _start.
        want = (["runtime-prelude"]
                if man.get("asm_mode", "").startswith("object")
                else ["runtime"])
        check("one_heap_one_start", holders == want, "(%s)" % holders)
        # A second build with nothing moved reuses every object.
        if build(proj, out):
            man2 = json.load(open(out + ".units/manifest.json"))
            check("cache_reuses_objects",
                  all(c["cached"] for c in man2["chunks"]),
                  "(%d/%d)" % (sum(c["cached"] for c in man2["chunks"]),
                                len(man2["chunks"])))
            compare("cached_build_runs", out, ref)
    else:
        check("separate_project", False, "(build)")

    # A budget small enough to cut inside units, so vtables and init
    # chunks cross chunk boundaries within a unit as well as between
    # units. This is the catalog_snapshot shape at test scale.
    out = os.path.join(WORK, "prog_fine")
    if build(proj, out, {"OCAML_SA_UNIT_LINES": "2500",
                         "OCAML_SA_UNIT_FUNCS": "25"}):
        compare("fine_chunks", out, ref)
        man = json.load(open(out + ".units/manifest.json"))
        parts = [c for c in man["chunks"] if ".part" in c["name"]]
        biggest = max(c["sa_lines"] for c in man["chunks"] if not c["runtime"])
        check("fine_chunks_actually_cut", len(parts) > 5,
              "(%d objects, %d parts, biggest unit chunk %d lines)"
              % (len(man["chunks"]), len(parts), biggest))
    else:
        check("fine_chunks", False, "(build)")

    # Without DCE the runtime object declares every extern the
    # frontend knows, including ones nothing calls, and dead units
    # keep their objects. Both are places a missing builtin or a
    # stub would surface.
    out = os.path.join(WORK, "prog_nodce")
    if build(proj, out, {"OCAML_SA_NO_DCE": "1"}):
        compare("no_dce", out, ref)
    else:
        check("no_dce", False, "(build)")

    # An uncaught exception raised in one unit, reported by main in
    # the runtime object, with the at_exit chain in between.
    proj2 = os.path.join(WORK, "uncaught")
    os.makedirs(proj2)
    open(os.path.join(proj2, "deep.ml"), "w").write(
        'exception Lost of string\n'
        'let go () = at_exit (fun () -> print_string "at_exit\\n");\n'
        '  raise (Lost "overboard")\n')
    open(os.path.join(proj2, "main.ml"), "w").write(
        'let () = print_string "before\\n"; Deep.go ()\n')
    ref2 = stock(proj2, os.path.join(WORK, "ref2"))
    out2 = os.path.join(WORK, "prog_uncaught")
    if ref2 and build(proj2, out2):
        compare("uncaught_across_objects", out2, ref2)
    else:
        check("uncaught_across_objects", False, "(build)")

    # The existing projects, through the separate path. They were
    # written for functors, interfaces, lazy streams and cyclic
    # values, not for this, which is what makes them worth running.
    projects = os.path.join(HERE, "test", "projects")
    for name in sorted(os.listdir(projects)):
        src = os.path.join(projects, name)
        dst = os.path.join(WORK, "p_" + name)
        shutil.copytree(src, dst)
        r = stock(dst, os.path.join(WORK, "p_" + name + "_ref"))
        o = os.path.join(WORK, "p_" + name + ".bin")
        if r and build(dst, o):
            compare("project_" + name, o, r)
        else:
            check("project_" + name, False, "(build)")


    # Segmented initialization across objects. Enough units that
    # main hands its init calls to ocaml_init_segment functions
    # (the scale section), which the splitter must keep with the
    # runtime rather than reading "segment" as a unit name; and an
    # uncaught exception raised inside a segmented init, which has
    # to travel segment -> main -> diagnostic with at_exit intact.
    for label, boom in (("segmented", False), ("segmented_uncaught", True)):
        proj3 = os.path.join(WORK, label)
        os.makedirs(proj3)
        for i in range(48):
            body = "let v = %s\nlet t = [|%d; %d|]\n" % (
                "1" if i == 0 else "U%02d.v + 1" % (i - 1), i, i * 3)
            if boom and i == 40:
                body += ('let () = at_exit (fun () -> print_string "bye\\n")\n'
                         'let () = print_string "before\\n"; failwith "seg"\n')
            open(os.path.join(proj3, "u%02d.ml" % i), "w").write(body)
        open(os.path.join(proj3, "main.ml"), "w").write(
            'let () = Printf.printf "%d %d %d\\n" U47.v U47.t.(1) U00.v\n')
        ref3 = stock(proj3, os.path.join(WORK, label + "_ref"))
        out3 = os.path.join(WORK, label + ".bin")
        if ref3 and build(proj3, out3):
            compare(label, out3, ref3)
            man = json.load(open(out3 + ".units/manifest.json"))
            segs = [c for c in man["chunks"] if c.get("segments")]
            check(label + "_segments_in_runtime",
                  len(segs) == 1 and segs[0]["runtime"]
                  and "segment" not in [c["name"] for c in man["chunks"]],
                  "(%s)" % [(c["name"], len(c.get("segments", [])))
                            for c in segs])
        else:
            check(label, False, "(build)")

    # Guards, exercised directly. A backend helper reached from unit
    # code and a prelude that bounds-checks code pointers both have
    # to stop the build by name, because the alternative is a program
    # that links and then misbehaves.
    spec = importlib.util.spec_from_file_location(
        "split_units", os.path.join(HERE, "scripts", "split_units.py"))
    su = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(su)
    unit_s = """# generated by ocaml-sci (sa build-asm) -- do not edit
    .intel_syntax noprefix
    .text
sa_text_begin:
.Lsa_heap_alloc:
    ret
    .globl sa_f_ocaml_fn_x_1
sa_f_ocaml_fn_x_1:
    call .Lsa_heap_alloc
    ret
sa_text_end:
    .section .rodata
    .section .data
sa_heap_cursor: .quad 0
"""
    chunk = {"name": "X", "runtime": False, "funcs": []}
    try:
        su.finish_asm(chunk, unit_s, [])
        check("guard_heap_helper", False, "(accepted)")
    except SystemExit:
        check("guard_heap_helper", True)
    runtime_s = unit_s.replace("call .Lsa_heap_alloc",
                               "lea rax, [rip + sa_text_end]")
    try:
        su.finish_asm({"name": "runtime", "runtime": True, "funcs": []},
                      runtime_s, [])
        check("guard_text_bounds", False, "(accepted)")
    except SystemExit:
        check("guard_text_bounds", True)
    try:
        su.finish_asm({"name": "runtime", "runtime": True, "funcs": []},
                      unit_s, ["sa_nosuch_builtin"])
        check("guard_missing_builtin", False, "(accepted)")
    except SystemExit:
        check("guard_missing_builtin", True)
    stubbed = unit_s.replace(
        "    .globl sa_f_ocaml_fn_x_1",
        "# ocaml-sci stub for extern ocaml_init_X_1: exits 99 "
        "(link a real runtime to replace)\n"
        "ocaml_init_X_1:\n    mov edi, 99\n    mov eax, 60\n"
        "    syscall\n    ud2\n    .globl sa_f_ocaml_fn_x_1")
    lines, removed = su.strip_stubs(stubbed.split("\n"))
    check("stub_removed_whole",
          removed == ["ocaml_init_X_1"]
          and not any("ocaml_init_X_1:" in l for l in lines)
          and any("sa_f_ocaml_fn_x_1:" in l for l in lines))

    # The object path's own guards. A unit that comes back carrying
    # a prelude or a stub means the backend ignored --object, and
    # linking it would give the unit a private heap; the prelude
    # checks are the same two the strip always ran, now shared.
    for label, data in (("start", b"    .text\n_start:\n    ret\n"),
                        ("stub", b"# ocaml-sci stub for extern x: exits 99\n"),
                        ("heap_equ", b".equ SA_HEAP_BYTES, 1\n")):
        try:
            su.check_object_asm("X", data)
            check("guard_object_" + label, False, "(accepted)")
        except SystemExit:
            check("guard_object_" + label, True)
    # String data is not a prelude: .ascii is indented and escaped.
    su.check_object_asm("X", b'    .ascii "_start: stub"\n')
    check("guard_object_string_data", True)
    try:
        su.check_prelude_asm("_start:\n    lea rax, [rip + sa_text_end]\n", [])
        check("guard_prelude_bounds", False, "(accepted)")
    except SystemExit:
        check("guard_prelude_bounds", True)
    try:
        su.check_prelude_asm("_start:\n    ret\n", ["sa_nosuch_builtin"])
        check("guard_prelude_missing", False, "(accepted)")
    except SystemExit:
        check("guard_prelude_missing", True)

    # The direct-.o guard reads the ELF for the same shapes. The
    # objects here are assembled by as, which is also what a
    # whole-unit fallback hands the guard, so both producers are
    # covered by the same cases.
    def elf_of(asm):
        src = os.path.join(WORK, "guard.s")
        obj = os.path.join(WORK, "guard.o")
        open(src, "w").write(asm)
        subprocess.run(["as", "-o", obj, src], check=True,
                       capture_output=True)
        return open(obj, "rb").read()

    good = elf_of("    .intel_syntax noprefix\n    .text\n"
                  "    .globl sa_f_x\nsa_f_x:\n    ret\n"
                  "    .globl x\n    .set x, sa_f_x\n"
                  "    .section .rodata\nmsg: .ascii \"_start: stub\"\n")
    su.check_object_elf("X", good, ["x"], ["ocaml_alloc"])
    check("guard_elf_good", True)
    for label, asm, funcs, externs in (
            ("start", "    .text\n    .globl _start\n_start:\n    ret\n"
                      "    .globl sa_f_x\nsa_f_x:\n    ret\n",
             ["x"], []),
            ("heap", "    .text\n    .globl sa_f_x\nsa_f_x:\n    ret\n"
                     "    .section .bss\n    .globl sa_heap\n"
                     "sa_heap: .zero 16\n",
             ["x"], []),
            ("heap_equ", "    .equ SA_HEAP_BYTES, 268435456\n"
                         "    .text\n    .globl sa_f_x\nsa_f_x:\n    ret\n",
             ["x"], []),
            ("stub", "    .intel_syntax noprefix\n    .text\n"
                     "    .globl ocaml_init_X_1\n"
                     "ocaml_init_X_1:\n    mov edi, 99\n    ret\n"
                     "    .globl sa_f_x\nsa_f_x:\n    ret\n",
             ["x"], ["ocaml_init_X_1"]),
            ("missing_func", "    .text\n    .globl sa_f_y\n"
                             "sa_f_y:\n    ret\n",
             ["x"], []),
            ("unknown_section",
             "    .text\n    .globl sa_f_x\nsa_f_x:\n    ret\n"
             "    .section .init_array,\"aw\",@progbits\n"
             "    .quad sa_f_x\n",
             ["x"], [])):
        try:
            su.check_object_elf("X", elf_of(asm), funcs, externs)
            check("guard_elf_" + label, False, "(accepted)")
        except SystemExit:
            check("guard_elf_" + label, True)
    try:
        su.check_object_elf("X", b"not an object", ["x"], [])
        check("guard_elf_not_elf", False, "(accepted)")
    except SystemExit:
        check("guard_elf_not_elf", True)

    # Direct .o end to end. It is the default since the f4454a7
    # pin passed the encoder, so no switch is set for the first
    # build -- that is the point of the case -- and
    # OCAML_SA_DIRECT_O=0 is how a build asks for object text.
    out = os.path.join(WORK, "prog_direct")
    if build(proj, out):
        compare("direct_o_project", out, ref)
        man = json.load(open(out + ".units/manifest.json"))
        # No fallback at this pin: the one shape the encoder used
        # to reject here, the runtime chunk's movsx r64, m32
        # (Unix stat), landed in bear 0c78d59. The count stays
        # exact rather than "at most one", because a fallback
        # coming back is how a new backend shape announces
        # itself, and it should be loud here first.
        fb = man["backend_batch"].get("fallbacks", [])
        check("direct_o_mode",
              man.get("asm_mode") == "object+direct-o" and fb == [],
              "(%s, fallbacks %s)" % (man.get("asm_mode"), fb))
        stray = [f for f in os.listdir(out + ".units")
                 if f.endswith(".s") and f != "runtime-prelude.s"]
        check("direct_o_no_chunk_text", stray == [],
              "(%s)" % stray)
        # Switching to object text rebuilds every chunk (the mode
        # is in the stamp, and in bear's cache key, so the cache
        # cannot serve a direct object where text was asked for).
        # Switching back is the mirror: the backend cache is on by
        # default again at the 5333edd pin, so it serves the
        # earlier direct objects whole. compile_perf covers the
        # cold cache still missing every chunk.
        if build(proj, out, {"OCAML_SA_DIRECT_O": "0"}):
            man = json.load(open(out + ".units/manifest.json"))
            check("direct_o_switch_back_rebuilds",
                  man.get("asm_mode") == "object"
                  and not any(c["cached"] for c in man["chunks"]))
            compare("direct_o_switch_back_runs", out, ref)
        if build(proj, out):
            man = json.load(open(out + ".units/manifest.json"))
            bb = man["backend_batch"]
            check("direct_o_switch_again_hits_backend_cache",
                  bb["files"] > 0 and bb["hits"] == bb["files"]
                  and bb["misses"] == 0
                  and bb.get("fallbacks", []) == [],
                  "(%s)" % bb)
            compare("direct_o_switch_again_runs", out, ref)
    else:
        check("direct_o_project", False, "(build)")

    if passed + len(failed) != EXPECTED_TOTAL:
        failed.append("case total %d != %d"
                      % (passed + len(failed), EXPECTED_TOTAL))
    print("\n%d passed, %d failed%s" % (passed, len(failed),
          (" (" + " ".join(failed) + ")") if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
