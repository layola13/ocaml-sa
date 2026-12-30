#!/usr/bin/env python3
"""Chunk identity from kept digests, tested for the ways it can lie.

Index version 3 carries each function's kept digest, composed in
bin/dce.ml from the item's original span, the kept bitmap, resolved
slot lines, a rewritten init call and trivia inherited from an
earlier fragment. The splitter composes a chunk's identity from
those digests, the header lines it places itself, the chunk name,
the backend's stat identity and every SA_* variable. That identity
decides whether an object is rebuilt, so every input it might miss
is a silent stale object, and this file walks the inputs one by
one: a body edit, a dead-line edit (the one conservative
inexactness, pinned on purpose), a dropped and restored reference
moving the kept set in an untouched unit, a slot region moving
under a referrer, a string const, an SA_* toggle the backend does
not even know, a backend replaced at the same size and timestamp,
a deleted chunk file beside a live stamp, a tampered stamp, a
deleted object, budgets, the linker (which must not move chunk
identity), and the index shapes themselves -- version 2 falling
back to hashing the text, a malformed version 3 digest refusing
the index for the text. The DCE extras that no OCaml source can
isolate (inherited trivia, a resolved slot offset, a rewritten
init call) are exercised through synthetic fragments against
bin/dce.ml directly, and the splitter's identity is checked
against its own pieces on a real program: same sets, same line
count, and a foreign function's body moving must not move the
chunks that only declare it. The frontend's partition (index
version 4, streamed) is held to the splitter's own partition
(index version 3, kept .sa) chunk for chunk and stamp for stamp,
and a malformed or budget-mismatched partition index is refused
for the text rather than trusted.

Speed is not asserted here; docs/COMPILE-PERF.md carries the
readings and a shared machine makes thresholds flaky.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work_chunk_identity")
# 45 unconditional checks; the v2 splice-stream check runs only
# when the frontend streams version 2 and counts itself in
# conditional_checks.  Pinning the total means deleting an
# identity-input check (chunk name, function order, stamp
# inputs, ...) fails the gate instead of passing with fewer
# claims about when a chunk may be reused.
EXPECTED_TOTAL = 45
conditional_checks = 0
passed, failed = 0, []


def check(name, ok, detail=""):
    global passed
    if ok:
        passed += 1
        print("ok   %s %s" % (name, detail))
    else:
        failed.append(name)
        print("FAIL %s %s" % (name, detail))


def run(cmd, env=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(cmd, capture_output=True, text=True, env=e)


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


HARNESS = r'''
let digest_of index name =
  let rec go = function
    | [] -> "MISSING"
    | l :: rest ->
        (match String.split_on_char ' ' l with
         | "f" :: n :: _ when n = name ->
             (match List.rev (String.split_on_char ' ' l) with
              | d :: _ -> d | [] -> "MISSING")
         | _ -> go rest)
  in
  go (String.split_on_char '\n' index)

let run label resolve texts =
  let _out, _st, index = Dce.eliminate_texts ~jobs:1 ~resolve (List.map Dce.section_of_string texts) in
  let index = Bytes.to_string (Dce.index_to_bytes (Option.value index ~default:(Dce.Index_bytes Bytes.empty))) in
  Printf.printf "%s main=%s helper=%s fn=%s init=%s\n%!" label
    (digest_of index "main") (digest_of index "helper")
    (digest_of index "ocaml_fn_h_1")
    (digest_of index "ocaml_init_Side_1")

let resolve_off off s =
  let needle = "\x01Unit:3\x02" in
  let n = String.length s and m = String.length needle in
  let b = Buffer.create n in
  let i = ref 0 in
  while !i < n do
    if !i + m <= n && String.sub s !i m = needle then begin
      Buffer.add_string b off; i := !i + m
    end else begin
      Buffer.add_char b s.[!i]; incr i
    end
  done;
  Buffer.contents b

let frag_main tail =
  "// header\n\
   @const VT_helper = vtable { call = @helper }\n\
   @main(bounce):\n\
  \    v = &VT_helper\n\
  \    return v\n"
  ^ tail

let frag_helper =
  "@helper(x):\n\
  \    y = load x+\x01Unit:3\x02\n\
  \    return y\n"

let frag_main_fn =
  "// header\n\
   @const VT_h = vtable { call = @ocaml_fn_h_1 }\n\
   @main(bounce):\n\
  \    v = &VT_h\n\
  \    return v\n"

let frag_fn dead =
  "@ocaml_fn_h_1(c, a, bounce):\n\
  \    dead = add a, " ^ dead ^ "\n\
  \    return a\n"

let frag_main_init =
  "// header\n\
   @main() -> i32:\n\
  \    v_bounce = call @ocaml_make_bounce()\n\
  \    r = call @ocaml_init_Side_1(v_bounce, 1)\n\
  \    return r\n"

let frag_init body =
  "@ocaml_init_Side_1(bounce, carry):\n\
  \    v_sh = call @ocaml_gc_shadow_push(bounce)\n"
  ^ body

let () =
  run "pendingA" (resolve_off "100")
    [ frag_main "// tail A\n"; frag_helper ];
  run "pendingB" (resolve_off "100")
    [ frag_main "// tail B\n"; frag_helper ];
  run "slot200" (resolve_off "200")
    [ frag_main "// tail A\n"; frag_helper ];
  run "dead111" (resolve_off "100")
    [ frag_main_fn; frag_fn "111" ];
  run "dead222" (resolve_off "100")
    [ frag_main_fn; frag_fn "222" ];
  run "rewrite" (resolve_off "100")
    [ frag_main_init; frag_init "    v1 = 1\n    return v1\n" ];
  run "norewrite" (resolve_off "100")
    [ frag_main_init;
      frag_init "    v1 = add carry, 2\n    return v1\n" ]
'''


def harness_section():
    d = os.path.join(WORK, "harness")
    os.makedirs(d)
    shutil.copyfile(os.path.join(HERE, "bin", "dce.ml"),
                    os.path.join(d, "dce.ml"))
    write(os.path.join(d, "harness.ml"), HARNESS)
    r = run(["ocamlc", "-I", d, "-o", os.path.join(d, "harness"),
             "unix.cma",
             os.path.join(d, "dce.ml"), os.path.join(d, "harness.ml")])
    check("harness builds", r.returncode == 0, r.stderr[-300:])
    if r.returncode != 0:
        return
    out = run([os.path.join(d, "harness")]).stdout
    rows = {}
    for line in out.splitlines():
        parts = line.split()
        rows[parts[0]] = dict(p.split("=", 1) for p in parts[1:])
    check("inherited trivia moves the kept digest",
          rows["pendingA"]["helper"] != rows["pendingB"]["helper"]
          and rows["pendingA"]["main"] == rows["pendingB"]["main"],
          out.replace("\n", "; ")[:200])
    check("resolved slot offset moves the kept digest",
          rows["pendingA"]["helper"] != rows["slot200"]["helper"])
    check("dead line moves the digest (conservative, pinned)",
          rows["dead111"]["fn"] != rows["dead222"]["fn"]
          and rows["dead111"]["fn"] != "MISSING")
    check("rewritten init call moves main's digest, init gone",
          rows["rewrite"]["main"] != rows["norewrite"]["main"]
          and rows["rewrite"]["init"] == "MISSING"
          and rows["norewrite"]["init"] != "MISSING")


LIB = """\
let zzz_helper x = x * 3 + 1
let zzz_f x = zzz_helper x + 1
let data = "entry-data"
let x = %d
let unused_dead n = n + %d
"""
MAIN = """\
let () =
  Printf.printf "%d %s %s\\n" (Lib.zzz_f Lib.x) Lib.data Side.s
