#!/usr/bin/env python3
"""ocaml_sa_aes_gcm in the mainline frontend (muse 84536).

The primitive lived only in the sq fork, so sqrequest needed a
forked frontend to build; mainline now carries the table row, the
bear sa_aes_gcm_encrypt/decrypt externs and the runtime wrapper.
What is held here: the zero-key NIST-shaped vectors for AES-128
and AES-256 (cross-checked against node's crypto, not against
our own output), a decrypt round trip, and every loud status --
4 on a tampered tag, 1 on a bad key length, a short nonce and a
ciphertext shorter than the tag. The churn loop keeps live
strings across allocation pressure before each call, because the
wrapper roots its inputs across the output allocation and a
moving collection is exactly what would break an unrooted port.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work_aes_gcm")

SRC = r"""
external aes_gcm : int -> string -> string -> string -> string -> int * string
  = "ocaml_sa_aes_gcm"
external ecdsa_verify : string -> string -> string -> int * int
  = "ocaml_sa_ecdsa_p256_verify"
external ecdsa384_verify : string -> string -> string -> int * int
  = "ocaml_sa_ecdsa_p384_verify"
external x25519 : string -> string -> int * string
  = "ocaml_sa_x25519"
external decode_dl : string -> (Bytes.t -> int) -> (string -> unit) -> unit
  = "sq_decode_dl"

(* sq_decode_dl's stub lives in the Unix unit, so the program must
   reference Unix for that unit to join the compilation, exactly as
   sqrequest itself does. *)
let _unix_anchor = Unix.getpid

let unhex h =
  String.init (String.length h / 2) (fun i ->
    Char.chr (int_of_string ("0x" ^ String.sub h (2 * i) 2)))

let hex s =
  let b = Buffer.create (2 * String.length s) in
  String.iter (fun c -> Printf.bprintf b "%02x" (Char.code c)) s;
  Buffer.contents b

let zeros n = String.make n '\000'

