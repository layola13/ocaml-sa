#!/usr/bin/env python3
"""Audit: frontend_cache's key and hot-cutoff surface, line by line.

scripts/frontend_cache.py (472 lines) is the whole-program
frontend cache and the separate project's hot cutoff.
frontend_cache_audit tests key behaviour and the env/cache knob
audits pin ENV_KEYS membership, but red probe 2026-12-31 showed
the stamp digest truncation widened 16 to 8, the unit-lines
budget default cut 60000 to 6000, and the .cmi override order
reversed (.ml before .mli) all leave frontend_cache_audit and
python_source_surface green -- a hot build would silently miss
or serve a stale interface digest with no audit red.

Pinned, 2026-12-31:
- docstring load-bearing claims (key coverage, loud digests,
  exit 0 hit / 3 miss with .pending);
- digest_file/hash_tree shapes and chunk size;
- frontend stat identity (dev/ino/size/mtime_ns) and env keying;
- digests loud refusal (exit 2, non-object refusal), cmi-stamp,
  src/input keying, .mli-then-.ml override order;
- include .cmi, vendored/env/cwd tree hashing;
- check: .pending write, NO_CACHE miss, stored/out guards,
  stamp tail (backend identity, budget defaults 60000/800,
  constprop, saenv, linker choice, mode spellings, stamp
  digest truncated to 16), manifest cached rewrite with a
  present-but-corrupt or wrong-shape manifest missing (exit 3)
  instead of a silent hit, exit 0;
- main argument shape, no-command exit 2, cache hit/miss
  placement with .idx riding along, unlink-before-run hazard;
- mode/path/digests-shape refusals (2026-12-31 red probe:
  --check without --stamp/--backend and wrap without
  --cache-dir died in TypeError tracebacks, a nonexistent
  --include was silently skipped so its .cmi fell out of the
  key, wrong-shape digests inners tracebacked unnamed, a
  missing command/input tracebacked): refuse() exit 2 naming
  the argument, mode sets unmixed, --here/--include existing
  directories, --input present and non-empty, digests stamp
  string, src/cmi string-to-string, no unknown digests keys,
  command stat and run failures named (127 when uncached);
- output-shape refusals (2026-12-31 red probe: a wrapped
  command exiting 0 without writing --out reported success
  with no .sa on disk, --out naming an --input or the
  --digests file was unlinked before the run and still exited
  0, and an unwritable KEYFILE.pending tracebacked): --out
  and wrap-mode --out.idx refuse same-file inputs/digests by
  name before unlinking, rc0-without-out refuses in both the
  cached and NO_CACHE paths, pending-key write failure is a
  named exit 2, an unreadable stored key misses (exit 3);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/frontend_cache_surface_audit.py
"""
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


src = read("scripts/frontend_cache.py")
lines = src.splitlines()


def has(text):
    return text in src


def line_is(text):
    return text in lines


check("shebang and imports exact",
      lines[0] == "#!/usr/bin/env python3"
      and "import argparse\nimport hashlib\nimport json\n"
          "import os\nimport shutil\nimport subprocess\n"
          "import sys\nimport time\n" in src
      and has("import version_stamp"))
check("docstring key-coverage claim pinned",
      has("Anything it reads that is not in the key would be a "
          "stale hit")
      and has("Exit 0 is a hit, 3 is a miss with the key left in")
      and has("KEYFILE.pending for the caller to promote"))
check("digest_file chunk and path keying exact",
      has('for chunk in iter(lambda: f.read(1 << 16), b""):')
      and has("h.update(path.encode())"))
check("hash_tree sorted suffix walk exact",
      has("for dirpath, _, names in os.walk(root):")
      and has("for f in sorted(names):")
      and has("if f.endswith(suffixes):"))
check("frontend stat identity exact",
      has('h.update(("%s:%d:%d:%d:%d %s" % (\n'
          "        cmd[0], st.st_dev, st.st_ino, st.st_size, "
          "st.st_mtime_ns,"))
check("env keys keyed by name and value",
      has('h.update(("%s=%s" % (k, os.environ.get(k, "")))'
          ".encode())")
      and has('ENV_KEYS = ["OCAML_SA_DCE", "OCAML_SA_NO_DCE", '
              '"OCAML_SA_NO_DCE_CACHE", "OCAML_SA_FN_LIMIT", '
              '"OCAML_SA_EXITS",'))
check("digests loud refusal exact",
      src.count("raise SystemExit(2)") == 1
      and has('def refuse(msg):\n'
              '    sys.stderr.write("ocaml-sa: frontend cache: '
              '%s\\n" % msg)\n    raise SystemExit(2)')
      and has('refuse("cannot read digests %s: %s" '
              '% (a.digests, e))')
      and has("if not isinstance(digests, dict):")
      and has('refuse("digests %s is not a JSON object" '
              '% a.digests)'))
check("digests inner shape refusal exact",
      has('unknown = sorted(set(digests) - {"src", "cmi", '
          '"stamp", "lib"})')
      and has('refuse("digests %s: unknown keys %s"')
      and has('for field in ("stamp", "lib"):')
      and has('refuse("digests %s: %s is not a string"')
      and has('h.update(("lib-cmi " + digests["lib"]).encode())')
      and has('for field in ("src", "cmi"):')
      and has("isinstance(k, str) and isinstance(d, str)")
      and has('refuse("digests %s: %s is not a string-to-string "'))
check("key path existence refusal exact",
      has("if not os.path.isdir(a.here):")
      and has('refuse("--here %s is not a directory" % a.here)')
      and has('refuse("--include %s is not a directory" % d)')
      and has("if not a.input:")
      and has('refuse("no --input files")')
      and has("if not os.path.isfile(f):")
      and has('refuse("--input %s is not a file" % f)')
      and "if os.path.isdir(d):" not in src)
