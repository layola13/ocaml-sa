#!/usr/bin/env python3
"""Shape projection audit: edits the leaf-literal test cannot reach.

BEAR's defcache review named three classes to check on our side --
an exported/root body edit, a bare call edge, and a comment
misread -- and walking them at SA level found two real leaks and
one misread:

- An init chunk whose harmless load ends in +16576 may vanish;
  +16577 may not. Both classify identically, so the projection
  hashed the same and the splice reused the removal, deleting a
  chunk the full pass keeps. The projection now hashes a per-line
  init-removal tag.
- A same-length preamble edit (a comment digit) moved no item
  digest, so the reused partition index kept the old chunk
  identity for new preamble bytes. The projection now hashes the
  preamble digest.
- A comment naming a dead extern counted as a call reference,
  which refused the partition -- and the shape state with it --
  over a comment. Comment lines no longer scan for references.

Each case seeds the cache with v1, rebuilds v2 against it, and
compares output plus partition index byte for byte against a
fresh-cache v2 build. The expected hit/miss is asserted too, so a
fix that quietly stops reusing (or starts) is caught.
"""
import os
import shutil
import subprocess

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work_shape_projection")
# harness builds plus the 13 projection cases: the total is
# pinned so a dropped case fails the gate instead of passing
# it with fewer constraints on the splice projection.
EXPECTED_TOTAL = 14
passed, failed = 0, []


def check(name, ok, detail=""):
    global passed
    if ok:
        passed += 1
        print("ok   %s %s" % (name, detail))
    else:
        failed.append(name)
        print("FAIL %s %s" % (name, detail))


HARNESS = r"""
let read f =
  let ic = open_in_bin f in
  let s = really_input_string ic (in_channel_length ic) in
  close_in ic; s
let () =
  let cache = Sys.argv.(1) in
  let files =
    Array.to_list (Array.sub Sys.argv 2 (Array.length Sys.argv - 2))
  in
  let texts = List.map read files in
  let out, _st, index =
    Dce.eliminate_texts ~cache_dir:cache
      ~partition_budgets:(100000, 100000) ~layout:"layout-v1" ~jobs:1
      ~resolve:(fun s -> s) (List.map Dce.section_of_string texts)
  in
  print_string (Dce.output_contents out);
  print_string "\n@@INDEX@@\n";
  print_string (Bytes.to_string (Dce.index_to_bytes (Option.value index ~default:(Dce.Index_bytes Bytes.empty))))
"""

BASE0 = """// header
@extern sa_ext(x: i64) -> i64
@extern sa_alt(x: i64) -> i64
@extern ocaml_make_bounce() -> ptr
@extern ocaml_gc_shadow_push(x: ptr) -> ptr
@ocaml_fn_aaa_1(c, a, bounce):
    y = add a, 1
    return y
@ocaml_fn_bbb_1(c, a, bounce):
    y = add a, 2
    return y
@ocaml_init_Side_1(bounce, carry):
    v_sh = call @ocaml_gc_shadow_push(bounce)
    v1 = load bounce+16576
    return v1
"""
BASE1 = """@main() -> i32:
    v_bounce = call @ocaml_make_bounce()
    r = call @ocaml_init_Side_1(v_bounce, 1)
    s = call @ocaml_fn_aaa_1(0, r, v_bounce)
    call @sa_ext(s)
    return s
"""


def rep(s, a, b):
    assert a in s, a
    return s.replace(a, b)


# (name, seed fragments, edited fragments, expect)
# expect: "hit" splice reuses, "miss" projection refuses,
# "nostate" partition refuses the seed (unknown items), so no
# state is ever saved and reuse cannot engage.
CASES = []


def add(name, seed, edited, expect):
    CASES.append((name, seed, edited, expect))


add("literal edit hits", (BASE0, BASE1),
    (rep(BASE0, "add a, 1", "add a, 9"), BASE1), "hit")
add("init load +16577 misses", (BASE0, BASE1),
    (rep(BASE0, "+16576", "+16577"), BASE1), "miss")
add("preamble comment edit misses", (BASE0, BASE1),
    (rep(BASE0, "// header", "// headex"), BASE1), "miss")
add("bare call target swap misses", (BASE0, BASE1),
    (BASE0, rep(BASE1, "call @sa_ext(s)", "call @sa_alt(s)")), "miss")
add("bare call to assignment misses", (BASE0, BASE1),
    (BASE0, rep(BASE1, "    call @sa_ext(s)",
                "    t = call @sa_ext(s)")), "miss")
