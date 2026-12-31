#!/usr/bin/env python3
"""Audit: project_cmi's cache key, order walk and ocamlc shape exact.

scripts/project_cmi.py builds stock .cmi files for a project:
ocamldep -modules graph (cached per file on source digests),
ocamldep_order reproducing -sort's link order sweep for sweep,
a content cache keyed on source plus dependency .cmi digests
(early cutoff), and ocamlc -stop-after typing -no-keep-locs.
jobs_default pinned only the jobs default.  Red probe
2026-12-31: dropping -stop-after typing, flipping
-no-keep-locs, removing the leftover reversal in
ocamldep_order, dropping dependency digests from key_for and
making cache_hit skip the on-disk .cmi digest all left
scripts_catalog 1161/1161, python_source_surface and
env_knob green (only raising the jobs cap to 64 was caught,
by jobs_default).  Each is silent: located .cmi bytes move on
body edits and downstream CRCs go inconsistent, a wrong sweep
order is a different link/init order, a key without dependency
digests serves stale interfaces, and an unverified cache hit
trusts a corrupted .cmi on disk.

Pinned, 2026-12-31:
- shebang, imports exact, die stderr prefix plus exit 1;
- digest_file sha256 in 64KiB chunks, module_of capitalisation;
- ocamldep_order: duplicate module/kind returns None, mli waits
  mli-else-ml, ml waits both plus own mli, sweep with leftover
  reversal, no-progress returns None;
- main arguments exact (dir, --build required, include/unix-inc/
  jobs/mls/deps/digests/stats/graph-only/no-cache), jobs cap 4,
  env defaults OCAML_SA_JOBS/TIMING/NO_CACHE, jobs knob
  misspelling loud exit 2 naming the knob and negative jobs
  refused at parse (0 stays auto);
- graph cache: flags_key, per-file digest reuse, .cmi-graph.json,
  corrupt cache falls back empty, stock_sort relay shape;
- dep sharding thresholds (jobs>1, >=16 files, >=262144 bytes,
  size-balanced, +8192 load), missing-module die;
- stamp: compiler version, ocamlc path/size/mtime, unix_inc,
  library .cmi combined digest, -no-keep-locs in stamp;
- key_for: stamp plus source digest plus sorted dependency
  name/digest pairs; cache_hit verifies on-disk .cmi digest;
- .cmi-cache.json wrong shape (non-object top level, non-object
  entries) self-heals empty like corrupt JSON, instead of
  crashing in cache_hit or dict(cache) with a traceback
  (red probe 2026-12-31: list/str/int/null top level and
  string/list entries all rc1 AttributeError/TypeError);
- outputs never overwrite inputs or each other, and the graph
  cache validates element shapes (red probe 2026-12-31:
  --mls-out naming a source file compiled then overwrote the
  source, rc0; two outputs on one path let the later write
  replace the earlier; a cached modules list [123, lowercase]
  dropped the dependency then crashed sorted() with a
  TypeError, and a duplicated cached sorted entry passed set
  equality): output paths refuse by name at exit 2 before
  ocamldep (realpath plus samefile, symlink/hardlink included),
  module_list_ok gates cached module lists element by element
  with a bad list self-healing as a cache miss, and the cached
  order needs exact length plus string elements;
- build_one: ocamlc -c -no-keep-locs, mli -o .cmi, ml
  -stop-after typing -o .cmo, failure returns message;
- scheduler: ready heap largest-first, inline hits, error drain
  submits nothing new, .cmi-cache.json written sorted;
- graph-only writes outputs and returns before ocamlc phase;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/project_cmi_surface_audit.py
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


def code_lines(text):
    return [l.strip() for l in text.splitlines()
            if l.strip() and not l.strip().startswith("#")]


src = read("scripts/project_cmi.py")
lines = src.splitlines()
code = code_lines(src)

check("project_cmi shebang exact",
      lines[0] == "#!/usr/bin/env python3")
check("imports exact",
      [l for l in code if l.startswith("import ")]
      == ["import argparse", "import concurrent.futures",
          "import hashlib", "import heapq", "import json",
          "import os", "import shutil", "import subprocess",
          "import sys", "import time"])
check("die is stderr prefix plus exit 1",
      'sys.stderr.write("ocaml-sa: cmi: %s\\n" % msg)' in code)
check("digest_file sha256 64KiB chunks, module_of capitalises",
      "h = hashlib.sha256()" in code
      and "for chunk in iter(lambda: f.read(1 << 16), b\"\"):" in code
      and "return base[:1].upper() + base[1:]" in code)
check("ocamldep_order duplicate module/kind returns None",
      "key = (module_of(f), f.endswith(\".mli\"))" in code
      and code.count("return None") == 3)
check("ocamldep_order edges: mli waits mli-else-ml, ml both+own",
      "t = by.get((m, True)) or by.get((m, False))" in code
      and "for mli in (True, False):" in code
      and "own = by.get((module_of(f), True))" in code)
check("ocamldep_order sweep reverses leftover, no progress None",
      "remaining = leftover[::-1]" in code
      and "if len(leftover) == len(remaining):" in code
      and "if deps[f] <= done:" in code)
check("main argument list exact",
      [l for l in code if l.startswith("ap.add_argument")]
      == ['ap.add_argument("dir")',
          'ap.add_argument("--build", required=True)',
          'ap.add_argument("--include", action="append", default=[])',
          'ap.add_argument("--unix-inc", default="")',
          'ap.add_argument("--jobs", type=int,',
          'ap.add_argument("--mls-out")',
          'ap.add_argument("--deps-out")',
          'ap.add_argument("--digests-out")',
          'ap.add_argument("--digests-tsv-out")',
          'ap.add_argument("--stats", action="store_true",',
          'ap.add_argument("--graph-only", action="store_true",',
          'ap.add_argument("--no-cache", action="store_true",'])
check("env defaults and jobs cap 4 exact",
      'default=env_count("OCAML_SA_JOBS", 0) or None)'
      in code
      and 'default=os.environ.get("OCAML_SA_TIMING") not in (None, "", "0"))'
      in code
      and 'default=os.environ.get("OCAML_SA_NO_CACHE") not in (None, "", "0"))'
      in code
      and "jobs = a.jobs or min(4, os.cpu_count() or 1)" in code)
check("jobs knob misspelling loud exit 2 naming knob",
      "def env_count(name, default):" in code
      and 'sys.stderr.write("ocaml-sa: cmi: %s is not a count: %r\\n"'
      in code
      and "sys.exit(2)" in code)
check("negative jobs refused at parse, 0 stays auto",
      "if a.jobs is not None and a.jobs < 0:" in code
      and 'ap.error("--jobs / OCAML_SA_JOBS must not be negative, "'
      in code)
check("graph cache keyed on flags and per-file digests",
      "flags_key = json.dumps([unix_inc, inc_flags])" in code
      and 'graph_path = os.path.join(build, ".cmi-graph.json")' in code
      and 'if g.get("flags") == flags_key:' in code
      and "except (ValueError, OSError, AttributeError):" in code)
check("stock_sort relays stdout+stderr with ocamldep exit code",
      '+ ["-sort"] + rel,' in code
      and "sys.stderr.write(r.stdout + r.stderr)" in code
      and "sys.exit(r.returncode)" in code)
check("dep sharding thresholds and balance exact",
      "if jobs > 1 and len(need) >= 16 and sum(sizes.values()) >= 262144:"
      in code
      and "loads[i] += sizes[f] + 8192" in code
      and 'die("ocamldep -modules said nothing about %s"' in code)
check("stamp carries compiler, binary size/mtime, lib digest, locs",
      'ver = subprocess.run(["ocamlc", "-version"], capture_output=True,'
      in code
      and 'stamp = "%s %s %d %d %s %s -no-keep-locs" % (' in code
      and "lib_digest.update(digest_file(os.path.join(d, f)).encode())"
      in code)
check("key_for is stamp plus source plus sorted dep digests",
      "h.update(stamp.encode())" in code
      and "h.update(src_digest[os.path.basename(f)].encode())" in code
      and "for d in sorted(deps[f]):" in code
      and "h.update(digests[d].encode())" in code)
check("cache_hit verifies on-disk cmi digest, honours no-cache",
      "if (not a.no_cache and entry and entry.get(\"key\") == key"
      in code
      and "and digest_file(cmi) == entry.get(\"cmi\")):" in code)
check("cmi cache wrong shape self-heals empty at load",
      "loaded = json.load(open(cache_path))" in code
      and "cache = ({f: entry for f, entry in loaded.items()" in code
      and "if isinstance(entry, dict)}" in code
      and "if isinstance(loaded, dict) else {})" in code
      and code.index("loaded = json.load(open(cache_path))")
      < code.index("entry = cache.get(f)"))
check("outputs refuse source/duplicate paths before ocamldep",
      'for name, path in (("--mls-out", a.mls_out),' in code
      and 'ap.error("%s %s is the source file %s; refusing "' in code
      and 'ap.error("%s and %s name the same file %s; the "' in code
      and "and os.path.samefile(path, src)):" in code
      and code.index('for name, path in (("--mls-out", a.mls_out),')
      < code.index('graph_path = os.path.join(build, ".cmi-graph.json")'))
check("graph cache module lists and sorted shape validated",
      "def module_list_ok(mods):" in code
      and "return (isinstance(mods, list)" in code
      and 'and "A" <= m[0] <= "Z"' in code
      and "and module_list_ok(" in code
      and 'and len(g["sorted"]) == len(rel)' in code
      and "and all(isinstance(f, str)" in code)
check("build_one ocamlc shape: no-keep-locs, stop-after typing",
      'cmd = ["ocamlc", "-c", "-no-keep-locs"] + unix_inc + ["-I", build] + inc_flags'
      in code
      and 'cmd += ["-stop-after", "typing",' in code
      and 'cmd += ["-o", os.path.join(build, base + ".cmi")]' in code)
check("graph-only returns before ocamlc phase",
      'write_outputs({}, {"compiled": 0, "cached": 0, "cpu": 0.0})'
      in code
      and code.index('write_outputs({}, {"compiled": 0, "cached": 0, "cpu": 0.0})')
      < code.index('cache_path = os.path.join(build, ".cmi-cache.json")'))
check("scheduler ready heap largest-first, cache written sorted",
      "ready = [(-sizes[f], f) for f in sorted_files if remaining[f] == 0]"
      in code
      and "heapq.heapify(ready)" in code
      and 'json.dump(new_cache, open(cache_path, "w"), indent=0, sort_keys=True)'
      in code)
check("entry is plain main() call",
      code[-2:] == ['if __name__ == "__main__":', "main()"])
check("README scripts index lists this audit",
      "scripts/project_cmi_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/project_cmi_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