check("command stat and run refusal exact",
      has("except OSError as e:\n"
          '        refuse("command %s: %s" '
          '% (cmd[0], e.strerror or e))')
      and has("except FileNotFoundError:")
      and has('"ocaml-sa: frontend cache: command not found: '
              '%s\\n"')
      and has("return 127"))
check("mode argument set refusal exact",
      has("if a.cache_dir:\n"
          '            refuse("--cache-dir with --check: pick '
          'one mode")')
      and has("if not a.stamp or not a.backend:\n"
          '            refuse("--check needs --stamp and '
          '--backend")')
      and has("elif a.stamp or a.backend:\n"
          '        refuse("--stamp/--backend need --check")')
      and has("if not a.cache_dir:\n"
          '        refuse("wrap mode needs --cache-dir")'))
check("cmi stamp and src keying exact",
      has('h.update(("cmi-stamp " + digests["stamp"]).encode())')
      and has('h.update(("src " + name + " " + src[name])'
              ".encode())")
      and has("for name in sorted(src):"))
check("input digest-or-hash fallback exact",
      has("d = src.get(os.path.basename(f))")
      and has('h.update((f + " " + d).encode())')
      and has("digest_file(h, f)"))
check("cmi override order mli then ml exact",
      line_is('    for suffix in (".mli", ".ml"):')
      and has("cmi_by_base[os.path.splitext("
              "os.path.basename(name))[0]] = d")
      and has("known = cmi_by_base.get(f[:-4])"))
check("vendored and env/cwd tree hashing exact",
      has('for sub in ("stdlib", "libraries"):')
      and has('hash_tree(h, os.path.join(a.here, sub), '
              '(".ml", ".mli"))')
      and has('("OCAML_SA_LIBRARY_CMI", (".cmi",))')
      and has('h.update(("env-tree " + env + " ").encode())')
      and has('h.update(("cwd-tree " + sub + " ").encode())')
      and has('h.update(b"cwd-tree library-cmi ")'))
check("check pending and miss guards exact",
      has('with open(a.check + ".pending", "w") as f:')
      and has('refuse("cannot write pending key %s: %s"')
      and has('if os.environ.get("OCAML_SA_NO_CACHE") '
              'not in (None, "", "0"):\n        return 3')
      and has("if stored != key or not os.path.exists(a.out):"
              "\n        return 3"))
check("stamp tail budget defaults exact",
      has('os.environ.get("OCAML_SA_UNIT_LINES", "60000")')
      and has('os.environ.get("OCAML_SA_UNIT_FUNCS", "800")')
      and has('os.environ.get("SA_NO_CONSTPROP", "")'))
check("stamp tail linker and saenv exact",
      has('linker = (os.environ.get("OCAML_SA_LD")\n'
          '                  or shutil.which("ld.lld") or "ld")')
      and has('if k.startswith("SA_"))).encode()).hexdigest()'))
check("stamp digest truncation and mode spellings exact",
      has(").hexdigest()[:16]")
      and has('"legacy-strip" if os.environ.get('
              '"OCAML_SA_LEGACY_STRIP")')
      and has('else "object+direct-o"')
      and has('if os.environ.get("OCAML_SA_DIRECT_O", "1")')
      and has('not in ("", "0") else "object", stamp_digest)'))
check("stamp endswith and OSError miss exact",
      has('if not stamp.endswith(" " + tail):\n        return 3')
      and has("except OSError:\n        return 3"))
check("corrupt or wrong-shape manifest misses, never silent hit",
      has("if (not isinstance(doc, dict)")
      and has('or not isinstance(doc.get("chunks", []), list)')
      and has("or not all(isinstance(ch, dict)")
      and has("except (ValueError, OSError):\n            return 3")
      and "except (ValueError, OSError):\n            pass" not in src)
check("manifest cached rewrite exact",
      has('ch["cached"] = True')
      and has('doc["split_s"] = 0.0')
      and has('doc["ld_s"] = 0.0')
      and has('doc["total_s"] = round(time.time() - t0, 3)'))
check("main argument shape exact",
      has('ap.add_argument("--here", required=True)')
      and has('ap.add_argument("--out", required=True)')
      and has('ap.add_argument("--include", action="append", '
              'default=[])')
      and has('ap.add_argument("cmd", nargs=argparse.REMAINDER)')
      and has('cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" '
              'else a.cmd'))
check("no-command and no-cache passthrough exact",
      has('sys.stderr.write("ocaml-sa: frontend cache: '
          'no command\\n")\n        return 2')
      and has("rc = run_cmd(cmd)")
      and src.count("subprocess.run(cmd)") == 1)
check("cache hit idx rides along exact",
      has('cached = os.path.join(a.cache_dir, key + ".sa")')
      and has('if os.path.exists(cached + ".idx"):')
      and has('place(cached + ".idx", a.out + ".idx")')
      and has('elif os.path.exists(a.out + ".idx"):'))
check("unlink before run and store on success exact",
      has('for p in (a.out, a.out + ".idx"):')
      and has("rc = run_cmd(cmd)")
      and has("place(a.out, cached)"))
check("output shape refusal exact",
      has("def same_file(p, q):")
      and has("os.path.realpath(p) == os.path.realpath(q)")
      and has("return os.path.samefile(p, q)")
      and has('outputs = [a.out] if a.check else [a.out, a.out + ".idx"]')
      and has('refuse("--out %s is the same file as %s; refusing "')
      and src.count('refuse("command exited 0 but wrote no --out %s"'
                  " % a.out)") == 2
      and has("if not same_file(cached, a.out):"))
check("entry point exact",
      line_is('if __name__ == "__main__":')
      and line_is("    sys.exit(main())"))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/frontend_cache_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/frontend_cache_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
