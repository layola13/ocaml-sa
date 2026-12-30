#!/usr/bin/env python3
"""The reload pass on its own, against golden output.

ococ exercises the pass's hot path thirty-five thousand times a
build and its cold paths never: no function in the whole program
has a graph the pass cannot spell, so the fallback that reloads
every use, the derived-address refusals, truncated lines and
duplicate labels would otherwise be code nobody runs. This test
extracts the pass verbatim from bin/main.ml (reload_stats through
insert_reloads_inner), compiles it with a stub func record, and
runs synthetic bodies through it. The golden file was produced by
the original string-splitting pass and reviewed case by case, so
the slice-based rewrite had to match it byte for byte, failure
messages included; a deliberate change to the pass's output
regenerates the golden in the same commit, with the diff read.

Extraction is the point and the risk: if the pass grows a
dependency outside the extracted region this test stops compiling
and says so, rather than quietly testing a copy that drifted.
"""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The case total is pinned, not read off the golden: cases and
# golden shrinking together used to stay green with fewer cold
# paths covered (1 of 31 exited 0).  Adding a case updates this
# in the same commit as the regenerated golden.
EXPECTED_CASES = 31
src = open(os.path.join(HERE, "bin", "main.ml")).read()
a = src.index("let reload_stats")
b = src.index("\nlet insert_reloads f text", a)
pass_code = src[a:b]