"""


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    harness_section()

    proj = os.path.join(WORK, "proj")
    os.makedirs(proj)
    write(os.path.join(proj, "side.ml"), 'let s = "side"\n')
    write(os.path.join(proj, "lib.ml"), LIB % (40, 7))
    write(os.path.join(proj, "main.ml"), MAIN)
    out = os.path.join(WORK, "prog")
    units = out + ".units"

    def build(extra=None):
        env = {"OCAML_SA_SEPARATE_STATS": "1", "OCAML_SA_TIMING": "1"}
        env.update(extra or {})
        r = run([os.path.join(HERE, "compile.sh"), "--separate",
                 "--project", proj, "-o", out], env)
        man = {}
        mp = os.path.join(units, "manifest.json")
        if os.path.exists(mp):
            doc = json.load(open(mp))
            man = {c["name"]: c["cached"] for c in doc["chunks"]}
        return r, man

    def output():
        return run([out]).stdout

    r, man = build()
    check("cold build", r.returncode == 0 and output() == "122 entry-data side\n",
          r.stderr[-300:] if r.returncode else output())
    check("cold: nothing cached", man and not any(man.values()),
          str(sorted(man.items())[:4]))
    lib_stamp = open(os.path.join(units, "Lib.stamp")).read().strip()

    # The streamed build above cut its chunks from the frontend's
    # partition (index version 4); a kept-.sa build cuts the same
    # program from the splitter's own partition over the version 3
    # item index. Chunk bytes, stamps and the manifest's chunk
    # records must agree exactly -- that agreement is the whole
    # correctness argument for moving the partition.
    def chunk_files(directory):
        return {f: open(os.path.join(directory, f), "rb").read()
                for f in sorted(os.listdir(directory))
                if f.endswith((".sa", ".stamp"))}

    kept_out = os.path.join(WORK, "kept-early")
    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", kept_out],
            {"OCAML_SA_KEEP_SA": "1", "OCAML_SA_SEPARATE_STATS": "1"})
    check("partition index: streamed chunks and stamps match kept-.sa",
          r.returncode == 0 and "items from index" in r.stderr
          and chunk_files(units) == chunk_files(kept_out + ".units"),
          r.stderr[-200:])
    man_stream = json.load(open(os.path.join(units, "manifest.json")))
    man_kept = json.load(open(os.path.join(kept_out + ".units",
                                           "manifest.json")))
    check("partition index: manifest says partition, records agree",
          man_stream.get("items_from") == "partition"
          and [{k: v for k, v in c.items()
                if k not in ("cached", "as_s", "finish_s", "asm_lines")}
               for c in man_stream["chunks"]]
          == [{k: v for k, v in c.items()
               if k not in ("cached", "as_s", "finish_s", "asm_lines")}
              for c in man_kept["chunks"]]
          and man_stream["notes"] == man_kept["notes"],
          str(man_stream.get("items_from")))

    r, man = build()
    check("warm: hot cutoff skips frontend and splitter",
          r.returncode == 0 and "frontend and splitter skipped" in r.stderr
          and output() == "122 entry-data side\n", r.stderr[-200:])

    with open(os.path.join(proj, "lib.ml"), "a") as f:
        f.write("\n(* a comment *)\n")
    r, man = build()
    check("comment edit: every chunk identity stands, ld skipped",
          r.returncode == 0 and all(man.values())
          and "ld skipped" in r.stderr
          and output() == "122 entry-data side\n", r.stderr[-200:])

    write(os.path.join(proj, "lib.ml"), (LIB % (41, 7)) + "\n(* a comment *)\n")
    r, man = build()
    check("body edit rebuilds its chunk only",
          r.returncode == 0 and output() == "125 entry-data side\n"
          and man.get("Lib") is False and man.get("Side") is True
          and man.get("Main") is True, str(man))

    write(os.path.join(proj, "lib.ml"), (LIB % (40, 7)) + "\n(* a comment *)\n")
    r, man = build()
    check("revert restores the earlier identity exactly",
          r.returncode == 0 and output() == "122 entry-data side\n"
          and open(os.path.join(units, "Lib.stamp")).read().strip()
          == lib_stamp)

    write(os.path.join(proj, "lib.ml"), (LIB % (40, 8)) + "\n(* a comment *)\n")
    r, man = build()
    check("dead-line edit: output stands, neighbours cached",
          r.returncode == 0 and output() == "122 entry-data side\n"
          and man.get("Side") is True and man.get("Main") is True,
          "Lib cached=%s (a wholly dead item is not in any kept "
          "digest; a dead line inside a kept function is the "
          "conservative case the harness pins)" % man.get("Lib"))

    write(os.path.join(proj, "main.ml"),
          'let () = print_endline Side.s\n')
    r, man = build()
    check("dropped reference moves the kept set in untouched Lib",
          r.returncode == 0 and output() == "side\n"
          and man.get("Lib") is False, str(man))
    write(os.path.join(proj, "main.ml"), MAIN)
    r, man = build()
    check("restored reference revives it",
          r.returncode == 0 and output() == "122 entry-data side\n"
          and man.get("Lib") is False, str(man))

    # Grow Lib far past its slot slack: its region moves to the end
    # of the buffer, so Main's slot offset for Lib.x moves although
    # Main's source and fragment do not. The resolved slot lines in
    # Main's kept digests are the only place that can see it.
    with open(os.path.join(proj, "lib.ml"), "a") as f:
        f.write("".join("let grown_%d = %d\n" % (i, i) for i in range(200)))
    r, man = build()
    check("slot region move rebuilds the referrer",
          r.returncode == 0 and output() == "122 entry-data side\n"
          and man.get("Main") is False, str(man))

    write(os.path.join(proj, "lib.ml"),
          open(os.path.join(proj, "lib.ml")).read()
          .replace('"entry-data"', '"entry-data-longer"'))
    r, man = build()
    check("string const edit rebuilds its chunk, neighbours cached",
          r.returncode == 0 and output() == "122 entry-data-longer side\n"
          and man.get("Lib") is False and man.get("Side") is True,
          str(man))

    # An SA_* variable the backend has never heard of still steers
    # emission by contract, so toggling it must miss the hot cutoff
    # and every chunk stamp, in both directions.
    r, man = build({"SA_CHUNK_IDENTITY_PROBE": "1"})
    check("SA_* toggle misses hot cutoff and every chunk",
          r.returncode == 0 and "frontend and splitter skipped" not in r.stderr
          and man and not any(man.values())
          and output() == "122 entry-data-longer side\n", r.stderr[-200:])
    r, man = build()
    check("SA_* toggle back misses again",
          r.returncode == 0 and man and not any(man.values())
          and output() == "122 entry-data-longer side\n")

    # A deleted chunk file beside a live stamp and object: the
    # stamp alone must not hit, or the manifest describes a file
    # nobody can hand to the backend.
    os.remove(os.path.join(units, "Lib.sa"))
    os.remove(out)
    r, man = build()
    check("deleted chunk .sa is rewritten, neighbours cached",
          r.returncode == 0 and os.path.exists(os.path.join(units, "Lib.sa"))
          and man.get("Lib") is False and man.get("Side") is True
          and output() == "122 entry-data-longer side\n", str(man))

    write(os.path.join(units, "Side.stamp"), "bogus\n")
    os.remove(os.path.join(units, "Main.o"))
    os.remove(out)
    r, man = build()
    check("tampered stamp and deleted object rebuild",
          r.returncode == 0 and man.get("Side") is False
          and man.get("Main") is False
          and output() == "122 entry-data-longer side\n", str(man))

    r, man = build({"OCAML_SA_UNIT_FUNCS": "1"})
    check("budget change repartitions and still runs",
          r.returncode == 0 and len(man) > 20
          and output() == "122 entry-data-longer side\n",
          "%d chunks" % len(man))
    r, man = build()
    check("budget restored", r.returncode == 0
          and output() == "122 entry-data-longer side\n")

    r, man = build({"OCAML_SA_LD": "ld"})
    doc = json.load(open(os.path.join(units, "manifest.json")))
    check("linker switch relinks without moving chunk identity",
          r.returncode == 0 and doc.get("linker") == "ld"
          and all(man.values())
          and output() == "122 entry-data-longer side\n", str(man))
    r, man = build()
    check("linker restored", r.returncode == 0
          and output() == "122 entry-data-longer side\n")

    # A backend replaced at the same size and the same nanosecond
    # mtime is a different inode, and identity must say so: the old
    # stamp's size-plus-seconds could not tell them apart.
    backend = os.environ.get(
        "OCAML_SCI",
        os.path.join(HERE, "..", "ocaml-sci-81e801c", "_build", "default",
                     "bin", "main.exe"))
    copy = os.path.join(WORK, "backend-copy")
    shutil.copyfile(backend, copy)
    os.chmod(copy, 0o755)
    r, man = build({"OCAML_SCI": copy})
    check("backend copy: every chunk misses",
          r.returncode == 0 and man and not any(man.values())
          and output() == "122 entry-data-longer side\n", r.stderr[-200:])
    st = os.stat(copy)
    replacement = os.path.join(WORK, "backend-replacement")
    shutil.copyfile(backend, replacement)
    os.chmod(replacement, 0o755)
    os.utime(replacement, ns=(st.st_atime_ns, st.st_mtime_ns))
    os.rename(replacement, copy)
    r, man = build({"OCAML_SCI": copy})
    check("backend replaced same size+mtime: inode misses",
          r.returncode == 0 and "frontend and splitter skipped" not in r.stderr
          and man and not any(man.values())
          and output() == "122 entry-data-longer side\n", r.stderr[-200:])
    r, man = build({"OCAML_SCI": copy})
    check("same backend again: hot cutoff hits",
          r.returncode == 0 and "frontend and splitter skipped" in r.stderr
          and output() == "122 entry-data-longer side\n")

    # The index shapes, through the splitter directly on a kept .sa.
    # Direct splitter calls bypass compile.sh, which is where the
    # backend switches normally live: constprop off for compile
    # time, depth-2 inlining off because it miscompiles
    # exception paths at this pin (corpus 33 and 55).
    os.environ.setdefault("SA_NO_CONSTPROP", "1")
    os.environ.setdefault("SA_INLINE_DEPTH2", "0")
    kept = os.path.join(WORK, "kept")
    r = run([os.path.join(HERE, "compile.sh"), "--separate",
             "--project", proj, "-o", kept],
            {"OCAML_SA_KEEP_SA": "1", "OCAML_SA_SEPARATE_STATS": "1"})
    check("keep-sa build", r.returncode == 0
          and os.path.exists(kept + ".sa.idx"), r.stderr[-200:])
    split = os.path.join(HERE, "scripts", "split_units.py")

    def chunk_bytes(directory):
        return {f: open(os.path.join(directory, f), "rb").read()
                for f in sorted(os.listdir(directory))
                if f.endswith(".sa")}

    def do_split(label, sa):
        d = os.path.join(WORK, label + ".units")
        rr = run(["python3", split, sa, "--backend", backend,
                  "--out", os.path.join(WORK, label), "--dir", d,
                  "--stats"])
        return rr, d

    r3, d3 = do_split("v3", kept + ".sa")
    chunks_v3 = chunk_bytes(d3)
    check("v3 index chunks run",
          r3.returncode == 0 and "items from index" in r3.stderr
          and run([os.path.join(WORK, "v3")]).stdout
          == "122 entry-data-longer side\n", r3.stderr[-200:])

    # Version 2: the same index without the digest field. Identity
    # falls back to hashing the text; chunks must not move, and the
    # fallback identity must be stable enough to hit next time.
    lines = open(kept + ".sa.idx", "rb").read().split(b"\n")
    head = lines[0].split(b" ")
    head[1] = b"2"
    v2 = [b" ".join(head), lines[1]]
    for line in lines[2:]:
        v2.append(b" ".join(line.split(b" ")[:11]) if line else line)
    shutil.copyfile(kept + ".sa", os.path.join(WORK, "v2.sa"))
    with open(os.path.join(WORK, "v2.sa.idx"), "wb") as f:
        f.write(b"\n".join(v2))
    r2, d2 = do_split("v2prog", os.path.join(WORK, "v2.sa"))
    check("v2 index: text-hash identity, same chunks",
          r2.returncode == 0 and "items from index" in r2.stderr
          and chunk_bytes(d2) == chunks_v3
          and run([os.path.join(WORK, "v2prog")]).stdout
          == "122 entry-data-longer side\n", r2.stderr[-200:])
    r2b, _ = do_split("v2prog", os.path.join(WORK, "v2.sa"))
    check("v2 identity hits on the second run",
          r2b.returncode == 0 and "digest unchanged" in r2b.stderr,
          r2b.stderr[-200:])

    # A malformed kept digest refuses the index for the text rather
    # than naming chunks with a digest nobody composed.
    bad = []
    for line in lines:
        f = line.split(b" ")
        if len(f) > 11 and f[0] == b"f":
            f[11] = b"z" * 32
            line = b" ".join(f)
        bad.append(line)
    shutil.copyfile(kept + ".sa", os.path.join(WORK, "bad.sa"))
    with open(os.path.join(WORK, "bad.sa.idx"), "wb") as f:
        f.write(b"\n".join(bad))
    rb, db = do_split("badprog", os.path.join(WORK, "bad.sa"))
    man_b = json.load(open(os.path.join(db, "manifest.json")))
    check("malformed kept digest: index refused, text chunks same",
          rb.returncode == 0 and man_b.get("items_from") == "text"
          and chunk_bytes(db) == chunks_v3
          and run([os.path.join(WORK, "badprog")]).stdout
          == "122 entry-data-longer side\n", rb.stderr[-200:])

    # The partition index through the splitter directly: a valid
    # stream, a corrupted one, and one cut under other budgets.
    # The frontend is run the way compile.sh runs it, off the
    # build directory the kept build left behind.
    build_dir = os.path.join(proj, "_ocaml_sa_build")
    mls = open(os.path.join(build_dir, ".mls")).read().splitlines()
    frontend = os.path.join(HERE, "_build", "default", "bin", "main.exe")
    env = dict(os.environ)
    stream = subprocess.run(
        [frontend, "--unit-cache", os.path.join(build_dir, ".unit-cache"),
         "--deps", os.path.join(build_dir, ".deps"),
         "-I", build_dir] + mls + ["--split-stream"],
        capture_output=True, cwd=proj, env=env)
    header, _, rest = stream.stdout.partition(b"\n")
    hparts = header.split(b" ")
    index_len = int(hparts[2]) if len(hparts) in (4, 5) else 0
    index_bytes = rest[:index_len]
    if len(hparts) == 5:
        # Stream version 2 (splice rope): manifest plus inline
        # pieces; assemble the SA the way the splitter's rope
        # would, and keep the original payload to feed it whole.
        import struct as _struct
        manifest_len = int(hparts[4])
        manifest = rest[index_len:index_len + manifest_len]
        inline = rest[index_len + manifest_len:]
        n_pieces, = _struct.unpack_from("<I", manifest, 0)
        mpos, inline_off, assembled = 4, 0, bytearray()
        for _ in range(n_pieces):
            kind = manifest[mpos]; mpos += 1
            sa_off, plen = _struct.unpack_from("<QQ", manifest, mpos)
            mpos += 16
            assert sa_off == len(assembled), "pieces tile the SA"
            if kind == 0:
                assembled += inline[inline_off:inline_off + plen]
                inline_off += plen
            else:
                seg_off, path_len = _struct.unpack_from(
                    "<QI", manifest, mpos)
                mpos += 12
                path = manifest[mpos:mpos + path_len].decode()
                mpos += path_len
                with open(path, "rb") as f:
                    f.seek(seg_off)
                    assembled += f.read(plen)
        assert inline_off == len(inline)
        sa_bytes = bytes(assembled)
    else:
        sa_bytes = rest[index_len:]
    check("frontend streams a version 4 partition index",
          stream.returncode == 0
          and index_bytes.startswith(b"ocaml-sa-split-index 4 "),
          header.decode() + " " + index_bytes[:40].decode("utf-8", "replace"))

    def do_stream(label, index, extra=()):
        d = os.path.join(WORK, label + ".units")
        payload = (b"ocaml-sa-split-stream 1 %d %d\n"
                   % (len(index), len(sa_bytes))) + index + sa_bytes
        rr = subprocess.run(
            ["python3", split, "-", "--backend", backend,
             "--out", os.path.join(WORK, label), "--dir", d,
             "--stats"] + list(extra),
            input=payload, capture_output=True, env=env)
        return rr, d

    if len(hparts) == 5:
        global conditional_checks
        conditional_checks += 1
        # The version 2 payload itself, whole: segment slices by
        # reference must cut the same chunks as the kept .sa.
        d2 = os.path.join(WORK, "v2prog.units")
        rr = subprocess.run(
            ["python3", split, "-", "--backend", backend,
             "--out", os.path.join(WORK, "v2prog"), "--dir", d2,
             "--stats"], input=stream.stdout, capture_output=True,
            env=env)
        check("v2 splice stream: chunks match the kept-.sa chunks",
              rr.returncode == 0 and b"items from partition" in rr.stderr
              and chunk_bytes(d2) == chunks_v3
              and run([os.path.join(WORK, "v2prog")]).stdout
              == "122 entry-data-longer side\n",
              rr.stderr[-200:].decode("utf-8", "replace"))
    r4, d4 = do_stream("v4prog", index_bytes)
    check("v4 stream: partition chunks match the kept-.sa chunks",
          r4.returncode == 0 and b"items from partition" in r4.stderr
          and chunk_bytes(d4) == chunks_v3
          and run([os.path.join(WORK, "v4prog")]).stdout
          == "122 entry-data-longer side\n",
          r4.stderr[-200:].decode("utf-8", "replace"))
    # Corrupt a chunk directory offset: the last directory entry
    # sits just before the records; flipping bytes deep in the
    # index must refuse it for the text, never chunk wrongly.
    bad_index = bytearray(index_bytes)
    nl = bad_index.index(b"\n")
    for i in range(nl + 1, min(nl + 9, len(bad_index))):
        bad_index[i] ^= 0xFF
    rb4, db4 = do_stream("v4bad", bytes(bad_index))
    man_b4 = json.load(open(os.path.join(db4, "manifest.json")))
    check("malformed partition index: refused, text chunks same",
          rb4.returncode == 0 and man_b4.get("items_from") == "text"
          and chunk_bytes(db4) == chunks_v3
          and run([os.path.join(WORK, "v4bad")]).stdout
          == "122 entry-data-longer side\n",
          rb4.stderr[-200:].decode("utf-8", "replace"))
    rbudget, dbudget = do_stream("v4budget", index_bytes,
                                 ["--budget-funcs", "1"])
    man_budget = json.load(open(os.path.join(dbudget, "manifest.json")))
    check("budget-mismatched partition index: text repartitions",
          rbudget.returncode == 0
          and man_budget.get("items_from") == "text"
          and len(man_budget["chunks"]) > len(chunks_v3)
          and run([os.path.join(WORK, "v4budget")]).stdout
          == "122 entry-data-longer side\n",
          rbudget.stderr[-200:].decode("utf-8", "replace"))

    # Identity against pieces, in process, on the real program.
    spec = importlib.util.spec_from_file_location("split_units", split)
    su = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(su)
    sa = open(kept + ".sa", "rb").read()
    idx = open(kept + ".sa.idx", "rb").read()
    import hashlib
    preamble, items = su.load_index(idx, sa, hashlib.md5(sa).hexdigest())
    chunks, funcs, consts, externs, vt, _notes = su.partition(
        items, 60000, 800)
    orders = {it.name: it.order for it in items}
    view = memoryview(sa)
    stamp_inputs = b'["backend",[["SA_NO_CONSTPROP","1"]]]'
    agree = True
    identities = {}
    for ch in chunks:
        ident = su.chunk_identity(ch, preamble, funcs, consts, externs,
                                  vt, orders, view, stamp_inputs)
        pieces, foreign, cs, sa_lines = su.chunk_pieces(
            ch, preamble, funcs, consts, externs, vt, orders, view)
        agree = agree and ident is not None \
            and ident[1] == foreign and ident[2] == cs \
            and ident[3] == sa_lines
        identities[ch["name"]] = ident[0]
    check("identity and pieces agree on sets and line counts", agree,
          "%d chunks" % len(chunks))

    def identity_of(name, **kw):
        ch = next(c for c in chunks if c["name"] == name)
        return su.chunk_identity(
            ch, kw.get("preamble", preamble), funcs, consts, externs,
            vt, orders, view, kw.get("stamp", stamp_inputs))[0]

    # A foreign function's body moving -- its kept digest -- must
    # not move a chunk that only declares it: runtime declares
    # Lib's init chunk, whose head does not move.
    lib_init = next(it for it in funcs.values()
                    if it.name.startswith(b"ocaml_init_Lib_"))
    saved = lib_init.digest
    lib_init.digest = b"0" * 32
    check("foreign body move: declaring chunk stands, owner moves",
          identity_of("runtime") == identities["runtime"]
          and identity_of("Lib") != identities["Lib"])
    lib_init.digest = saved
    check("digest restored: identity restored",
          identity_of("Lib") == identities["Lib"])
    check("preamble move moves every chunk",
          identity_of("Lib", preamble=preamble + [b"// moved"])
          != identities["Lib"]
          and identity_of("Side", preamble=preamble + [b"// moved"])
          != identities["Side"])
    check("stamp inputs move identity",
          identity_of("Lib", stamp=b'["other-backend",[]]')
          != identities["Lib"])
    lib_chunk = next(c for c in chunks if c["name"] == "Lib")
    renamed = dict(lib_chunk, name="LibRenamed")
    check("chunk name is in the identity",
          su.chunk_identity(renamed, preamble, funcs, consts, externs,
                            vt, orders, view, stamp_inputs)[0]
          != identities["Lib"])
    swapped = dict(lib_chunk,
                   funcs=list(reversed(lib_chunk["funcs"])))
    check("function order is in the identity",
          su.chunk_identity(swapped, preamble, funcs, consts, externs,
                            vt, orders, view, stamp_inputs)[0]
          != identities["Lib"])

    if passed + len(failed) != EXPECTED_TOTAL + conditional_checks:
        failed.append("case total %d != %d"
                      % (passed + len(failed),
                         EXPECTED_TOTAL + conditional_checks))
        print("FAIL case total %d != %d"
              % (passed + len(failed) - 1,
                 EXPECTED_TOTAL + conditional_checks))
    print("chunk_identity: %d passed, %d failed" % (passed, len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
