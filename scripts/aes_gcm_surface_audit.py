#!/usr/bin/env python3
"""Audit: test/aes_gcm.py's crypto gate is claimed.

test/aes_gcm.py is the gate for the sqrequest crypto seam in
the mainline frontend: AES-128/256 zero-key vectors, decrypt
round trip, loud statuses (tampered tag 4, bad key / short
nonce / short ciphertext 1), empty plaintext, churn under
allocation pressure, ECDSA P-256/P-384 verify, x25519
(RFC 7748, small-order and short scalar), and decode_dl's
loud refusal -- 21 expected lines in all.  No audit
referenced the file beyond listing it.
Red probe 2026-12-31: WANT carried no pinned total and the
summary printed len(WANT), so probe prints and WANT
shrinking together passed with fewer checks ok -- the
crypto constraint surface could vanish line by line and
the gate stayed green.  Fixed in the same change:
EXPECTED_TOTAL = 21, checked before any build.

Pinned, 2026-12-31:
- shebang, docstring opening and import surface exactly;
- EXPECTED_TOTAL exact (the empty-gate guard) and its check;
- the 21 WANT line heads present, in order, exact;
- the five externs exact (aes_gcm, ecdsa p256/p384,
  x25519, decode_dl) plus the Unix anchor;
- both churn loops run 200 rounds;
- loud status lines exact (tamper 4, the 1s, shortpk 1 0);
- build shape: compile.sh on the probe, run timeout 60,
  exact line-for-line comparison against WANT;
- summary shape and exit code;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/aes_gcm_surface_audit.py
"""
import ast
import os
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


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


text = read("test/aes_gcm.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

tree = ast.parse(text)
want = []
for node in tree.body:
    if (isinstance(node, ast.Assign)
            and getattr(node.targets[0], "id", "") == "WANT"):
        for elt in node.value.elts:
            if isinstance(elt, ast.Constant):
                want.append(elt.value)
            elif isinstance(elt, ast.BinOp):
                want.append(elt.left.value)

check("shebang and docstring claim exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""ocaml_sa_aes_gcm in the mainline '
      'frontend (muse 84536).')
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import os", "import shutil", "import subprocess",
          "import sys"])
check("expected total exact",
      "EXPECTED_TOTAL = 21" in code)
check("empty-gate guard exact",
      "if len(WANT) != EXPECTED_TOTAL:" in code
      and 'print("FAIL aes-gcm case total %d != %d"' in code)
check("want heads exact in order",
      [w.split(" ")[0] for w in want]
      == ["enc128", "enc256", "dec128", "tamper", "badkey",
          "shortnonce", "shortct", "empty", "churn", "ecdsa",
          "ecdsa-badmsg", "ecdsa-shortpk", "ecdsa384",
          "ecdsa384-badmsg", "ecdsa384-shortpk", "x25519-pub",
          "x25519-shared", "x25519-smallorder", "x25519-short",
          "x25519-churn", "decode-bogus"])
check("externs exact",
      all(name in text for name in (
          '= "ocaml_sa_aes_gcm"',
          '= "ocaml_sa_ecdsa_p256_verify"',
          '= "ocaml_sa_ecdsa_p384_verify"',
          '= "ocaml_sa_x25519"',
          '= "sq_decode_dl"'))
      and "let _unix_anchor = Unix.getpid" in text)
check("churn loops 200 rounds exact",
      text.count("for i = 1 to 200 do") == 2
      and '"churn ok 12800"' in text
      and '"x25519-churn ok 25600"' in text)
check("loud status lines exact",
      all(s in want for s in (
          "tamper 4", "badkey 1", "shortnonce 1", "shortct 1",
          "ecdsa-shortpk 1 0", "ecdsa384-shortpk 1 0")))
check("build shape exact",
      '[os.path.join(HERE, "compile.sh"), src, "-o", exe],'
      in code
      and 'print("FAIL aes-gcm build")' in code)
check("run and exact comparison exact",
      "run = subprocess.run([exe], capture_output=True, "
      "text=True, timeout=60)" in code
      and "if run.returncode != 0 or got != WANT:" in code)
check("summary and exit exact",
      'print("aes-gcm: %d checks ok (128/256 vectors, '
      'statuses, churn, ecdsa p256/p384, x25519, decode_dl)"'
      in code
      and "sys.exit(main())" in code)
check("README scripts index lists this audit",
      "scripts/aes_gcm_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/aes_gcm_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
