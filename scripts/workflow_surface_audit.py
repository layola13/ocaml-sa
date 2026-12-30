#!/usr/bin/env python3
"""Audit: the three workflows' surface is the claimed one.

ci_audit_wiring_audit pins which audits ci.yml runs and
release_recipe_audit pins the duplicated BACKEND_SHA, but the
workflow surface itself was unpinned: ci triggers only on push
to main plus pull_request (branch pushes run no Actions at all,
the reason every branch-section report says CI is unverified),
ococ-release triggers only on ococ-*-sa-experimental* tags plus
workflow_dispatch and carries contents: write with a
non-cancelling concurrency group, and both run on ubuntu-24.04
with actions/checkout@v4 as their only action.  Widening a
trigger, widening the release permission, or drifting one
runner would otherwise surface only in a real Actions run.

The wasm v2 probe workflow landed 2026-12-30 as a third
workflow and this audit kept pinning exactly two, so it sat red
on the branch (ci never runs there) while five probe rounds
shipped readings off an unpinned surface: its trigger tag,
read-only permission, non-cancelling concurrency, action set
and the pinned backend/ococ heads are now pinned too, so a
probe round can never silently run a different backend than
the readings claim, and the probe can never gain write access
or a branch trigger unnoticed.

Pinned, 2026-12-28, probe added 2026-12-30:
- exactly three tracked workflows, name: matching the filename;
- ci's trigger block is exactly push branches [main] plus
  pull_request; the release trigger is exactly the experimental
  tag pattern plus workflow_dispatch, no branch push; the probe
  trigger is exactly ococ-wasm-v2-probe-* tags plus
  workflow_dispatch, no branch push;
- all runs-on ubuntu-24.04; ci/release only action is
  actions/checkout@v4, the probe's are checkout, setup-node and
  upload-artifact (all v4); timeouts 60 (ci), 120 (release and
  probe);
- ci has no permissions block and no contents: write; the
  release permissions block is exactly contents: write; the
  probe permissions block is exactly contents: read and its
  text carries no contents: write anywhere;
- the release concurrency group is ococ-release and the probe
  group ococ-wasm-v2-probe, both cancel-in-progress: false, so
  a second tag push queues instead of killing an asset upload
  or a measurement round mid-flight;
- the probe env pins BACKEND_SHA and OCOC_SHA as full 40-hex
  heads, never a branch name or short sha;
- README's scripts index lists this audit; ci.yml runs it.

Body invariants added 2026-12-30 (ci/release silent-success
audit): the surface pins above say when a workflow runs and
with what permission, but nothing pinned whether a failing
step can be swallowed inside the body.  ci had no
continue-on-error, no shell: override (so GitHub's default
bash -eo pipefail is what makes a red audit or gate step fail
the job), no || true, no if:, and no secrets reference, yet
none of that was pinned; and ci only printed ocamlc -version
without asserting 4.14.1, unlike release and the probe, so a
runner-image OCaml bump would have silently re-based the
differential gate's stock reference.  Now pinned:
- neither ci nor release carries continue-on-error, a shell:
  override, or set +e;
- ci's step names are exactly the five claimed, ending in the
  full differential gate running ./test/run_tests.sh, with no
  || true, no if:, no secrets, and exactly one
  test "$(ocamlc -version)" = "4.14.1" assertion;
- release's step names are exactly the eleven claimed, nine
  steps open with set -euo pipefail and the compile step with
  set -uo pipefail (it captures rc itself), the only if: is
  always() on the final summary step, the only secret is
  GITHUB_TOKEN, exit codes are exactly 1, 1, 2, the 4.14.1
  assertion appears once, and the nine || true lines are
  exactly the informational ones inventoried below (diff
  display, time/separate/fn-warning greps, file display,
  optional readings cats) -- a new || true anywhere else goes
  red until a human reviews what failure it swallows.

Run: python3 scripts/workflow_surface_audit.py
"""
import os
import re
import subprocess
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


def block(text, key):
    """Non-comment lines of a top-level key's block, stripped."""
    lines = text.splitlines()
    out = []
    inside = False
    for line in lines:
        if re.match(r"^%s:\s*$" % re.escape(key), line):
            inside = True
            continue
        if inside:
            if line and not line[0].isspace():
                break
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                out.append(stripped)
    return out