harness = r"""
(* The extracted region now also holds copy_prop and
   backward_copy, whose env switches read through env_flag
   (defined above reload_stats in bin/main.ml); stub it with
   the same spelling so the extraction stays verbatim. *)
let env_flag name =
  match Sys.getenv_opt name with Some ("" | "0") | None -> false | Some _ -> true
type reg_kind = Value | Raw
type func = { bounce : string;
              shadow_slots : (string, int) Hashtbl.t;
              reg_kind : (string, reg_kind) Hashtbl.t;
              carry_fields : (string, string * int) Hashtbl.t;
              const_regs : (int64, string) Hashtbl.t;
              mutable reload_n : int }
let starts_at s i p =
  let n = String.length p in
  i + n <= String.length s
  && (let rec go k = k = n || (s.[i + k] = p.[k] && go (k + 1)) in go 0)
""" + pass_code + r"""
let mk regs slots carry =
  let reg_kind = Hashtbl.create 64 in
  List.iter (fun (r, k) -> Hashtbl.add reg_kind r k) regs;
  let shadow_slots = Hashtbl.create 32 in
  List.iter (fun (r, n) -> Hashtbl.add shadow_slots r n) slots;
  let carry_fields = Hashtbl.create 8 in
  List.iter (fun (r, v) -> Hashtbl.add carry_fields r v) carry;
  { bounce = "v_bounce"; shadow_slots; reg_kind; carry_fields;
    const_regs = Hashtbl.create 8; reload_n = 0 }

let v r = (r, Value)
let raw r = (r, Raw)

let wide =
  let regs = List.init 150 (fun i -> v ("t" ^ string_of_int (i + 1))) in
  let slots = List.init 150 (fun i -> ("t" ^ string_of_int (i + 1), i)) in
  let b = Buffer.create 4096 in
  for i = 1 to 150 do Printf.bprintf b "    t%d = %d\n" i i done;
  Buffer.add_string b "    t900 = call @f(t1)\n";
  for i = 150 downto 1 do Printf.bprintf b "    store v_x, t%d\n" i done;
  Buffer.add_string b "    return t1\n";
  (mk (regs @ [ raw "t900"; raw "v_x" ]) slots [], Buffer.contents b)

let cases : (string * func * string) list =
  [ ("empty", mk [] [] [], "");
    ("no-regs", mk [ raw "t1" ] [] [], "    t1 = 1\n    return t1\n");
    ( "basic-lazy",
      mk [ v "t1"; v "t2"; raw "t3" ] [ ("t1", 0); ("t2", 1) ] [],
      "    t1 = 1\n    store v_sh+0, t1\n    t2 = call @g(t1)\n\
      \    t3 = add t1, t2\n    t3 = add t1, t3\n    return t3\n" );
    ( "no-trailing-newline",
      mk [ v "t1" ] [ ("t1", 0) ] [],
      "    t1 = call @g()\n    t9 = call @h()\n    return t1" );
    ( "blank-lines",
      mk [ v "t1" ] [ ("t1", 0) ] [],
      "\n    t1 = 1\n\n    t9 = call @h()\n\n    return t1\n\n" );
    ( "fallback-missing-label",
      mk [ v "t1"; v "t2" ] [ ("t1", 0); ("t2", 1) ] [],
      "    t1 = 1\n    t2 = add t1, t1\n    jmp L_NOWHERE\nL_A:\n    return t2\n" );
    ( "fallback-br-one",
      mk [ v "t1" ] [ ("t1", 0) ] [],
      "    t1 = 1\n    br t1 -> L_A\nL_A:\n    return t1\n" );
    ( "fallback-br-three",
      mk [ v "t1" ] [ ("t1", 0) ] [],
      "    t1 = 1\n    br t1 -> L_A, L_B, L_C\nL_A:\n    return t1\nL_B:\n\
      \    return t1\nL_C:\n    return t1\n" );
    ( "derived-ok",
      mk [ v "t1"; raw "t2"; raw "t3" ] [ ("t1", 0) ] [],
      "    t1 = 1\n    t2 = add t1, 8\n    t3 = load t2+0\n\
      \    t9 = call @h()\n    return t1\n" );
    ( "derived-zero-not-derived",
      mk [ v "t1"; raw "t2" ] [ ("t1", 0) ] [],
      "    t1 = 1\n    t2 = add t1, 0\n    t9 = call @h()\n    return t2\n" );
    ( "derived-stale",
      mk [ v "t1"; raw "t2" ] [ ("t1", 0) ] [],
      "    t1 = 1\n    t2 = sub t1, t8\n    t9 = call @h()\n    return t2\n" );
    ( "derived-fallback",
      mk [ v "t1"; raw "t2" ] [ ("t1", 0) ] [],
      "    t1 = 1\n    t2 = add t1, 8\n    jmp L_GONE\n    return t2\n" );
    ( "derived-redefined",
      mk [ v "t1"; v "t5"; raw "t2" ] [ ("t1", 0); ("t5", 1) ] [],
      "    t1 = 1\n    t5 = 2\n    t2 = add t1, 8\n    t3 = load t2+0\n\
      \    t2 = add t5, 16\n    t9 = call @h()\n    return t2\n" );
    ( "carry",
      mk [ v "v_carry"; v "t1"; v "t2" ]
        [ ("v_carry", 0); ("t2", 1) ]
        [ ("t1", ("v_carry", 16)) ],
      "    t1 = load v_carry+16\n    t2 = call @g()\n\
      \    t3 = add t1, t2\n    return t3\n" );
    ( "carry-fallback",
      mk [ v "v_carry"; v "t1" ] [ ("v_carry", 0) ]
        [ ("t1", ("v_carry", 16)) ],
      "    t3 = add t1, t1\n    jmp L_GONE\n" );
    ( "explicit-clear",
      mk [ v "t1"; v "t2"; v "v_carry"; v "t3" ]
        [ ("t1", 0); ("t2", 1); ("v_carry", 2) ]
        [ ("t3", ("v_carry", 8)) ],
      "    t1 = call @parse()\n    t2 = call @decode(t1)\n\
      \    t8 = call @ocaml_gc_minor_now()\n    return t2\n" );
    ( "explicit-apply-control",
      mk [ v "t1"; v "t2" ] [ ("t1", 0); ("t2", 1) ] [],
      "    t1 = 1\n    t8 = call @ocaml_gc_apply_control()\n    t2 = 2\n\
      \    return t2\n" );
    ( "now-in-name-only",
      mk [ v "t1" ] [ ("t1", 0) ] [],
      "    t1 = 1\n    t8 = call @time_now()\n    return t1\n" );
    ( "exempt-calls",
      mk [ v "t1" ] [ ("t1", 0) ] [],
      "    t1 = 1\n    t8 = call @sa_math_sqrt(t1)\n\
      \    t8 = call @ocaml_modify_st(t1)\n\
      \    t8 = call @ocaml_gc_shadow_push_st(t1)\n\
      \    t8 = call @ocaml_gc_remember_block(t1)\n\
      \    t8 = call @ocaml_gc_remember_range(t1)\n\
      \    t8 = call @ocaml_ephe_set(t1)\n    return t1\n" );
    ( "indirect-collects",
      mk [ v "t1" ] [ ("t1", 0) ] [],
      "    t1 = 1\n    t8 = call_indirect t7(t1)\n    return t1\n" );
    ( "loop-back-edge",
      mk [ v "t1"; raw "t2" ] [ ("t1", 0) ] [],
      "    t1 = 1\nL_LOOP:\n    t2 = add t1, 1\n    t8 = call @h()\n\
      \    br t2 -> L_LOOP, L_OUT\nL_OUT:\n    return t1\n" );
    ( "handler-edge",
      mk [ v "t1"; v "t2" ] [ ("t1", 0); ("t2", 1) ] [],
      "    t1 = 1\n    t2 = call @g()\n    br t2 -> L_H, L_OK\nL_OK:\n\
      \    return t2\nL_H:\n    return t1\n" );
    ( "duplicate-label",
      mk [ v "t1" ] [ ("t1", 0) ] [],
      "    t1 = 1\n    jmp L_A\nL_A:\n    t8 = call @h()\nL_A:\n    return t1\n" );
    ( "symbolic-slot-skip",
      mk [ v "t1" ] [ ("t1", 0) ] [],
      "    t1 = 1\n    t8 = call @h()\n    store \x01t1\x02, 0\n\
      \    return t1\n" );
    ( "undeclared-def",
      mk [ v "t1" ] [ ("t1", 0) ] [],
      "    zz9 = 1\n    t1 = add zz9, 1\n    t8 = call @h()\n    return t1\n" );
    ( "no-slot",
      mk [ v "t1" ] [] [],
      "    t1 = 1\n    t8 = call @h()\n    return t1\n" );
    ( "redefinition",
      mk [ v "t1" ] [ ("t1", 0) ] [],
      "    t1 = 1\n    t8 = call @h()\n    t1 = 2\n    return t1\n" );
    ( "entry-stale-ignored",
      mk [ v "t1"; raw "t2" ] [ ("t1", 0) ] [],
      "    t2 = add t1, 1\n    br t2 -> L_A, L_B\nL_A:\n    t8 = call @h()\n\
      \    jmp L_B\nL_B:\n    return t1\n" );
    ("wide-150", fst wide, snd wide);
    ( "return-only",
      mk [ v "t1" ] [ ("t1", 0) ] [], "    return\n" );
    ( "call-in-store",
      mk [ v "t1" ] [ ("t1", 0) ] [],
      "    t1 = 1\n    store v_x, t1\n    t8 = call @h(t1, t1)\n\
      \    return t1\n" ) ]

let () =
  List.iter (fun (name, f, text) ->
    reload_stats := (0, 0, 0); f.reload_n <- 0;
    Printf.printf "=== %s\n" name;
    (match insert_reloads_inner f text with
     | o ->
         let a, b, c = !reload_stats in
         Printf.printf "OK reload_n=%d stats=%d,%d,%d\n%s" f.reload_n a b c o
     | exception Failure m -> Printf.printf "FAILURE %s\n" m
     | exception e -> Printf.printf "EXN %s\n" (Printexc.to_string e));
    print_endline "<<<") cases
"""

