#!/usr/bin/env python3
"""Audit: the crypto/random contract behind TLS and Digest.

serve's reply path (sqrequest TLS handshake and data plane),
Digest, and Random.self_init ride these exits. This audit pins
the frontend half so a host implementing them (sunny's JS host,
xiaohuoche's WASM host) knows the exact shapes:

- seven exits, NO capability gate: sa_md5,
  sa_aes_gcm_encrypt, sa_aes_gcm_decrypt,
  sa_ecdsa_p256_verify, sa_ecdsa_p384_verify, sa_x25519,
  sa_crypto_random_bytes. None is stripped and no
  OCAML_SA_EXITS name selects them, so every host must supply
  all seven imports unconditionally -- a host without them
  cannot link a program that merely mentions Digest;
- sa_md5(&data, len u64, &out) -> i64 writes exactly the raw
  sixteen digest bytes into the caller's buffer and nothing
  else (sentinel-checked), so out is the tag-252 digest
  string itself. Known silent corner, stated not hidden: the
  frontend assigns the status and never reads it -- a host
  answering failure still yields a sixteen-byte string of
  whatever it wrote (or did not);
- aes_gcm: key 16 or 32 bytes only, nonce read as exactly
  twelve bytes with NO length argument, encrypt writes
  ciphertext beside the sixteen-byte tag, decrypt answers 4
  on tag mismatch, 1 on bad key length or ciphertext
  shorter than the tag, 9 when capacity is short with the
  needed length in out_len either way. The frontend always
  passes exact capacity (encrypt dlen+16, decrypt dlen-16,
  zero when dlen<16) so 9 cannot arise unless host
  arithmetic moved, and it answers a short nonce (<12)
  itself as status 1 without calling through, so a short
  string is never read past its block. Answer is the pair
  (status, output); the caller refuses loudly on unexpected
  status instead of trusting bytes;
- ecdsa verify: public point and signature are fixed raw
  widths with no length arguments (P-256 64+64, message
  hashed SHA-256 inside; P-384 96+96, SHA-384 inside),
  out_valid is a dword written before any check. Status 0
  with valid 1/0 is the verdict, status 1 a bad point or
  null argument. The frontend length-checks both fixed
  reads and answers status 1, valid 0 itself without
  calling through; no allocation happens before the call;
- x25519: scalar and u thirty-two raw bytes each, no length
  arguments; clamping and the u top-bit mask happen inside
  per RFC 7748, an all-zero output for a small-order u is
  returned as-is for the caller to reject. Status 0
  success, 1 null argument; the frontend answers wrong
  lengths as status 1 with a zeroed output without calling
  through, and runs the multiplication into a stack buffer
  before any allocation;
- random seed: sa_crypto_random_bytes(&buf, 64) -> i64,
  status 0 is success; it loops over partial reads but does
  not retry EINTR and can answer 6 with the buffer half
  full, so the frontend retries up to 16 tries. Known
  silent corner, stated not hidden: if entropy never
  arrives the seed falls back to wall clock and pid through
  an LCG (mul 6364136223846793005) because self_init must
  not fail -- a host whose random exit always fails gets
  predictable seeds, not an error. The seed array is
  sixteen ints, each a 30-bit word (mask 1073741823)
  tagged; only the first 64 bytes of entropy are read, as
  sixteen 4-byte words.

Pinned, 2026-12-29:
- the seven extern declarations, each exactly once;
- no crypto/random capability in exit_capabilities;
- ocaml_md5_string body and its unchecked status;
- aes_gcm nonce gate, exact capacities, pair shape;
- ecdsa fixed-width gates and dword valid read, both curves;
- x25519 fixed-width gate and zeroed stack buffer;
- random_seed retry bound, clock/pid fallback, 30-bit mask;
- the sqrequest seam primitive rows and arities;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/crypto_random_contract_audit.py
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


main_ml = read_text("bin/main.ml")
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

for decl in (
        "@extern sa_md5(&data: ptr, len: u64, &out: ptr) -> i64",
        "@extern sa_aes_gcm_encrypt(&key: ptr, key_len: u64, "
        "&nonce: ptr, &aad: ptr, aad_len: u64, &pt: ptr, "
        "pt_len: u64, &out: ptr, cap: u64, &out_len: ptr) -> i32",
        "@extern sa_aes_gcm_decrypt(&key: ptr, key_len: u64, "
        "&nonce: ptr, &aad: ptr, aad_len: u64, &ct: ptr, "
        "ct_len: u64, &out: ptr, cap: u64, &out_len: ptr) -> i32",
        "@extern sa_ecdsa_p256_verify(&pk: ptr, &msg: ptr, "
        "msg_len: u64, &sig: ptr, &out_valid: ptr) -> i32",
        "@extern sa_ecdsa_p384_verify(&pk: ptr, &msg: ptr, "
        "msg_len: u64, &sig: ptr, &out_valid: ptr) -> i32",
        "@extern sa_x25519(&scalar: ptr, &u: ptr, &out: ptr) -> i32",
        "@extern sa_crypto_random_bytes(&buf: ptr, len: u64) -> i64"):
    check("extern declared once, never stripped: "
          + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("no crypto/random capability gate exists",
      '("crypto"' not in main_ml and '("random"' not in main_ml
      and '("md5"' not in main_ml
      and '[ ("signals", 1); ("sigmask", 2); ("itimer", 4);'
          ' ("ioctl", 8);' in main_ml)


def body_of(name):
    m = re.search(r"\n@%s\(.*?(?=\n@|\Z)" % name, main_ml, re.S)
    return m.group(0) if m else ""


md5 = body_of("ocaml_md5_string")
check("md5: source rooted across alloc, sixteen-byte out, "
      "status assigned and never read",
      "fr = call @ocaml_gc_shadow_push(1)" in md5
      and "d = call @ocaml_bytes_alloc(16)" in md5
      and "src = add s, ofs" in md5
      and "st = call @sa_md5(&src, len, &d)" in md5
      and md5.count("st =") == 1 and "return d" in md5)

aes = body_of("ocaml_aes_gcm_sa")
check("aes_gcm: short nonce answered status 1, no call through",
      "nok = sge nlen, 12" in aes
      and "br nok -> L_CALL, L_BADNONCE" in aes
      and aes.index("L_BADNONCE:") < aes.index("sa_aes_gcm_encrypt"))
check("aes_gcm: exact capacities, encrypt +16 decrypt -16/0",
      "olen = add dlen, 16" in aes
      and "short = slt dlen, 16" in aes
      and "olen = sub dlen, 16" in aes
      and "st = call @sa_aes_gcm_encrypt(&key, klen, &nonce, "
          "&aad, alen, &data, dlen, &out, olen, &olenp)" in aes
      and "st = call @sa_aes_gcm_decrypt(&key, klen, &nonce, "
          "&aad, alen, &data, dlen, &out, olen, &olenp)" in aes)
check("aes_gcm: inputs rooted across allocs, answer (status, out)",
      "fr = call @ocaml_gc_shadow_push(5)" in aes
      and "pair = call @ocaml_alloc(2, 0)" in aes
      and "out = load fr+32" in aes)

for curve, width in (("p256", 64), ("p384", 96)):
    body = body_of("ocaml_ecdsa_%s_verify_sa" % curve)
    check("ecdsa %s: pk/sig exactly %d or status 1 valid 0, "
          "dword valid" % (curve, width),
          "pkok = eq pklen, %d" % width in body
          and "sigok = eq siglen, %d" % width in body
          and "st = 1" in body and "valid = 0" in body
          and "valid = load validp+0 as i32" in body
          and body.index("L_BADLEN:") <
          body.index("sa_ecdsa_%s_verify" % curve))

x = body_of("ocaml_x25519_sa")
check("x25519: scalar/u exactly 32 or status 1, zeroed stack "
      "buffer before any allocation",
      "sok = eq slen, 32" in x and "uok = eq ulen, 32" in x
      and "buf = stack_alloc 32" in x
      and x.index("buf = stack_alloc 32") <
      x.index("st = call @sa_x25519(&scalar, &u, &buf)")
      and x.index("st = call @sa_x25519") <
      x.index("out = call @ocaml_bytes_alloc(32)"))

seed = body_of("ocaml_random_seed")
check("random seed: 64 bytes, sixteen tries, clock/pid LCG "
      "fallback, sixteen 30-bit tagged ints",
      "st = call @sa_crypto_random_bytes(&buf, 64)" in seed
      and "more = slt tries, 16" in seed
      and "t = call @sa_time_unix_ns()" in seed
      and "pid = call @sa_std_process_id()" in seed
      and "t = mul t, 6364136223846793005" in seed
      and "a = call @ocaml_alloc(16, 0)" in seed
      and "v = and w, 1073741823" in seed)

check("sqrequest seam rows: raw_md5/3 aes_gcm/5 ecdsa/3 x25519/2",
      '("ocaml_sa_raw_md5", ary 3' in main_ml
      and '("ocaml_sa_aes_gcm", ary 5' in main_ml
      and 'call f "ocaml_aes_gcm_sa" [ untag f m; k; n; a; d ]'
          in main_ml
      and '("ocaml_sa_ecdsa_p256_verify", ary 3' in main_ml
      and '("ocaml_sa_ecdsa_p384_verify", ary 3' in main_ml
      and '("ocaml_sa_x25519", ary 2' in main_ml)
check("caml_sys_random_seed rides ocaml_random_seed",
      '("caml_sys_random_seed", one' in main_ml
      and 'emit f "%s = call @ocaml_random_seed()" r' in main_ml)

check("README scripts index lists this audit",
      "- scripts/crypto_random_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/crypto_random_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