readme = read("README.md")
ci = read(".github/workflows/ci.yml")
rel = read(".github/workflows/ococ-release.yml")
probe = read(".github/workflows/ococ-wasm-v2-probe.yml")

out = subprocess.run(["git", "ls-files", ".github/workflows"],
                     cwd=ROOT, capture_output=True, text=True,
                     timeout=30)
tracked = sorted(out.stdout.splitlines())
check("exactly three tracked workflows",
      tracked == [".github/workflows/ci.yml",
                  ".github/workflows/ococ-release.yml",
                  ".github/workflows/ococ-wasm-v2-probe.yml"],
      str(tracked))
check("workflow names match filenames",
      re.search(r"^name: ci$", ci, re.M) is not None
      and re.search(r"^name: ococ-release$", rel, re.M)
      is not None
      and re.search(r"^name: ococ-wasm-v2-probe$", probe, re.M)
      is not None)

check("ci triggers exactly push main + pull_request",
      block(ci, "on") == ["push:", "branches: [main]",
                          "pull_request:"],
      repr(block(ci, "on")))
rel_on = block(rel, "on")
check("release triggers exactly experimental tags + dispatch",
      rel_on[:3] == ["push:",
                     'tags: ["ococ-*-sa-experimental*"]',
                     "workflow_dispatch:"]
      and not any("branches" in line for line in rel_on),
      repr(rel_on))

probe_on = block(probe, "on")
check("probe triggers exactly probe tags + dispatch",
      probe_on[:3] == ["push:",
                       'tags: ["ococ-wasm-v2-probe-*"]',
                       "workflow_dispatch:"]
      and not any("branches" in line for line in probe_on),
      repr(probe_on))

for label, text, timeout, actions in (
        ("ci", ci, "60", ["actions/checkout@v4"]),
        ("ococ-release", rel, "120", ["actions/checkout@v4"]),
        ("ococ-wasm-v2-probe", probe, "120",
         ["actions/checkout@v4", "actions/setup-node@v4",
          "actions/upload-artifact@v4"])):
    check("%s runs-on ubuntu-24.04 exactly once" % label,
          re.findall(r"runs-on: (\S+)", text)
          == ["ubuntu-24.04"],
          str(re.findall(r"runs-on: (\S+)", text)))
    check("%s actions exactly %s" % (label, ", ".join(actions)),
          re.findall(r"uses: (\S+)", text) == actions,
          str(re.findall(r"uses: (\S+)", text)))
    check("%s timeout-minutes %s" % (label, timeout),
          re.findall(r"timeout-minutes: (\S+)", text)
          == [timeout],
          str(re.findall(r"timeout-minutes: (\S+)", text)))

ci_code = "\n".join(line for line in ci.splitlines()
                    if not line.strip().startswith("#"))
check("ci has no permissions block and no contents: write",
      block(ci, "permissions") == []
      and "contents: write" not in ci_code)
check("release permissions exactly contents: write",
      block(rel, "permissions") == ["contents: write"],
      repr(block(rel, "permissions")))
check("release concurrency queues, never cancels",
      block(rel, "concurrency")
      == ["group: ococ-release", "cancel-in-progress: false"],
      repr(block(rel, "concurrency")))

probe_code = "\n".join(line for line in probe.splitlines()
                       if not line.strip().startswith("#"))
check("probe permissions exactly contents: read, no write",
      block(probe, "permissions") == ["contents: read"]
      and "contents: write" not in probe_code,
      repr(block(probe, "permissions")))
check("probe concurrency queues, never cancels",
      block(probe, "concurrency")
      == ["group: ococ-wasm-v2-probe",
          "cancel-in-progress: false"],
      repr(block(probe, "concurrency")))
for var in ("BACKEND_SHA", "OCOC_SHA"):
    vals = re.findall(r"^\s+%s: (\S+)$" % var, probe, re.M)
    check("probe %s pinned full 40-hex exactly once" % var,
          len(vals) == 1
          and re.fullmatch(r"[0-9a-f]{40}", vals[0]) is not None,
          str(vals))

