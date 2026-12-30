#!/usr/bin/env python3
"""The fast content digest, tested for the ways an identity can lie.

bin/dce.ml's content_digest replaced MD5 for section digests and
per-function span digests: same 32-hex shape, no cryptographic
claim. What has to hold is what cache keys and chunk stamps rely
on -- deterministic, sensitive to every byte and to length (a
trailing zero is a different text), and the substring form equal
to digesting the slice, because the parse summary digests spans
in place while other callers digest whole sections. Speed is not
asserted here; docs/COMPILE-PERF.md carries the readings.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work_content_digest")
# The harness must report exactly these cases, in this order:
# a harness that prints nothing (or drops a case) must fail the
# gate, not pass it with only "harness builds" counted.
EXPECTED = ["shape", "hex", "deterministic", "empty-vs-nul",
            "trailing-nul", "length-at-word", "first-byte",
            "middle-byte", "last-byte", "tail-byte", "substring",
            "substring-empty", "order", "span-purity", "span-at-end",
            "span-trailing-nul", "span-sensitivity"]
passed, failed = 0, []
# Success-path check total, pinned so a check cannot silently
# vanish: harness builds 1 + harness exits clean 1 + the 17
# EXPECTED cases 17 + case set exact 1.  Deleting the per-case
# check call once left 3 passed, 0 failed, exit 0.
EXPECTED_TOTAL = 20


def check(name, ok, detail=""):
    global passed
    if ok:
        passed += 1
        print("ok   %s %s" % (name, detail))
    else:
        failed.append(name)
        print("FAIL %s %s" % (name, detail))


HARNESS = r'''
let d = Dce.content_digest
let sub = Dce.content_digest_substring
let sh = Dce.span_hash
let flip s i =
  let b = Bytes.of_string s in
  Bytes.set b i (Char.chr (Char.code s.[i] lxor 1));
  Bytes.to_string b
let () =
  let big = String.init 100000 (fun i -> Char.chr (i * 31 mod 251)) in
  let cases =
    [ ("shape", String.length (d "") = 32
       && String.length (d big) = 32);
      ("hex", String.for_all
         (fun c -> (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))
         (d big));
      ("deterministic", d big = d (String.sub big 0 (String.length big)));
      ("empty-vs-nul", d "" <> d "\000");
      ("trailing-nul", d "abc" <> d "abc\000"
       && d "abc\000" <> d "abc\000\000");
      ("length-at-word", d (String.make 8 'x') <> d (String.make 9 'x')
       && d (String.make 7 'x') <> d (String.make 8 'x'));
      ("first-byte", d big <> d (flip big 0));
      ("middle-byte", d big <> d (flip big 50000));
      ("last-byte", d big <> d (flip big (String.length big - 1)));
      ("tail-byte", d "0123456789" <> d (flip "0123456789" 9));
      ("substring", sub big 100 5000 = d (String.sub big 100 5000)
       && sub big 0 (String.length big) = d big
       && sub "hello world" 6 5 = d "world");
      ("substring-empty", sub big 10 0 = d "");
      ("order", d "ab" <> d "ba"
       && d "0123456789abcdef" <> d "89abcdef01234567");
      (* The name table's span hash: the same name as a span of a
         larger text and as a whole string must land together, at
         every length around the word boundary, whatever bytes
         follow the span; and a trailing zero is a different name,
         because the short form masks the word it reads past the
         end. *)
      ("span-purity",
       let text = "xx" ^ big ^ "yy" in
       List.for_all
         (fun n ->
           sh text 2 (2 + n) = sh (String.sub big 0 n) 0 n
           && sh text (100 - n) 100
              = sh (String.sub text (100 - n) n) 0 n)
         [ 0; 1; 2; 3; 7; 8; 9; 15; 16; 17; 31; 32; 33; 40 ]);
      ("span-at-end",
       sh "abc" 0 3 = sh "xabc" 1 4 && sh "" 0 0 = sh "abc" 3 3);
      ("span-trailing-nul",
       sh "abc" 0 3 <> sh "abc\000" 0 4
       && sh "abcdefgh" 0 8 <> sh "abcdefgh\000" 0 9);
      ("span-sensitivity",
       sh big 0 40 <> sh (flip big 39) 0 40
       && sh big 0 40 <> sh (flip big 0) 0 40
       && sh "v123" 0 4 <> sh "v124" 0 4) ]
  in
  List.iter
    (fun (name, ok) -> Printf.printf "%s %s\n" (if ok then "ok" else "FAIL") name)
    cases
'''


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    shutil.copyfile(os.path.join(HERE, "bin", "dce.ml"),
                    os.path.join(WORK, "dce.ml"))
    with open(os.path.join(WORK, "harness.ml"), "w") as f:
        f.write(HARNESS)
    r = subprocess.run(
        ["ocamlc", "-I", WORK, "-o", os.path.join(WORK, "harness"),
         "unix.cma",
         os.path.join(WORK, "dce.ml"), os.path.join(WORK, "harness.ml")],
        capture_output=True, text=True)
    check("harness builds", r.returncode == 0, r.stderr[-300:])
    if r.returncode == 0:
        run = subprocess.run([os.path.join(WORK, "harness")],
                             capture_output=True, text=True)
        check("harness exits clean", run.returncode == 0,
              run.stderr[-300:])
        seen = []
        for line in run.stdout.splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2:
                seen.append(parts[1])
                check(parts[1], parts[0] == "ok")
        check("case set exact", seen == EXPECTED,
              "" if seen == EXPECTED else "seen=%r" % (seen,))
    if passed + len(failed) != EXPECTED_TOTAL:
        failed.append("case total %d != %d"
                      % (passed + len(failed), EXPECTED_TOTAL))
    print("content-digest: %d passed, %d failed" % (passed, len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
