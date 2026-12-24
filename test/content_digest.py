#!/usr/bin/env python3
"""The fast content digest, tested for the ways an identity can lie.

bin/dce.ml's content_digest replaced MD5 for section digests,
per-function span digests, the kept-digest composition, summary
cache keys, the binary digest and the driver's file/table/key
digests: same 32-hex shape, no cryptographic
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
passed, failed = 0, []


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
      ("bytes", Dce.content_digest_bytes (Bytes.of_string big) = d big
       && Dce.content_digest_bytes (Bytes.create 0) = d "");
      ("bytes-sensitivity",
       let b = Bytes.of_string big in
       let before = Dce.content_digest_bytes b in
       Bytes.set b 99999 (Char.chr (Char.code (Bytes.get b 99999) lxor 1));
       Dce.content_digest_bytes b <> before);
      ("binary-digest", String.length (Lazy.force Dce.binary_digest) = 32);
      ("file", Dce.content_digest_file Sys.argv.(1) = d big);
      ("file-empty", Dce.content_digest_file Sys.argv.(2) = d "");
      ("file-missing-raises",
       try ignore (Dce.content_digest_file Sys.argv.(3)); false
       with Sys_error _ -> true);
      ("cache-key", String.length (Dce.cache_key [ "parse"; d big ]) = 32
       && Dce.cache_key [ "parse"; d big ] = Dce.cache_key [ "parse"; d big ]
       && Dce.cache_key [ "parse"; d big ] <> Dce.cache_key [ "later"; d big ]) ]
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
        big_path = os.path.join(WORK, "big.bin")
        with open(big_path, "wb") as f:
            f.write(bytes((i * 31) % 251 for i in range(100000)))
        empty_path = os.path.join(WORK, "empty.bin")
        open(empty_path, "wb").close()
        out = subprocess.run(
            [os.path.join(WORK, "harness"), big_path, empty_path,
             os.path.join(WORK, "no-such-file")],
            capture_output=True, text=True).stdout
        for line in out.splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2:
                check(parts[1], parts[0] == "ok")
    print("content-digest: %d passed, %d failed" % (passed, len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
