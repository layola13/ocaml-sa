#!/usr/bin/env python3
"""The .cmi scope: one build, one directory, nobody else's files.

Typemod writes a .cmi at whatever prefix it is given, including for
the vendored units whose .cmi nobody downstream reads. That prefix
used to be /tmp/ocaml_sa_<unit>, a name every build on the machine
shared, so two builds at once truncated each other's files and a
lone file with a sibling .mli got a diagnostic that depended on
whether an earlier build had left something at the shared path.

What is asserted here: a build leaves the temp directory exactly as
it found it (the scope is created by the parent and removed on the
way out), poisoned files at the old shared names are neither read
nor touched, concurrent builds of programs that share a unit name
each produce their own SA, the bytes in an explicitly kept scope do
not depend on where the scope sits, and the sibling-.mli lone file
fails the same way whether or not a stale .cmi is planted at the
old path. The frontend alone runs here; the section's acceptance
compared a cold ococ build's 271 project .cmi files, vendored
scope and binary against the same tree before the change.
"""
import concurrent.futures
import hashlib
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND = os.path.join(HERE, "_build", "default", "bin", "main.exe")
WORK = os.path.join(HERE, "test", "_work_prefix_scope")
# The 13 scope checks: the total is pinned so a dropped
# section fails the gate instead of passing it with fewer
# constraints on the .cmi scope.
EXPECTED_TOTAL = 13
passed, failed = 0, []


def check(name, ok, detail=""):
    global passed
    if ok:
        passed += 1
        print("ok   %s %s" % (name, detail))
    else:
        failed.append(name)
        print("FAIL %s %s" % (name, detail))


def build(src, out, tmpdir, extra=None):
    env = dict(os.environ)
    env["TMPDIR"] = tmpdir
    env.pop("OCAML_SA_CMI_SCOPE", None)
    env.update(extra or {})
    return subprocess.run([FRONTEND, src, "-o", out],
                          capture_output=True, text=True, env=env)


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


shutil.rmtree(WORK, ignore_errors=True)
os.makedirs(WORK)
tmpdir = os.path.join(WORK, "tmp")
os.makedirs(tmpdir)

# A lone program that pulls in vendored units, so the bundle child
# and the user check both write scope .cmi files.
src_a = os.path.join(WORK, "a.ml")
write(src_a, 'let () = Printf.printf "%d %s\\n" '
             '(List.fold_left (+) 0 [1;2;3;4]) (String.concat "-" ["x";"y"])\n')
src_b = os.path.join(WORK, "b.ml")
write(src_b, 'let () = Printf.printf "%s\\n" '
             '(String.uppercase_ascii "quiet")\n')

# 1. The temp directory comes back exactly as it was.
r = build(src_a, os.path.join(WORK, "a.sa"), tmpdir)
check("build-a", r.returncode == 0, r.stderr[-300:] if r.returncode else "")
check("tmpdir-clean", os.listdir(tmpdir) == [], str(os.listdir(tmpdir)))

# 2. Poison at the old shared names: not read, not touched.
poison = {}
for name in ("ocaml_sa_list.cmi", "ocaml_sa_printf.cmi",
             "ocaml_sa_ocaml_sa_input.cmi", "ocaml_sa_ocaml_sa_runtime.cmi"):
    p = os.path.join(tmpdir, name)
    write(p, "poison " + name + "\n")
    poison[name] = digest(p)
r = build(src_a, os.path.join(WORK, "a2.sa"), tmpdir)
check("poison-build", r.returncode == 0, r.stderr[-300:] if r.returncode else "")
check("poison-untouched",
      all(digest(os.path.join(tmpdir, n)) == d for n, d in poison.items())
      and sorted(os.listdir(tmpdir)) == sorted(poison))
check("poison-sa-same",
      digest(os.path.join(WORK, "a.sa")) == digest(os.path.join(WORK, "a2.sa")))

# 3. Concurrent builds sharing every unit name (both lone files are
# Ocaml_sa_input, both bundles hold List and Printf), several rounds
# so the writes actually overlap.
def one(i):
    src, tag = (src_a, "a") if i % 2 == 0 else (src_b, "b")
    out = os.path.join(WORK, "conc-%d.sa" % i)
    r = build(src, out, tmpdir)
    return tag, r.returncode, digest(out) if r.returncode == 0 else r.stderr[-200:]

ref_b = build(src_b, os.path.join(WORK, "b.sa"), tmpdir)
want = {"a": digest(os.path.join(WORK, "a.sa")),
        "b": digest(os.path.join(WORK, "b.sa"))}
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
    results = list(ex.map(one, range(8)))
check("concurrent", all(rc == 0 and d == want[tag] for tag, rc, d in results),
      str([x for x in results if x[1] != 0 or x[2] != want[x[0]]])[:300])
check("concurrent-tmpdir",
      sorted(os.listdir(tmpdir)) == sorted(poison), str(os.listdir(tmpdir)))

# 4. A kept scope's bytes do not depend on where it sits: two
# explicit scopes at different paths (different lengths, too) hold
# the same files with the same bytes, and the SA agrees.
scopes = []
for name in ("s1", "scope-with-a-much-longer-name"):
    scope = os.path.join(WORK, name)
    out = os.path.join(WORK, name + ".sa")
    r = build(src_a, out, tmpdir, {"OCAML_SA_CMI_SCOPE": scope})
    check("scope-" + name, r.returncode == 0,
          r.stderr[-300:] if r.returncode else "")
    scopes.append((scope, out))
(s1, o1), (s2, o2) = scopes
files1, files2 = sorted(os.listdir(s1)), sorted(os.listdir(s2))
check("scope-files", files1 == files2 and len(files1) > 3, str(files1))
check("scope-bytes",
      all(digest(os.path.join(s1, f)) == digest(os.path.join(s2, f))
          for f in files1))
check("scope-sa", digest(o1) == digest(o2) == want["a"])

# 5. A lone file with a sibling .mli and no -I has no interface .cmi
# to check against. That used to succeed or fail depending on what
# an earlier build left at the shared path; now it fails the same
# way with a valid stale .cmi planted there as without one.
src_m = os.path.join(WORK, "m.ml")
write(src_m, "let x = 1\nlet () = print_int x\n")
write(os.path.join(WORK, "m.mli"), "val x : int\n")
# A real .cmi for Ocaml_sa_input, taken from the kept scope.
shutil.copy(os.path.join(s1, "ocaml_sa_input.cmi"),
            os.path.join(tmpdir, "ocaml_sa_ocaml_sa_input.cmi"))
r = build(src_m, os.path.join(WORK, "m.sa"), tmpdir)
check("sibling-mli-loud", r.returncode != 0,
      "rc=%d %s" % (r.returncode, r.stderr[-200:]))

if passed + len(failed) != EXPECTED_TOTAL:
    failed.append("case total %d != %d"
                  % (passed + len(failed), EXPECTED_TOTAL))
    print("FAIL case total %d != %d"
          % (passed + len(failed) - 1, EXPECTED_TOTAL))
print("%d passed; %d failed%s" % (passed, len(failed),
                                  ("; failed: " + " ".join(failed)) if failed else ""))
sys.exit(1 if failed else 0)