let () =
  let nonce = zeros 12 in
  let st128, ct128 = aes_gcm 1 (zeros 16) nonce "" (zeros 16) in
  Printf.printf "enc128 %d %s\n" st128 (hex ct128);
  let st256, ct256 = aes_gcm 1 (zeros 32) nonce "" (zeros 16) in
  Printf.printf "enc256 %d %s\n" st256 (hex ct256);
  let std, pt = aes_gcm 0 (zeros 16) nonce "" ct128 in
  Printf.printf "dec128 %d %s\n" std (hex pt);
  let tampered = Bytes.of_string ct128 in
  Bytes.set tampered 31 (Char.chr (Char.code (Bytes.get tampered 31) lxor 1));
  let stt, _ = aes_gcm 0 (zeros 16) nonce "" (Bytes.to_string tampered) in
  Printf.printf "tamper %d\n" stt;
  let stk, _ = aes_gcm 1 (zeros 15) nonce "" (zeros 16) in
  Printf.printf "badkey %d\n" stk;
  let stn, _ = aes_gcm 1 (zeros 16) (zeros 11) "" (zeros 16) in
  Printf.printf "shortnonce %d\n" stn;
  let sts, _ = aes_gcm 0 (zeros 16) nonce "" (zeros 8) in
  Printf.printf "shortct %d\n" sts;
  let ste, cte = aes_gcm 1 (zeros 16) nonce "aad" "" in
  let ste2, pte = aes_gcm 0 (zeros 16) nonce "aad" cte in
  Printf.printf "empty %d %d %d %s\n" ste (String.length cte) ste2 (hex pte);
  (* Live inputs across allocation pressure: build each round's
     key and data fresh, churn the heap, then encrypt and check
     the round trip still answers the same bytes. *)
  let acc = ref 0 in
  for i = 1 to 200 do
    let key = String.init 32 (fun j -> Char.chr ((i + j) land 0xff)) in
    let data = String.init 1000 (fun j -> Char.chr ((i * 7 + j) land 0xff)) in
    let junk = Array.init 2000 (fun j -> String.make 64 (Char.chr (j land 0xff))) in
    acc := !acc + String.length junk.(i mod 2000);
    let st, ct = aes_gcm 1 key nonce "aad" data in
    let st2, pt2 = aes_gcm 0 key nonce "aad" ct in
    if st <> 0 || st2 <> 0 || pt2 <> data then begin
      Printf.printf "churn FAIL round %d st %d %d\n" i st st2;
      exit 1
    end
  done;
  Printf.printf "churn ok %d\n" !acc;
  (* P-256 generator point (private key 1), signature over "hello"
     made and checked with node's crypto. *)
  let pk = unhex "6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c2964fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5" in
  let sig_ = unhex "db8e77093c1367d08ef44a9ae0406f49564701fbe1a9b08261e88d73cdcf6319dcd848667454507cf95035d4cc92d87dfd1cb53e4c760561d56d8157095ef0c9" in
  let stv, valid = ecdsa_verify pk "hello" sig_ in
  Printf.printf "ecdsa %d %d\n" stv valid;
  let stv2, valid2 = ecdsa_verify pk "hellp" sig_ in
  Printf.printf "ecdsa-badmsg %d %d\n" stv2 valid2;
  let stv3, valid3 = ecdsa_verify (zeros 63) "hello" sig_ in
  Printf.printf "ecdsa-shortpk %d %d\n" stv3 valid3;
  (* P-384 generator point (private key 1), signature over "hello"
     with SHA-384 made and checked with node's crypto. *)
  let pk384 = unhex "aa87ca22be8b05378eb1c71ef320ad746e1d3b628ba79b9859f741e082542a385502f25dbf55296c3a545e3872760ab73617de4a96262c6f5d9e98bf9292dc29f8f41dbd289a147ce9da3113b5f0b8c00a60b1ce1d7e819d7a431d7c90ea0e5f" in
  let sig384 = unhex "cd2c2745239f887be16b24bdeaf571a8f1b891d815cf021965109f7ec8526804e10abca0a7c73ede7b87f9904edeeaac5d602d4c7a9295dc49355af44a0d107635b617bb7fbfa9fbd0ea07d633fe8a5782220deb7463635659296bfbae281cdd" in
  let stv4, valid4 = ecdsa384_verify pk384 "hello" sig384 in
  Printf.printf "ecdsa384 %d %d\n" stv4 valid4;
  let stv5, valid5 = ecdsa384_verify pk384 "hellp" sig384 in
  Printf.printf "ecdsa384-badmsg %d %d\n" stv5 valid5;
  let stv6, valid6 = ecdsa384_verify (zeros 95) "hello" sig384 in
  Printf.printf "ecdsa384-shortpk %d %d\n" stv6 valid6;
  (* RFC 7748: Alice's scalar, her public key from the base point,
     and the shared secret with Bob's public key. A small-order u
     answers all zero for the caller to reject, and a short scalar
     is status 1 with a zeroed output, never read past its block.
     The churn loop re-checks the shared secret under allocation
     pressure, because the wrapper roots its output across the
     pair allocation and must re-read it from the frame after. *)
  let alice = unhex "77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a" in
  let base9 = unhex "0900000000000000000000000000000000000000000000000000000000000000" in
  let bobpub = unhex "de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f" in
  let stx, alicepub = x25519 alice base9 in
  Printf.printf "x25519-pub %d %s\n" stx (hex alicepub);
  let stx2, shared = x25519 alice bobpub in
  Printf.printf "x25519-shared %d %s\n" stx2 (hex shared);
  let stx3, small = x25519 alice (zeros 32) in
  Printf.printf "x25519-smallorder %d %s\n" stx3 (hex small);
  let stx4, shortout = x25519 (zeros 31) bobpub in
  Printf.printf "x25519-short %d %s\n" stx4 (hex shortout);
  for i = 1 to 200 do
    let junk = Array.init 2000 (fun j -> String.make 64 (Char.chr ((i + j) land 0xff))) in
    acc := !acc + String.length junk.(i mod 2000);
    let stc, sharedc = x25519 alice bobpub in
    if stc <> 0 || sharedc <> shared then begin
      Printf.printf "x25519 churn FAIL round %d st %d\n" i stc;
      exit 1
    end
  done;
  Printf.printf "x25519-churn ok %d\n" !acc;
  (try
     decode_dl "bogus" (fun _ -> 0) (fun _ -> ());
     Printf.printf "decode-bogus accepted\n"
   with Failure m -> Printf.printf "decode-bogus %s\n" m)
"""

WANT = [
    "enc128 0 0388dace60b6a392f328c2b971b2fe78ab6e47d42cec13bdf53a67b21257bddf",
    "enc256 0 cea7403d4d606b6e074ec5d3baf39d18d0d1c8a799996bf0265b98b5d48ab919",
    "dec128 0 " + "00" * 16,
    "tamper 4",
    "badkey 1",
    "shortnonce 1",
    "shortct 1",
    "empty 0 16 0 ",
    "churn ok 12800",
    "ecdsa 0 1",
    "ecdsa-badmsg 0 0",
    "ecdsa-shortpk 1 0",
    "ecdsa384 0 1",
    "ecdsa384-badmsg 0 0",
    "ecdsa384-shortpk 1 0",
    "x25519-pub 0 8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a",
    "x25519-shared 0 4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742",
    "x25519-smallorder 0 " + "00" * 32,
    "x25519-short 1 " + "00" * 32,
    "x25519-churn ok 25600",
    "decode-bogus sqrequest: unknown dl decoder kind",
]

# Pinned total: the probe prints and WANT shrinking together
# must fail loudly, not pass with fewer checks ok.
EXPECTED_TOTAL = 21


def main():
    if len(WANT) != EXPECTED_TOTAL:
        print("FAIL aes-gcm case total %d != %d"
              % (len(WANT), EXPECTED_TOTAL))
        return 1
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    src = os.path.join(WORK, "aes_gcm_probe.ml")
    with open(src, "w") as f:
        f.write(SRC)
    exe = os.path.join(WORK, "aes_gcm_probe")
    build = subprocess.run(
        [os.path.join(HERE, "compile.sh"), src, "-o", exe],
        capture_output=True, text=True)
    if build.returncode != 0:
        print("FAIL aes-gcm build")
        print(build.stdout[-3000:], build.stderr[-3000:])
        return 1
    run = subprocess.run([exe], capture_output=True, text=True, timeout=60)
    got = run.stdout.splitlines()
    if run.returncode != 0 or got != WANT:
        print("FAIL aes-gcm rc=%d" % run.returncode)
        for w, g in zip(WANT, got):
            print("  want %s\n  got  %s" % (w, g))
        if len(got) != len(WANT):
            print("  lines want %d got %d" % (len(WANT), len(got)))
        print(run.stderr[-2000:])
        return 1
    print("aes-gcm: %d checks ok (128/256 vectors, statuses, churn, ecdsa p256/p384, x25519, decode_dl)"
          % len(WANT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