rel_code = "\n".join(line for line in rel.splitlines()
                     if not line.strip().startswith("#"))
for label, code in (("ci", ci_code), ("ococ-release", rel_code)):
    check("%s body cannot swallow a step failure" % label,
          "continue-on-error" not in code
          and not re.search(r"^\s+shell:", code, re.M)
          and "set +e" not in code)

ci_steps = re.findall(r"^\s+- name: (.+)$", ci, re.M)
check("ci steps exactly the five claimed, gate last",
      ci_steps == ["Static audits",
                   "Install OCaml 4.14.1 and dune",
                   "Build the pinned bear backend",
                   "Build ocaml-sa",
                   "Full differential gate"]
      and "run: ./test/run_tests.sh" in ci,
      repr(ci_steps))
check("ci body has no || true, no if:, no secrets",
      "|| true" not in ci_code
      and not re.search(r"^\s+if:", ci_code, re.M)
      and "secrets." not in ci_code)
check("ci asserts stock OCaml is exactly 4.14.1 once",
      ci_code.count('test "$(ocamlc -version)" = "4.14.1"') == 1)

rel_steps = re.findall(r"^\s+- name: (.+)$", rel, re.M)
check("release steps exactly the eleven claimed",
      rel_steps == ["机器读数（不猜 runner 规格）",
                    "装 OCaml 4.14.1、dune 和打包工具",
                    "编钉死的 bear 后端",
                    "编 ocaml-sa",
                    "拉 ococ 0.1.24（ff080bf 钉死）并摆成项目目录",
                    "全量编译（默认 FN_LIMIT 先试，确切撞拆分拒绝才用 4900 重编）",
                    "冒烟（help 和 version；serve 不在 CI 里验，理由见 release 说明）",
                    "strip、xz -9、SHA256",
                    "写 release 说明（读数现填，已知问题写实）",
                    "用 GITHUB_TOKEN 发 release asset",
                    "读数进 step summary"],
      repr(rel_steps))
check("release set lines: nine -euo, compile step -uo",
      len(re.findall(r"^\s+set -euo pipefail$", rel, re.M)) == 9
      and len(re.findall(r"^\s+set -uo pipefail$", rel, re.M)) == 1)
check("release only if: is always() on the summary step",
      re.findall(r"^\s+if: (.+)$", rel, re.M) == ["always()"]
      and rel_steps[-1] == "读数进 step summary")
check("release only secret is GITHUB_TOKEN, once",
      re.findall(r"secrets\.([A-Z_]+)", rel_code)
      == ["GITHUB_TOKEN"])
check("release exit codes exactly 1, 1, 2",
      sorted(re.findall(r"\bexit ([0-9]+)\b", rel_code))
      == ["1", "1", "2"],
      str(re.findall(r"\bexit ([0-9]+)\b", rel_code)))
check("release asserts stock OCaml is exactly 4.14.1 once",
      rel_code.count('test "$(ocamlc -version)" = "4.14.1"') == 1)
check("release || true lines exactly the nine informational",
      [line.strip() for line in rel_code.splitlines()
       if "|| true" in line]
      == ['diff bin/main.ml "$B/src/main.ml" || true',
          'grep -E "Maximum resident|Elapsed" "$B/$log.time" || true',
          'grep "ocaml-sa: separate:" "$B/$FINAL.log"'
          ' > "$B/separate-line.txt" || true',
          'grep "fn-size-guard" "$B/$FINAL.log"'
          ' > "$B/fn-warnings.txt" || true',
          'file "$B/opencode" || true',
          'WARNINGS=$(cat "$B/fn-warnings.txt" 2>/dev/null || true)',
          'SEPARATE=$(cat "$B/separate-line.txt" 2>/dev/null || true)',
          'cat "$B/separate-line.txt" 2>/dev/null || true',
          'cat "$B/fn-warnings.txt" 2>/dev/null || true'],
      repr([line.strip() for line in rel_code.splitlines()
            if "|| true" in line]))

check("README scripts index lists this audit",
      "scripts/workflow_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/workflow_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