add("call target swap misses", (BASE0, BASE1),
    (BASE0, rep(BASE1, "ocaml_fn_aaa_1", "ocaml_fn_bbb_1")), "miss")
add("extern signature edit hits", (BASE0, BASE1),
    (rep(BASE0, "sa_ext(x: i64)", "sa_ext(x: f64)"), BASE1), "hit")
add("root operator swap hits", (BASE0, BASE1),
    (rep(BASE0, "y = add a, 1", "y = sub a, 1"), BASE1), "hit")

B0c = rep(BASE0, "    y = add a, 1",
          "// call @sa_alt(a)\n    y = add a, 1")
add("body comment ref swap hits", (B0c, BASE1),
    (rep(B0c, "@sa_alt", "@sa_ext"), BASE1), "hit")
add("body comment to code misses", (B0c, BASE1),
    (rep(B0c, "// call @sa_alt(a)", "   call @sa_alt(a)"), BASE1),
    "miss")

B0e = BASE0 + "@export ocaml_fn_aaa_1\n"
add("export target swap has no state", (B0e, BASE1),
    (rep(B0e, "@export ocaml_fn_aaa_1", "@export ocaml_fn_bbb_1"),
     BASE1), "nostate")

B0m = rep(BASE0, "@extern sa_alt(x: i64) -> i64",
          '@const MSG = utf8:"@ocaml_fn_aaa_1"')
add("const string ref swap misses", (B0m, BASE1),
    (rep(B0m, '@ocaml_fn_aaa_1"', '@ocaml_fn_bbb_1"'), BASE1), "miss")

B0b = rep(BASE0, "    y = add a, 1\n    return y",
          "    c = slt a, 9\n    br c -> L_AAA, L_BBB\nL_AAA:\n"
          "    y = add a, 1\n    jmp L_END\nL_BBB:\n"
          "    y = add a, 2\nL_END:\n    return y")
add("branch label swap hits", (B0b, BASE1),
    (rep(B0b, "br c -> L_AAA, L_BBB", "br c -> L_BBB, L_AAA"),
     BASE1), "hit")


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    shutil.copyfile(os.path.join(HERE, "bin", "dce.ml"),
                    os.path.join(WORK, "dce.ml"))
    with open(os.path.join(WORK, "harness.ml"), "w") as f:
        f.write(HARNESS)
    harness = os.path.join(WORK, "harness")
    r = subprocess.run(
        ["ocamlc", "-I", WORK, "-o", harness, "unix.cma",
         os.path.join(WORK, "dce.ml"),
         os.path.join(WORK, "harness.ml")],
        capture_output=True, text=True)
    check("harness builds", r.returncode == 0, r.stderr[-300:])
    if r.returncode != 0:
        print("shape-projection: %d passed, %d failed"
              % (passed, len(failed)))
        return 1

    def run(cache, frags):
        os.makedirs(cache, exist_ok=True)
        files = []
        for i, text in enumerate(frags):
            p = os.path.join(cache, "frag%d.sa" % i)
            with open(p, "w") as f:
                f.write(text)
            files.append(p)
        return subprocess.run([harness, cache] + files,
                              capture_output=True)

    for name, seed, edited, expect in CASES:
        slug = name.replace(" ", "_")
        reuse = os.path.join(WORK, slug, "reuse")
        fresh = os.path.join(WORK, slug, "fresh")
        r0 = run(reuse, seed)
        r1 = run(reuse, edited)
        r2 = run(fresh, edited)
        state = os.path.exists(os.path.join(reuse, "shape-state.dce"))
        err = r1.stderr.decode(errors="replace")
        if expect == "hit":
            verdict = "dce splice: hit" in err
        elif expect == "miss":
            verdict = "projection changed" in err
        else:
            verdict = not state and "no saved state" in err
        check(name,
              r0.returncode == 0 and r1.returncode == 0
              and r2.returncode == 0 and r1.stdout == r2.stdout
              and verdict,
              "eq=%s state=%s %s" % (
                  r1.stdout == r2.stdout, state,
                  [l for l in err.splitlines() if "dce" in l]))
    if passed + len(failed) != EXPECTED_TOTAL:
        failed.append("case total %d != %d"
                      % (passed + len(failed), EXPECTED_TOTAL))
        print("FAIL case total %d != %d"
              % (passed + len(failed) - 1, EXPECTED_TOTAL))
    print("shape-projection: %d passed, %d failed"
          % (passed, len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