def main():
    work = tempfile.mkdtemp(prefix="reload-pass-")
    ml = os.path.join(work, "harness.ml")
    open(ml, "w").write(harness)
    exe = os.path.join(work, "harness")
    compiler = shutil.which("ocamlopt") or shutil.which("ocamlc")
    r = subprocess.run([compiler, "-O2", "-o", exe, ml] if "ocamlopt" in compiler
                       else [compiler, "-o", exe, ml],
                       capture_output=True, text=True)
    if r.returncode:
        print("reload pass no longer extracts cleanly:\n" + r.stdout + r.stderr)
        return 1
    got = subprocess.run([exe], capture_output=True, text=True)
    golden = open(os.path.join(HERE, "test", "reload_pass.golden.txt")).read()
    if got.returncode or got.stdout != golden:
        import difflib
        print("".join(difflib.unified_diff(
            golden.splitlines(True), got.stdout.splitlines(True),
            "golden", "got"))[:6000])
        print(got.stderr)
        return 1
    n = golden.count("=== ")
    if n != EXPECTED_CASES:
        print(f"FAIL case total {n} != {EXPECTED_CASES}")
        return 1
    print(f"{n} synthetic bodies match the golden, fallback and refusals included")
    return 0

if __name__ == "__main__":
    sys.exit(main())
