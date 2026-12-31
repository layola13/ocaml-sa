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
- all runs-on ubuntu-24.04; release's only action is
  actions/checkout@v4, ci's are checkout and setup-node (the
  wasm-ci node tests, wired 2026-12-31), the probe's are
  checkout, setup-node and upload-artifact (all v4); timeouts
  60 (ci), 120 (release and probe);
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

Probe body invariants added 2026-12-30 (same audit, probe
round): the probe's three rc-capturing steps run set -uo
without -e, so their bare test -s and grep -q assertions were
dead checks -- a missing ococ.sa/wasm/glue or a guest that
never printed its version string could not fail the step,
whose exit code came from the trailing cat.  They now carry
their own exit, and the summary step opens with an explicit
set -euo pipefail instead of relying on the runner default.
The artifact upload used if-no-files-found: warn, so the
readings evidence could vanish entirely on a green job; it is
now error.  Pinned: the ten step names (the tenth is the Chrome
BROWSER_OK gate added 2026-12-31, browser-ci-chrome-gate), no
continue-on-error/shell/secrets, six -euo plus four -uo set
lines and the single test_wasm set +e/-e pair, if: always()
exactly twice (summary and upload), the 4.14.1 assertion once,
TEST_WASM_RC recorded on both branches (the suite is
accounted, never gating; readings-account warns on nonzero),
no dead test/grep assertion in the -uo steps, upload
if-no-files-found: error with 14-day retention, the exit-code
inventory, and the eighteen || true lines exactly (test_wasm
build, time greps, file listing, result/stream/release greps
into readings.env -- a missing result line is caught by
readings-account in the summary step, which exits red when
the readings shape is complete).

Artifact/readings shape added 2026-12-31: release readings.env
produced keys pinned exactly with the notes step's consumed
set checked against them, asset+sha256 in both upload
branches with the xz round-trip, smoke version against
OCOC_TAG, and ci's backend clone-dir short form.  The same
round found this audit red on the branch: the probe evidence
greps were anchored in 452a208 without updating the
seventeen-line inventory above, so the pin failed on the very
drift it exists to catch -- inventory updated to the anchored
forms.

Env/artifact shape added 2026-12-31 (same audit, next round):
only the probe env pins were pinned, so ci/release could gain
or lose env keys unnoticed, the release ASSET name embeds the
ococ version and short sha with nothing checking them against
OCOC_TAG/OCOC_SHA (a bumped pin with a stale asset name would
ship a mislabelled binary), the dispatch default tag and the
release TITLE carry the same version unchecked, no workflow
pinned that checkout takes no with: override (a ref: would
silently build a different frontend than the tag claims), the
probe setup-node version could drift from the claimed Node 24,
its artifact path list was unpinned, and the release
--prerelease/--clobber/--target flags were unpinned.  Red
probe: ASSET short sha and node-version mutated in the working
tree, audit stayed 50/50 green.  Now pinned exactly.

Job/step structural shape added 2026-12-31 (next round): the
pins above cover triggers, env and named steps, but the
execution shape around them was unpinned -- a top-level
defaults block, a second job, a job-level strategy/matrix/
container/services/needs/if/env, a step working-directory,
an extra unnamed step, a dispatch input gaining a type or
options, or the release publish step gaining a step-env key
would all change what actually runs while every named-step
pin stayed green.  Red probe: working-directory added to a
ci step, a job-level env added to the probe, and a type:
added to the release dispatch input, audit stayed 60/60
green.  Now pinned: top-level keys exactly, the single job
id and its key list exactly, unnamed steps exactly, step-key
inventory exactly, no working-directory anywhere, the
release dispatch input block and publish step-env keys
exactly, the probe dispatch bare with no inputs, and the
probe with: blocks' keys in order.

Fetch/expression shape added 2026-12-31 (next round): the
pins above say when a workflow runs and what steps it has,
but not where its code and tools come from -- a clone URL
pointing at another owner's fork, an extra apt package, a
new ${{ }} expression interpolating an unreviewed context
into a run block, a curl|sh fetch, or a GITHUB_ENV write
persisting a variable into later steps would all run while
every structural pin stayed green.  Red probe: ci clone
owner swapped, curl added to ci's apt list, and a
github.actor expression added to a probe run block, audit
stayed 79/79 green.  Now pinned exactly per workflow: the
expression inventory, clone lines (URL, blob filter, target
dir) and checkout pins with their HEAD assertions, the
apt-get update/install package lists, no curl/wget/npm/pip/
opam/gem/yarn/pnpm command at line start, GITHUB_STEP_SUMMARY
write counts with no GITHUB_ENV/OUTPUT/PATH anywhere, and
the B build-dir assignment form and count.

Shell shape added 2026-12-31 (next round): the pins above
cover where code comes from, but not what the run blocks do
to the runner -- a cd into another tree, a timeout stretched
until a hung guest eats the job, a trap or background job
killing something else, an eval/source of an unreviewed
file, an rm/mv/tee landing outside the build dir, or a
heredoc feeding a different file would all run while every
fetch pin stayed green.  Red probe: ci cd target swapped,
one probe guest timeout 300 to 9999, release trap kill
gained -9, audit stayed 97/97 green.  Now pinned exactly
per workflow: cd targets, timeout values, trap/kill/
background lines, heredoc markers, chmod lines, cp lines,
dot-source lines, and no eval/rm/mv/tee/nohup/setsid/
disown/wait anywhere.

Env-knob shape added 2026-12-31 (next round): the pins above
cover what the run blocks do, but not which environment
knobs they hand to child processes -- the probe's
SA_WASM_GC_RESERVE_MIB and SA_MAX_SOURCE_BYTES size the
guest, OCAML_SA_JOBS/OCAML_SCI steer the frontend build,
STREAM_PROBE/MODULE_PROBE select which guest shape a
readings line claims, release's HOME prefix is what keeps
the smoke run out of the runner's real home, and its
export/unset of OCAML_SA_FN_LIMIT is the only sanctioned
function-limit widening.  Red probe: GC reserve 128 to 256,
smoke HOME swapped to the real HOME, and an export added
to ci, audit stayed 115/115 green.  Now pinned exactly per
workflow: line-start inline env-prefix assignment groups
(plain assignments with nothing after them do not count),
export/unset lines, and local/declare/readonly/typeset
lines.

Redirect shape added 2026-12-31 (next round): the pins above
cover env knobs handed to children, but not where their
output lands -- a build log redirected to /dev/null, a smoke
stderr discarded instead of kept in help.err, readings
appended to a different file, or the ci gate's output thrown
away would all run while every env pin stayed green, and the
evidence a readings line claims would silently not exist.
Red probe: probe backend log to /dev/null, release help
stderr to /dev/null, ci gate output to /dev/null, audit
stayed 124/124 green.  Now pinned exactly per workflow:
stdout truncate/append targets in order, stderr destinations
(2> file, 2>/dev/null, 2>&1, >&2) in order, and input
redirections (only the probe patch feed; the release notes
heredoc is pinned in the shell shape above), with no
process substitution, no &>, no
fd>=3 redirect, no <<< and no <> anywhere.

Pipe/logic shape added 2026-12-31 (next round): the pins
above cover where output lands, but not how commands chain
-- a pipeline stage swapped (head -1 to head -2 on the xz
version line, a sort|tail peak reading becoming sort|head),
an && loosened to || (chmod running even when the xz
decompress failed, so a truncated binary could ship
executable), or an || fallback flipped to && (the fn-size
warnings default overwriting real warnings) would all run
while every redirect pin stayed green; only the || true
lines and the probe exit inventory were pinned.  Red probe:
those three mutations in the release workflow, audit stayed
133/133 green.  Now pinned exactly per workflow: the
space-pipe-space pipeline lines in order (markdown table
rows and run: | block scalars excluded by shape, the jq
filter pipe included) with the total bar-character count so
a spaceless pipe or a grep-alternation edit also goes red,
the non-true || lines in order with the || count, and the
&& lines in order with the && count; no |& anywhere.


Substitution shape added 2026-12-31 (next round): the pins
above cover how commands chain, but not what values the
readings actually capture -- every readings.env number and
several identity assertions come out of a $(...) or $((...)),
so a stat aimed at the glue file instead of the wasm, an awk
field shifted off the RSS column, or a rev-parse of HEAD~1
would mislabel the evidence while every pipe pin stayed
green.  Red probe: those three mutations, audit stayed
142/142 green.  Now pinned exactly per workflow: the lines
carrying a substitution in order, the $( and $(( counts
(nested $(date) inside $(( included), the backtick count
(markdown in notes/summary only, never a shell substitution
shape change), and no [[ or bare (( arithmetic command.

Control-flow shape added 2026-12-31 (next round): the pins
above cover captured values, but not the branches and loops
deciding whether a step's work happens at all -- the release
sampler's while loop, compile()'s return code, the
create-vs-upload branch on gh release view, the probe's
test_wasm executable check, its --version/--help loop list,
and the readings.env presence check could all flip while
every earlier pin stayed green (the FN_LIMIT_USED comparison
and the tag case pattern were caught only incidentally, by
the notes-consumed check and the bar count).  Red probe:
while : to while false, return $rc to return 0, gh release
view negated, the probe loop's --help swapped to a second
--version, and the readings check negated, audit stayed
145/145 green.  Now pinned exactly per workflow: the
control lines in order (if/elif/else/fi, for/while/done,
case arm and esac, return, the function definition, and the
YAML if:/if-no-files-found lines the same shape catches),
the keyword counts (YAML if: included, so a shell keyword
added mid-line also goes red), and the function definition
and call-site inventory, with no break/continue/until/
function keyword anywhere.

Flag shape added 2026-12-31 (next round): the pins above
cover branches and loops, but not the flags that select
which build and run shape the readings claim -- the probe's
--strip-names decides the wasm name section the size reading
describes, --stack-size=16384 and --liftoff-only decide the
Node run shape, --chunks-only the frontend emission shape,
and release's --separate the compile shape, yet none was
pinned.  Red probe: --strip-names deleted, --stack-size
halved to 8192, and --separate deleted, audit stayed
154/154 green.  Now pinned exactly per workflow: the long
flag sequence in order with =values, the dune build -j
values, and the xz/gzip compression levels.

Short-flag shape added 2026-12-31 (next round): the pins
above cover long flags, but not the short ones -- release's
free -m unit, shopt -s nullglob, and sha256sum -c (verify,
not generate), and the probe's mkdir -p could all flip while
every long-flag pin stayed green, and a tail -n count could
shrink the failure evidence a readings line claims.  Red
probe: those five mutations together, audit stayed green
apart from an unrelated apt-list pin.  Now pinned exactly
per workflow: the space-prefixed short-flag sequence in
order (letter flags with attached values like -version,
-p1 and -f1, and numeric flags like -9, -1 and -20; long
flags and hyphenated names excluded by shape), plus the
numeric argument of every -n.

Assertion shape added 2026-12-31 (next round): the pins above
cover flags, but the assertions deciding whether evidence is
real were only incidentally covered -- a test -x aimed at a
different binary path, or the standalone grep printing the
fn-size lines loosened to a wider pattern, would run while
every earlier pin stayed green (the version grep -q lines were
caught only because they sit on || lines).  Red probe: release
test -x "$B/opencode" path swapped, audit stayed green.  Now
pinned exactly per workflow: every line carrying a test, [ ]
or grep command, in order (ci 2, release 17, probe 36), so an
assertion pattern, path or comparison cannot drift without
going red here first.

Assignment shape added 2026-12-31 (next round): the pins
above cover assertions, but the plain assignments deciding
what later steps act on were only incidentally covered --
release's SAMPLER pid (the trap kills whatever it holds),
its FN_TEXT wording shipped in the release notes, and the
probe's account_rc fallback (a readings-account failure
recorded as success would green the summary) could all
change while every earlier pin stayed green.  Red probe:
SAMPLER=$! to SAMPLER=$?, the FN_TEXT default-branch wording
edited, and probe account_rc=1 to account_rc=0 together,
audit stayed 163/163 green.  Now pinned exactly per
workflow: every line starting with an assignment (local
included, env-prefix lines included whole) plus lines whose
||/&& tail assigns, in order (ci 0, release 27, probe 25),
so an assigned value cannot drift without going red here
first.

Echo shape added 2026-12-31 (next round): the pins above
cover assignments, but the echo/printf output lines carrying
the readings and the summary wording were only incidentally
covered -- the probe summary's v1 comparison baseline numbers
(linear 204.69MiB and friends, the numbers a v2 round is
judged against), its summary heading, and release's FN_LIMIT
wording could all change while every earlier pin stayed
green.  Red probe: those three edits together, audit stayed
166/166 green.  Now pinned exactly per workflow: every line
carrying an echo or printf command, in order (ci 0, release
33, probe 47, the awk printf inside the RUNNER_MEM_MIB line
included whole), so an output wording or baseline number
cannot drift without going red here first.

Invocation shape added 2026-12-31 (next round): the pins above
cover output lines, but the plain tool-invocation lines were
only incidentally covered -- release's sampler sleep 2 (the
MEM_PEAK granularity), its strip opencode (what STRIPPED_BYTES
claims), the sed flattening transform on bin/main.ml, and the
probe's flatten/catalog inputs and run-mem.mjs host path could
all change while every earlier pin stayed green.  Red probe:
sleep 2 to 60, strip aimed at opencode.sa, the sed g flag
dropped, flatten output dir swapped, and the run-mem host path
renamed, each alone, audit stayed 169/169 green.  Now pinned
exactly per workflow: every line starting with a tool
invocation (dune/python3/gh/sleep/strip/sed/mkdir/cat/ls/
head/tail/xz/sha256sum/free/df/uname/git/cd/cp/chmod/
apt-get/ocamlc/node, timeout N, /usr/bin/time, ./ and
scripts/ paths), in order -- ci 21 non-python3 lines plus the
422 python3 audit lines counted (their identity is pinned by
ci_audit_wiring_audit), release 49, probe 35.

Notes-body shape added 2026-12-31 (next round): the pins
above cover invocation lines, but the release notes heredoc
body -- the text a downloader actually reads, including the
known-issues list, the cold-start exit-2 warning and the
readings table rows -- was only incidentally covered, so the
notes could claim a known gap fixed, drop the warning
sentence, or shrink a size figure while every earlier pin
stayed green.  Red probe: those three edits together, audit
stayed 172/172 green.  Now pinned exactly per workflow: every
heredoc body line in order, blank lines included (ci 0,
release 61, probe 0), so shipped-notes wording cannot drift
without going red here first.


Comment shape added 2026-12-31 (next round): the pins above
cover every executable line, but the header comments carrying
the pinned-head claims and trigger/permission rationale were
unpinned -- probe's backend 646edb7 and ococ 054bc18c, release's
backend 81e801c and ococ ff080bf, ci's stock 4.14.1 referee
claim could all drift away from the env pins they explain
while every executable pin stayed green, mislabelling where a
round's readings came from.  Red probe: those three comment
edits together, audit stayed 175/175 green.  Now pinned
exactly per workflow: every comment line in order (ci 22,
release 59, probe 43), so a comment claim cannot drift without
going red here first.


Yaml-structure shape added 2026-12-31 (next round): the pins
above cover every shell, notes and comment line, but the YAML
skeleton itself -- name/on/jobs/steps lines, step name/uses
lines, and the run: | block-scalar indicators -- was only
incidentally covered, as were blank lines, trailing
whitespace and the final newline.  Red probe: run: | to
run: |- in release and probe, a blank line added to ci,
trailing space on a ci run line, and ci's final newline
dropped each left the audit 178/178 green (run: > is caught
only incidentally, as a shell redirect).  A chomping or
folding drift changes what shell text GitHub actually runs
while every shell-line pin still reads the same file.  Now
pinned exactly per workflow: every non-comment line indented
at most 8 outside heredoc bodies, in order (ci 25, release
50, probe 44), plus the blank-line count, no trailing
whitespace, no tab or CR, and exactly one final newline.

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
        ("ci", ci, "60", ["actions/checkout@v4",
                          "actions/setup-node@v4"]),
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

probe_steps = re.findall(r"^\s+- name: (.+)$", probe, re.M)
check("probe steps exactly the ten claimed",
      probe_steps == ["机器读数（不猜 runner 规格）",
                      "装 OCaml 4.14.1、dune、Node 24",
                      "编后端整合头并亲跑 test_wasm",
                      "编 ocaml-sa 前端",
                      "拉 ococ 194 平铺+补丁+catalog",
                      "前端出整份 SA（wasm profile v2）",
                      "后端 build-wasm（整合头默认形，strip-names）",
                      "Node 跑 --version 与 --help（内存三读数）",
                      "Chrome 跑 --version 与 --help（BROWSER_OK 门）",
                      "读数进 step summary 并传 artifact"],
      repr(probe_steps))
check("probe body cannot swallow a step failure",
      "continue-on-error" not in probe_code
      and not re.search(r"^\s+shell:", probe_code, re.M)
      and "secrets." not in probe_code)
check("probe set lines: six -euo, four rc-capturing -uo, one +e/-e pair",
      len(re.findall(r"^\s+set -euo pipefail$", probe, re.M)) == 6
      and len(re.findall(r"^\s+set -uo pipefail$", probe, re.M)) == 4
      and len(re.findall(r"^\s+set \+e$", probe, re.M)) == 1
      and len(re.findall(r"^\s+set -e$", probe, re.M)) == 1)
check("probe only if: is always() twice (summary + upload)",
      re.findall(r"^\s+(?:- )?if: (.+)$", probe, re.M)
      == ["always()", "always()"])
check("probe asserts stock OCaml is exactly 4.14.1 once",
      probe_code.count('test "$(ocamlc -version)" = "4.14.1"') == 1)
check("probe test_wasm outcome always recorded, never gating",
      probe_code.count('echo "TEST_WASM_RC=$?" >> "$B/readings.env"') == 1
      and probe_code.count(
          'echo "TEST_WASM_RC=no-exe" >> "$B/readings.env"') == 1)
# The three -uo steps capture rc themselves, so every other
# assertion inside them must carry its own exit or it is a dead
# check: a bare test -s / grep -q there cannot fail the step
# (the trailing cat decides the exit code).  Pin the live form.
check("probe -uo steps carry no dead test/grep assertions",
      'test -s "$B/ococ.sa" || exit 1' in probe_code
      and 'test -s "$B/ococ.wasm" || exit 1' in probe_code
      and 'test -s "$B/ococ.wasm.glue.mjs" || exit 1' in probe_code
      and not re.search(r'^\s+test -s [^|]+$', probe_code, re.M)
      and len(re.findall(
          r'grep -q "opencode v2\.6\.6" "\$B/run-[a-z-]+\.log"'
          r' \|\| \{ tail -n 30 "\$B/run-[a-z-]+\.log"; exit 1; \}',
          probe_code)) == 4
      and not re.search(r'^\s+grep -q "opencode[^|]+$',
                        probe_code, re.M))
check("probe artifact upload errors when no files found",
      re.findall(r"if-no-files-found: (\S+)", probe) == ["error"]
      and re.findall(r"retention-days: (\S+)", probe) == ["14"])
check("probe exit codes exactly the inventoried set",
      sorted(re.findall(r"\bexit ([0-9]+|\$rc|\$account_rc)\b",
                        probe_code))
      == ["$account_rc", "$rc", "$rc", "$rc", "$rc", "$rc", "$rc",
          "$rc", "$rc",
          "1", "1", "1", "1", "1", "1", "1"],
      str(re.findall(r"\bexit ([0-9]+|\$rc|\$account_rc)\b",
                     probe_code)))
check("probe || true lines exactly the eighteen informational",
      [line.strip() for line in probe_code.splitlines()
       if "|| true" in line]
      == ['dune build -j 2 test/test_wasm.exe || true',
          'grep -E "Maximum resident|Elapsed" "$B/frontend.time" || true',
          'grep -E "Maximum resident|Elapsed" "$B/backend.time" || true',
          'ls -l "$B"/ococ.wasm* "$B"/sa-authfs.mjs 2>/dev/null || true',
          'grep -E "^\\[guest\\]|^\\[result\\]|^\\[mem\\] linear|nonzero"'
          ' "$B/run-$name.log" | head -20 || true',
          'grep "^\\[result\\]" "$B/run-$name.log" >> "$B/readings.env" || true',
          'grep "^\\[mem\\] stream compile" "$B/run-$name.log"'
          ' >> "$B/readings.env" || true',
          'grep "^\\[mem\\] after release bytes" "$B/run-$name.log"'
          ' >> "$B/readings.env" || true',
          'grep -E "^\\[guest\\]|^\\[result\\]|after release bytes"'
          ' "$B/run-liftoff.log" | head -20 || true',
          'grep "^\\[result\\]" "$B/run-liftoff.log" >> "$B/readings.env" || true',
          'grep "^\\[mem\\] after release bytes" "$B/run-liftoff.log"'
          ' >> "$B/readings.env" || true',
          'grep -E "^\\[guest\\]|^\\[result\\]|after compileStreaming|after release bytes"'
          ' "$B/run-module.log" | head -20 || true',
          'grep "^\\[result\\]" "$B/run-module.log" >> "$B/readings.env" || true',
          'grep "^\\[mem\\] after release bytes" "$B/run-module.log"'
          ' >> "$B/readings.env" || true',
          'grep -E "^\\[guest\\]|^\\[result\\]|after compileStreaming|after release bytes"'
          ' "$B/run-module-liftoff.log" | head -20 || true',
          'grep "^\\[result\\]" "$B/run-module-liftoff.log" >> "$B/readings.env" || true',
          'grep "^\\[mem\\] after release bytes" "$B/run-module-liftoff.log"'
          ' >> "$B/readings.env" || true',
          'grep "^\\[chrome\\] BROWSER_" "$B/browser-$name.log"'
          ' >> "$B/readings.env" || true'],
      repr([line.strip() for line in probe_code.splitlines()
            if "|| true" in line]))

# Artifact/readings shape (2026-12-31): the release notes step
# sources readings.env under set -u, so a key the notes expand
# but no step produced kills the notes step after the whole
# compile, and a key produced twice silently overrides on
# source.  Pin the produced key list exactly, the notes'
# consumed set against it (FN_LIMIT_USED is consumed by the
# shell conditional before the heredoc; ASSET/BACKEND_SHA/
# GITHUB_SHA are env, FN_TEXT/SEPARATE/VERSION/WARNINGS are
# locals), the asset+sha256 pair in both upload branches, the
# xz round-trip verification, the smoke version string against
# OCOC_TAG, and ci's backend clone-dir short form (the release
# side was pinned by release_recipe_audit, ci's was not).
rel_produced = re.findall(r'echo "([A-Z][A-Z0-9_]*)=', rel_code)
check("release readings.env keys exactly the seventeen, no dupes",
      rel_produced == ["RUNNER_NPROC", "RUNNER_MEM_MIB",
                       "RUNNER_DISK_FREE_GIB", "SRC_ML_COUNT",
                       "FN_LIMIT_USED", "COMPILE_DEFAULT_WALL_S",
                       "COMPILE_FINAL_WALL_S", "MEM_PEAK_USED_MIB",
                       "MEM_BASELINE_USED_MIB", "TIME_MAX_RSS_KB",
                       "SA_BYTES", "BINARY_BYTES",
                       "STRIPPED_BYTES", "STRIPPED_SHA256",
                       "XZ_WALL_S", "XZ_BYTES", "XZ_SHA256"],
      repr(rel_produced))
rel_notes = rel_code.split("写 release 说明", 1)[1].split(
    "用 GITHUB_TOKEN", 1)[0]
rel_consumed = sorted(set(re.findall(
    r"\$\{([A-Z][A-Z0-9_]*)\}", rel_notes)))
check("release notes consume exactly produced minus FN_LIMIT_USED"
      " plus env/locals",
      rel_consumed == sorted(
          [k for k in rel_produced if k != "FN_LIMIT_USED"]
          + ["ASSET", "BACKEND_SHA", "FN_TEXT", "GITHUB_SHA",
             "SEPARATE", "VERSION", "WARNINGS"])
      and 'if [ "$FN_LIMIT_USED" = 4900 ]' in rel_notes,
      repr(rel_consumed))
check("release uploads asset+sha256 in both branches, xz verified",
      rel_code.count('"$B/$ASSET" "$B/$ASSET.sha256"') == 2
      and 'sha256sum "$ASSET" > "$ASSET.sha256"' in rel_code
      and 'xz -t "$ASSET"' in rel_code
      and "xz -dc" in rel_code)
rel_tag = re.search(r"OCOC_TAG:\s*\S+-(0\.1\.\d+)", rel)
check("release smoke version string matches OCOC_TAG version",
      rel_tag is not None
      and 'grep -q "opencode-fast %s" "$B/help.out"'
      % rel_tag.group(1) in rel_code)
ci_backend = re.search(r"BACKEND_SHA: ([0-9a-f]{40})", ci)
check("ci backend clone dirs use the pin short form",
      ci_backend is not None
      and set(re.findall(r"ocaml-sci-([0-9a-f]+)", ci_code))
      == {ci_backend.group(1)[:7]}
      and 'git checkout "$BACKEND_SHA"' in ci_code
      and "test -x _build/default/bin/main.exe" in ci_code)

# Env/artifact shape (2026-12-31): see docstring.  Env blocks
# exactly, ASSET/TITLE/dispatch-default coherence against
# OCOC_TAG and OCOC_SHA, checkout with no with: override in any
# workflow, probe node version and artifact path list, release
# publish flags.
def env_block(text):
    return block(text, "env")


check("ci env exactly BACKEND_SHA full 40-hex",
      len(env_block(ci)) == 1
      and re.fullmatch(r"BACKEND_SHA: [0-9a-f]{40}",
                       env_block(ci)[0]) is not None,
      repr(env_block(ci)))
rel_env = env_block(rel)
rel_env_map = dict(line.split(": ", 1) for line in rel_env
                   if ": " in line)
check("release env keys exactly the four claimed, shas 40-hex",
      [line.split(":", 1)[0] for line in rel_env]
      == ["BACKEND_SHA", "OCOC_SHA", "OCOC_TAG", "ASSET"]
      and re.fullmatch(r"[0-9a-f]{40}",
                       rel_env_map.get("BACKEND_SHA", ""))
      is not None
      and re.fullmatch(r"[0-9a-f]{40}",
                       rel_env_map.get("OCOC_SHA", ""))
      is not None,
      repr(rel_env))
check("probe env keys exactly BACKEND_SHA + OCOC_SHA",
      [line.split(":", 1)[0] for line in env_block(probe)]
      == ["BACKEND_SHA", "OCOC_SHA"],
      repr(env_block(probe)))
rel_ver = rel_tag.group(1) if rel_tag else ""
rel_short = rel_env_map.get("OCOC_SHA", "")[:7]
check("release ASSET embeds OCOC_TAG version + OCOC_SHA short",
      rel_env_map.get("ASSET")
      == "opencode-ococ-%s-%s-ocaml-sa-linux-x86_64.xz"
      % (rel_ver, rel_short),
      repr(rel_env_map.get("ASSET")))
check("release TITLE and dispatch default carry same version",
      'TITLE="ococ %s via ocaml-sa (experimental, %s)"'
      % (rel_ver, rel_short) in rel_code
      and 'default: "ococ-%s-sa-experimental"' % rel_ver in rel
      and rel_code.count("--prerelease") == 2
      and rel_code.count("--clobber") == 1
      and rel_code.count('--target "$GITHUB_SHA"') == 1)
def checkout_block(code):
    """Lines of the checkout step, up to the next step."""
    lines = code.splitlines()
    for i, line in enumerate(lines):
        if "- uses: actions/checkout@v4" in line:
            out = []
            for nxt in lines[i + 1:]:
                if re.match(r"^\s+- (name|uses|run|if):", nxt):
                    break
                if nxt.strip():
                    out.append(nxt.strip())
            return out
    return None


for label, code in (("ci", ci_code), ("ococ-release", rel_code),
                    ("ococ-wasm-v2-probe", probe_code)):
    check("%s checkout takes no with: override" % label,
          code.count("- uses: actions/checkout@v4") == 1
          and checkout_block(code) == [],
          repr(checkout_block(code)))
check("probe setup-node is Node 24 exactly once",
      re.findall(r'node-version: "(\d+)"', probe) == ["24"]
      and "Node 24" in probe)
probe_paths = re.findall(
    r"^\s+(\$\{\{ runner\.temp \}\}/wasm-build/\S+)$",
    probe, re.M)
check("probe artifact name and path list exactly the six",
      re.findall(r"^\s+name: (\S+)$", probe, re.M)
      == ["ococ-wasm-v2-probe"]
      and probe_paths == [
          "${{ runner.temp }}/wasm-build/readings.env",
          "${{ runner.temp }}/wasm-build/account.txt",
          "${{ runner.temp }}/wasm-build/*.log",
          "${{ runner.temp }}/wasm-build/ococ.wasm",
          "${{ runner.temp }}/wasm-build/ococ.wasm.glue.mjs",
          "${{ runner.temp }}/wasm-build/sa-authfs.mjs"],
      repr(probe_paths))

# Job/step structural shape (2026-12-31): see docstring.
for label, text, top, job in (
        ("ci", ci, ["name", "on", "env", "jobs"], "gate"),
        ("ococ-release", rel,
         ["name", "on", "permissions", "concurrency", "env",
          "jobs"], "build-and-release"),
        ("ococ-wasm-v2-probe", probe,
         ["name", "on", "permissions", "concurrency", "env",
          "jobs"], "build-and-run")):
    check("%s top-level keys exactly %s" % (label, top),
          re.findall(r"^([a-z-]+):", text, re.M) == top,
          str(re.findall(r"^([a-z-]+):", text, re.M)))
    jobs_at = text.index("\njobs:\n")
    check("%s single job %s, job keys exactly runs-on/"
          "timeout/steps" % (label, job),
          re.findall(r"^  ([a-z][a-z0-9-]*):$", text[jobs_at:],
                     re.M) == [job]
          and re.findall(r"^    ([a-z-]+):", text[jobs_at:],
                         re.M)
          == ["runs-on", "timeout-minutes", "steps"],
          repr(re.findall(r"^    ([a-z-]+):", text[jobs_at:],
                          re.M)))
    check("%s no working-directory anywhere" % label,
          not re.search(r"^\s+working-directory:", text, re.M))
check("ci unnamed steps exactly checkout/setup-node",
      re.findall(r"^      - ((?:uses|run|if): .+)$", ci, re.M)
      == ["uses: actions/checkout@v4",
          "uses: actions/setup-node@v4"])
check("release unnamed steps exactly checkout",
      re.findall(r"^      - ((?:uses|run|if): .+)$", rel, re.M)
      == ["uses: actions/checkout@v4"])
check("probe unnamed steps exactly checkout/setup-node/"
      "node-version/upload",
      re.findall(r"^      - ((?:uses|run|if): .+)$", probe,
                 re.M)
      == ["uses: actions/checkout@v4",
          "uses: actions/setup-node@v4",
          "run: node --version", "if: always()"],
      repr(re.findall(r"^      - ((?:uses|run|if): .+)$",
                      probe, re.M)))
check("ci step keys exactly one with, five run",
      re.findall(r"^        ([a-z-]+):", ci, re.M)
      == ["with"] + ["run"] * 5)
check("release step keys exactly eleven run, one env, one if",
      re.findall(r"^        ([a-z-]+):", rel, re.M)
      == ["description", "required", "default"]
      + ["run"] * 9 + ["env", "run", "if", "run"],
      repr(re.findall(r"^        ([a-z-]+):", rel, re.M)))
check("probe step keys exactly ten run, two with, one if, "
      "one uses",
      re.findall(r"^        ([a-z-]+):", probe, re.M)
      == ["run", "run", "with", "run", "run", "run", "run",
          "run", "run", "run", "if", "run", "uses", "with"],
      repr(re.findall(r"^        ([a-z-]+):", probe, re.M)))
check("release dispatch input exactly release_tag "
      "description/required/default, no type/options",
      re.findall(r"^      ([a-z_]+):$", rel, re.M)
      == ["release_tag"]
      and "        required: true\n" in rel
      and not re.search(r"^        (type|options):", rel, re.M))
check("probe dispatch bare, no inputs; ci no dispatch",
      "  workflow_dispatch:\n\npermissions:" in probe
      and "workflow_dispatch" not in ci)
check("release publish step env keys exactly GH_TOKEN + TAG",
      re.findall(r"^          ([A-Z_]+):", rel, re.M)
      == ["GH_TOKEN", "TAG"],
      repr(re.findall(r"^          ([A-Z_]+):", rel, re.M)))
check("probe with keys exactly node-version, then artifact "
      "name/path/if-no-files/retention in order",
      re.findall(r"^          ([a-z-]+):", probe, re.M)
      == ["node-version", "name", "path", "if-no-files-found",
          "retention-days"],
      repr(re.findall(r"^          ([a-z-]+):", probe, re.M)))

# Fetch/expression shape (2026-12-31): see docstring.
SCI = "git clone --filter=blob:none https://github.com/layola13/ocaml-sci.git"
OCOC = "git clone --filter=blob:none https://github.com/layola13/ococ.git"
APT = ["sudo apt-get update",
       "sudo apt-get install -y ocaml libcompiler-libs-ocaml-dev \\"]
for label, code, exprs, clones, checkouts, apt_tail, summary, b in (
        ("ci", ci_code, [],
         [SCI + " ../ocaml-sci-81e801c"],
         ['git checkout "$BACKEND_SHA"'],
         ["libstdlib-ocaml-dev ocaml-dune binutils python3 git sqlite3"],
         0, []),
        ("ococ-release", rel_code,
         ["${{ secrets.GITHUB_TOKEN }}",
          "${{ inputs.release_tag || github.ref_name }}"],
         [SCI + " ../ocaml-sci-81e801c", OCOC + ' "$B/ococ"'],
         ['git checkout "$BACKEND_SHA"', 'git checkout "$OCOC_SHA"',
          'test "$(git rev-list -n 1 "$OCOC_TAG")" = "$OCOC_SHA"'],
         ["libstdlib-ocaml-dev ocaml-dune binutils python3 git sqlite3 \\",
          "xz-utils time"],
         1, ['B="$RUNNER_TEMP/ococ-build"'] * 7),
        ("ococ-wasm-v2-probe", probe_code,
         ["${{ runner.temp }}"] * 6,
         [SCI + ' "$B/ocaml-sci"', OCOC + ' "$B/ococ"'],
         ['git checkout "$BACKEND_SHA"',
          'git -C "$B/ococ" checkout "$OCOC_SHA"',
          'test "$(git -C "$B/ococ" rev-parse HEAD)" = "$OCOC_SHA"'],
         ["libstdlib-ocaml-dev ocaml-dune binutils python3 git sqlite3 time"],
         1, ['B="$RUNNER_TEMP/wasm-build"'] * 7)):
    check("%s expressions exactly %s" % (label, exprs),
          re.findall(r"\$\{\{[^}]*\}\}", code) == exprs,
          repr(re.findall(r"\$\{\{[^}]*\}\}", code)))
    check("%s clone lines exactly the pinned layola13 repos" % label,
          [line.strip() for line in code.splitlines()
           if "git clone" in line] == clones,
          repr([line.strip() for line in code.splitlines()
                if "git clone" in line]))
    check("%s checkouts pinned with HEAD assertions" % label,
          all(line in code for line in checkouts)
          and len(re.findall(r"git (?:-C \"\$B/ococ\" )?checkout",
                             code))
          == len([c for c in checkouts if "checkout" in c]),
          repr(checkouts))
    check("%s apt package list exactly" % label,
          [line.strip() for line in code.splitlines()
           if "apt-get" in line
           or line.strip().startswith(("libstdlib", "xz-utils"))]
          == APT + apt_tail,
          repr([line.strip() for line in code.splitlines()
                if "apt-get" in line]))
    check("%s no other fetch/install command, summary/env writes"
          " exactly" % label,
          not re.findall(
              r"^\s+(?:sudo )?(?:curl|wget|npm|pip3?|opam install|"
              r"gem|yarn|pnpm)\b", code, re.M)
          and code.count("GITHUB_STEP_SUMMARY") == summary
          and not any(v in code for v in
                      ("GITHUB_ENV", "GITHUB_OUTPUT", "GITHUB_PATH")))
    check("%s B build-dir assignments exactly" % label,
          re.findall(r'B="[^"]+"', code) == b,
          repr(re.findall(r'B="[^"]+"', code)))

# Shell shape (2026-12-31): see docstring.
for label, code, cds, timeouts, traps, heredocs, chmods, cps, dots in (
        ("ci", ci_code, ["../ocaml-sci-81e801c"], [], [], [], [], [], []),
        ("ococ-release", rel_code,
         ["../ocaml-sci-81e801c", '"$B/ococ"', '"$B"'], ["60", "60"],
         ["trap 'kill $SAMPLER 2>/dev/null' EXIT",
          "kill $SAMPLER 2>/dev/null; trap - EXIT"],
         ["<<EOF"], ["chmod +x opencode"],
         ['cp lib/*.ml "$B/src/"', 'cp "${mli[@]}" "$B/src/"'],
         ['. "$B/readings.env"']),
        ("ococ-wasm-v2-probe", probe_code, ['"$B/ocaml-sci"'],
         ["1800", "300", "300", "300", "300", "360"],
         ["if [ $rc -ne 0 ]; then kill $server_pid; exit $rc; fi",
          "kill $server_pid"], [],
         [], ['cp scripts/wasm-browser/*.mjs scripts/wasm-browser/index.html "$S/wasm-browser/"',
              'cp scripts/wasm-ci/host.mjs "$S/wasm-ci/"',
              'cp "$B/ococ.wasm" "$S/wasm-browser/ococ.wasm"',
              'cp "$B/ococ.wasm.glue.mjs" "$S/wasm-browser/glue.mjs"',
              'cp "$B/sa-authfs.mjs" "$S/wasm-browser/"'], [])):
    check("%s cd targets exactly %s" % (label, cds),
          re.findall(r"^\s+cd (\S+)\s*$", code, re.M) == cds,
          repr(re.findall(r"^\s+cd (\S+)\s*$", code, re.M)))
    check("%s timeout values exactly %s" % (label, timeouts),
          re.findall(r"\btimeout (\d+)\b", code) == timeouts,
          repr(re.findall(r"\btimeout (\d+)\b", code)))
    check("%s trap/kill lines exactly, background count pinned" % label,
          [line.strip() for line in code.splitlines()
           if re.search(r"\b(?:trap|kill)\b", line)] == traps
          and len(re.findall(r"\) &\s*$", code, re.M))
          == (1 if label == "ococ-release" else 0),
          repr([line.strip() for line in code.splitlines()
                if re.search(r"\b(?:trap|kill)\b", line)]))
    check("%s heredoc markers exactly %s" % (label, heredocs),
          re.findall(r"<<-?[A-Za-z_]+", code) == heredocs,
          repr(re.findall(r"<<-?[A-Za-z_]+", code)))
    check("%s chmod/cp/dot-source lines exactly" % label,
          re.findall(r"chmod [^&;\n]+", code) == chmods
          and [m.strip() for m in re.findall(r"\bcp [^;\n]+", code)] == cps
          and re.findall(r'(?:^|; )(\. "[^"]+")', code, re.M) == dots,
          repr((re.findall(r"chmod [^&;\n]+", code),
                re.findall(r"\bcp [^;\n]+", code),
                re.findall(r'(?:^|; )(\. "[^"]+")', code, re.M))))
    check("%s no eval/rm/mv/tee/nohup/setsid/disown/wait" % label,
          not re.search(r"\b(?:eval|rm|mv|tee|nohup|setsid|disown|"
                        r"wait)\b", code))

# Env-knob shape (2026-12-31): see docstring.
def env_prefix_groups(code):
    """Line-start NAME=value groups followed by a command.

    A plain assignment (nothing, or only a ;, after the value)
    is not an env prefix; a value holding a command
    substitution is a plain assignment too.  A trailing
    backslash counts: the command is on the next line.
    """
    groups = []
    for line in code.splitlines():
        rest = line.strip()
        group = []
        while True:
            m = re.match(r'([A-Z][A-Z0-9_]*='
                         r'(?:"[^"]*"[^\s;"]*|[^\s;"]+))\s+', rest)
            if not m or "$(" in m.group(1):
                break
            group.append(m.group(1))
            rest = rest[m.end():]
        if group and rest and not rest.startswith((";", "&&", "||")):
            groups.append(" ".join(group))
    return groups


for label, code, prefixes, exports, locals_ in (
        ("ci", ci_code, [], [], []),
        ("ococ-release", rel_code,
         ["OCAML_SA_SEPARATE_STATS=1",
          'HOME="$B/smoke-home"', 'HOME="$B/smoke-home"'],
         ['if [ -n "$limit" ]; then export'
          ' OCAML_SA_FN_LIMIT="$limit"; else unset'
          ' OCAML_SA_FN_LIMIT; fi'],
         ['local log="$1" limit="$2" start end', "local rc=$?"]),
        ("ococ-wasm-v2-probe", probe_code,
         ["OCAML_SA_WASM_PROFILE=1 OCAML_SA_KEEP_SA=1"
          " SA_CLEAR_OUTLINE=1",
          'OCAML_SA_JOBS=2'
          ' OCAML_SCI="$B/ocaml-sci/_build/default/bin/main.exe"',
          "SA_MAX_SOURCE_BYTES=536870912"
          " SA_WASM_GC_RESERVE_MIB=128",
          "STREAM_PROBE=1", "MODULE_PROBE=1", "MODULE_PROBE=1"],
         [], [])):
    check("%s env-prefix groups exactly %s" % (label, prefixes),
          env_prefix_groups(code) == prefixes,
          repr(env_prefix_groups(code)))
    check("%s export/unset lines exactly" % label,
          [line.strip() for line in code.splitlines()
           if re.search(r"\b(?:export|unset)\b", line)] == exports,
          repr([line.strip() for line in code.splitlines()
                if re.search(r"\b(?:export|unset)\b", line)]))
    check("%s local/declare/readonly/typeset lines exactly" % label,
          [line.strip() for line in code.splitlines()
           if re.search(r"^\s*(?:local|declare|readonly|typeset)\b",
                        line)] == locals_,
          repr([line.strip() for line in code.splitlines()
                if re.search(r"^\s*(?:local|declare|readonly|"
                             r"typeset)\b", line)]))

# Redirect shape (2026-12-31): see docstring.
def stdout_redirects(code):
    return [op + " " + target for op, target in re.findall(
        r'(?<!\d)(>>?)\s*("[^"]+"|[^\s;|&\']+)', code)
        if not target.startswith("&")]


def stderr_redirects(code):
    return [re.sub(r"\s+", " ", m) for m in re.findall(
        r'(?:2>\s*(?:"[^"]+"|[^\s;|&\']+)|2>&1|>&2)', code)]


def input_redirects(code):
    return re.findall(r'(?<!<)<\s*("[^"]+"|[^\s;|&\'<>]+)', code)


REL_OUT = ['> "$RUNNER_TEMP/ococ-build/readings.env"',
           '> "$B/src/main.ml"', '>> "$B/readings.env"',
           '> "$B/mem-samples.txt"', '> "$B/$log.log"',
           '> "$B/$log.wall"', '>> "$B/readings.env"',
           '> "$B/separate-line.txt"', '> "$B/fn-warnings.txt"',
           '> "$B/help.out"', '> "$B/version.out"',
           '>> readings.env', '>> readings.env', '> "$ASSET"',
           '>> readings.env', '> "$ASSET.sha256"',
           '>> readings.env', '>> readings.env',
           '> "$B/notes.md"', '> opencode', '> /dev/null',
           '>> "$GITHUB_STEP_SUMMARY"']
PROBE_OUT = (['> "$RUNNER_TEMP/wasm-build/readings.env"',
              '>> "$B/readings.env"', '> "$B/test-wasm.log"']
             + ['>> "$B/readings.env"'] * 3
             + ['> "$B/frontend.log"', '>> "$B/readings.env"',
                '> "$B/backend.log"', '>> "$B/readings.env"']
             + ['> "$B/run-$name.log"']
             + ['>> "$B/readings.env"'] * 4
             + ['> "$B/run-liftoff.log"']
             + ['>> "$B/readings.env"'] * 3
             + ['> "$B/run-module.log"']
             + ['>> "$B/readings.env"'] * 3
             + ['> "$B/run-module-liftoff.log"']
             + ['>> "$B/readings.env"'] * 3
             + ['> "$B/browser-chrome-version.log"',
                '>> "$B/readings.env"',
                '> "$B/browser-server.log"',
                '> "$B/browser-$name.log"']
             + ['>> "$B/readings.env"'] * 2
             + ['> "$B/account.txt"', '> "$B/account.txt"',
                '>> "$B/account.txt"',
                '>> "$GITHUB_STEP_SUMMARY"'])
for label, code, outs, errs, ins in (
        ("ci", ci_code, [], [], []),
        ("ococ-release", rel_code, REL_OUT,
         ["2>/dev/null", "2>&1", "2>/dev/null",
          '2> "$B/help.err"', '2> "$B/version.err"',
          "2>/dev/null", "2>/dev/null", ">&2", "2>&1",
          "2>/dev/null", "2>/dev/null", "2>/dev/null"],
         []),
        ("ococ-wasm-v2-probe", probe_code, PROBE_OUT,
         ["2>&1", "2>&1", "2>&1", "2>/dev/null", "2>&1",
          "2>&1", "2>&1", "2>&1", "2>&1", "2>&1", "2>&1",
          "2>&1", "2>/dev/null", "2>/dev/null"],
         ['"$GITHUB_WORKSPACE/patches/komodo194-v75.patch"'])):
    check("%s stdout redirect targets exactly" % label,
          stdout_redirects(code) == outs,
          repr(stdout_redirects(code)))
    check("%s stderr redirects exactly" % label,
          stderr_redirects(code) == errs,
          repr(stderr_redirects(code)))
    check("%s input redirects exactly, no proc-sub/&>/fd>=3"
          % label,
          input_redirects(code) == ins
          and "<(" not in code and ">(" not in code
          and "&>" not in code and "<<<" not in code
          and "<>" not in code
          and not re.search(r"[3-9]>", code),
          repr(input_redirects(code)))

# Pipe/logic shape (2026-12-31): see docstring.
REL_PIPES = [
    'echo "RUNNER_DISK_FREE_GIB=$(df -BG --output=avail .'
    ' | tail -1 | tr -dc \'0-9\')"',
    "xz --version | head -1",
    'echo "src .ml 数：$(ls "$B/src"/*.ml | wc -l)"',
    'echo "SRC_ML_COUNT=$(ls "$B/src"/*.ml | wc -l)"'
    ' >> "$B/readings.env"',
    'echo "MEM_PEAK_USED_MIB=$(sort -n "$B/mem-samples.txt"'
    ' | tail -1)"',
    'echo "STRIPPED_SHA256=$(sha256sum opencode'
    ' | cut -d\' \' -f1)" >> readings.env',
    'test "$(xz -dc "$ASSET" | sha256sum | cut -d\' \' -f1)"'
    ' = "$(grep ^STRIPPED_SHA256= readings.env | cut -d= -f2)"',
    "--jq '{url, isPrerelease, assets: [.assets[]"
    " | {name, size, digest}]}'",
]
PROBE_PIPES = [
    'echo "SRC_ML_COUNT=$(ls "$B/src194"/*.ml | wc -l)"'
    ' >> "$B/readings.env"',
    'echo "WASM_GZIP_BYTES=$(gzip -9 -c "$B/ococ.wasm"'
    ' | wc -c)"',
    "name=$(echo \"$args\" | tr -d '-')",
    'grep -E "^\\[guest\\]|^\\[result\\]|^\\[mem\\] linear|nonzero"'
    ' "$B/run-$name.log" | head -20 || true',
    'grep -E "^\\[guest\\]|^\\[result\\]|after release bytes"'
    ' "$B/run-liftoff.log" | head -20 || true',
    'grep -E "^\\[guest\\]|^\\[result\\]|after compileStreaming'
    '|after release bytes" "$B/run-module.log" | head -20 || true',
    'grep -E "^\\[guest\\]|^\\[result\\]|after compileStreaming'
    '|after release bytes" "$B/run-module-liftoff.log"'
    ' | head -20 || true',
    "name=$(echo \"$arg\" | tr -d '-')",
]
REL_ORS = [
    'mli=(lib/*.mli); [ ${#mli[@]} -eq 0 ]'
    ' || cp "${mli[@]}" "$B/src/"',
    'compile compile-4900 4900 || { echo "4900 重编也失败，日志尾部：";'
    ' tail -n 40 "$B/compile-4900.log"; exit 1; }',
    '[ -n "$WARNINGS" ] || WARNINGS="（无 fn-size 警告）"',
    "TAG: ${{ inputs.release_tag || github.ref_name }}",
    'cat "$B/readings.env" 2>/dev/null'
    ' || echo "(readings.env 缺失)"',
]
PROBE_ORS = [
    "[ $rc -eq 0 ] || exit $rc",
    'test -s "$B/ococ.sa" || exit 1',
    "[ $rc -eq 0 ] || exit $rc",
    'test -s "$B/ococ.wasm" || exit 1',
    'test -s "$B/ococ.wasm.glue.mjs" || exit 1',
    '[ $rc -eq 0 ] || { tail -n 30 "$B/run-$name.log";'
    " exit $rc; }",
    'grep -q "opencode v2.6.6" "$B/run-version.log"'
    ' || { tail -n 30 "$B/run-version.log"; exit 1; }',
    '[ $rc -eq 0 ] || { tail -n 30 "$B/run-liftoff.log";'
    " exit $rc; }",
    'grep -q "opencode v2.6.6" "$B/run-liftoff.log"'
    ' || { tail -n 30 "$B/run-liftoff.log"; exit 1; }',
    '[ $rc -eq 0 ] || { tail -n 30 "$B/run-module.log";'
    " exit $rc; }",
    'grep -q "opencode v2.6.6" "$B/run-module.log"'
    ' || { tail -n 30 "$B/run-module.log"; exit 1; }',
    '[ $rc -eq 0 ] || { tail -n 30 "$B/run-module-liftoff.log";'
    " exit $rc; }",
    'grep -q "opencode v2.6.6" "$B/run-module-liftoff.log"'
    ' || { tail -n 30 "$B/run-module-liftoff.log"; exit 1; }',
    "[ $rc -eq 0 ] || exit $rc",
    '> "$B/account.txt" 2>&1 || account_rc=$?',
    'cat "$B/readings.env" 2>/dev/null'
    ' || echo "(readings.env 缺失)"',
]
for label, code, pipes, bars, ors, or_count, ands in (
        ("ci", ci_code, [], 3, [], 0, []),
        ("ococ-release", rel_code, REL_PIPES, 91, REL_ORS, 14,
         ['FINAL=compile-default; [ "$FN_NOTE" = 4900 ]'
          " && FINAL=compile-4900",
          "xz -d ${ASSET} -c > opencode && chmod +x opencode"]),
        ("ococ-wasm-v2-probe", probe_code, PROBE_PIPES, 102,
         PROBE_ORS, 34,
         ['(cd "$B/src194" && patch -p1'
          ' < "$GITHUB_WORKSPACE/patches/komodo194-v75.patch")',
          "if [ $account_rc -ne 0 ] && grep -qE"
          ' "^(LIFTOFF_ONLY|MODULE_PROBE|MODULE_LIFTOFF)=1"'
          ' "$B/readings.env" 2>/dev/null; then'])):
    stripped = [line.strip() for line in code.splitlines()]
    check("%s pipeline lines exactly, bar count %d, no |&"
          % (label, bars),
          [s for s in stripped
           if " | " in s and not s.startswith("|")] == pipes
          and code.count("|") == bars
          and "|&" not in code,
          repr([s for s in stripped
                if " | " in s and not s.startswith("|")]))
    check("%s non-true || lines exactly, || count %d"
          % (label, or_count),
          [s for s in stripped
           if "||" in s and "|| true" not in s] == ors
          and code.count("||") == or_count,
          repr([s for s in stripped
                if "||" in s and "|| true" not in s]))
    check("%s && lines exactly, && count %d"
          % (label, len(ands)),
          [s for s in stripped if "&&" in s] == ands
          and code.count("&&") == len(ands),
          repr([s for s in stripped if "&&" in s]))


# Substitution shape (2026-12-31): see docstring.
CI_SUBST = [
    'test "$(ocamlc -version)" = "4.14.1"',
]
REL_SUBST = [
    'echo "nproc=$(nproc)"',
    'echo "RUNNER_NPROC=$(nproc)"',
    'echo "RUNNER_MEM_MIB=$(awk \'/MemTotal/{printf "%d", $2/1024}\' /proc/meminfo)"',
    'echo "RUNNER_DISK_FREE_GIB=$(df -BG --output=avail . | tail -1 | tr -dc \'0-9\')"',
    'test "$(ocamlc -version)" = "4.14.1"',
    'test "$(git rev-list -n 1 "$OCOC_TAG")" = "$OCOC_SHA"',
    'echo "src .ml 数：$(ls "$B/src"/*.ml | wc -l)"',
    'echo "SRC_ML_COUNT=$(ls "$B/src"/*.ml | wc -l)" >> "$B/readings.env"',
    'start=$(date +%s)',
    'end=$(date +%s)',
    'echo "$log: rc=$rc wall=$((end-start))s"',
    'echo "$((end-start))" > "$B/$log.wall"',
    'echo "COMPILE_DEFAULT_WALL_S=$(cat "$B/compile-default.wall")"',
    'echo "COMPILE_FINAL_WALL_S=$(cat "$B/$FINAL.wall")"',
    'echo "MEM_PEAK_USED_MIB=$(sort -n "$B/mem-samples.txt" | tail -1)"',
    'echo "MEM_BASELINE_USED_MIB=$(head -1 "$B/mem-samples.txt")"',
    'echo "TIME_MAX_RSS_KB=$(awk \'/Maximum resident/{print $6}\' "$B/$FINAL.time")"',
    'echo "SA_BYTES=$(stat -c %s "$B/opencode.sa")"',
    'echo "BINARY_BYTES=$(stat -c %s "$B/opencode")"',
    'echo "STRIPPED_BYTES=$(stat -c %s opencode)" >> readings.env',
    'echo "STRIPPED_SHA256=$(sha256sum opencode | cut -d\' \' -f1)" >> readings.env',
    'start=$(date +%s)',
    'echo "XZ_WALL_S=$(( $(date +%s) - start ))" >> readings.env',
    'echo "XZ_BYTES=$(stat -c %s "$ASSET")" >> readings.env',
    'echo "XZ_SHA256=$(cut -d\' \' -f1 "$ASSET.sha256")" >> readings.env',
    'test "$(xz -dc "$ASSET" | sha256sum | cut -d\' \' -f1)" = "$(grep ^STRIPPED_SHA256= readings.env | cut -d= -f2)"',
    'WARNINGS=$(cat "$B/fn-warnings.txt" 2>/dev/null || true)',
    'VERSION=$(cat "$B/version.out")',
    'SEPARATE=$(cat "$B/separate-line.txt" 2>/dev/null || true)',
]
PROBE_SUBST = [
    'echo "nproc=$(nproc)"; free -m; df -h . "$RUNNER_TEMP"; uname -a',
    'echo "RUNNER_NPROC=$(nproc)"',
    'echo "RUNNER_MEM_MIB=$(awk \'/MemTotal/{printf "%d", $2/1024}\' /proc/meminfo)"',
    'echo "FRONTEND_SHA=$(git rev-parse HEAD)"',
    'test "$(ocamlc -version)" = "4.14.1"',
    'test "$(git rev-parse HEAD)" = "$BACKEND_SHA"',
    'start=$(date +%s)',
    'echo "BACKEND_BUILD_WALL_S=$(( $(date +%s) - start ))" >> "$B/readings.env"',
    'test "$(git -C "$B/ococ" rev-parse HEAD)" = "$OCOC_SHA"',
    'echo "SRC_ML_COUNT=$(ls "$B/src194"/*.ml | wc -l)" >> "$B/readings.env"',
    'start=$(date +%s)',
    'echo "frontend rc=$rc wall=$(( $(date +%s) - start ))s"',
    'echo "FRONTEND_WALL_S=$(( $(date +%s) - start ))"',
    'echo "FRONTEND_MAX_RSS_KB=$(awk \'/Maximum resident/{print $6}\' "$B/frontend.time")"',
    'echo "SA_BYTES=$(stat -c %s "$B/ococ.sa")"',
    'start=$(date +%s)',
    'echo "backend rc=$rc wall=$(( $(date +%s) - start ))s"',
    'echo "BACKEND_WALL_S=$(( $(date +%s) - start ))"',
    'echo "BACKEND_MAX_RSS_KB=$(awk \'/Maximum resident/{print $6}\' "$B/backend.time")"',
    'echo "WASM_BYTES=$(stat -c %s "$B/ococ.wasm")"',
    'echo "WASM_GZIP_BYTES=$(gzip -9 -c "$B/ococ.wasm" | wc -c)"',
    'echo "GLUE_BYTES=$(stat -c %s "$B/ococ.wasm.glue.mjs")"',
    'name=$(echo "$args" | tr -d \'-\')',
    'name=$(echo "$arg" | tr -d \'-\')',
]
for label, code, lines, subst, arith, backticks in (
        ("ci", ci_code, CI_SUBST, 1, 0, 0),
        ("ococ-release", rel_code, REL_SUBST, 31, 3, 52),
        ("ococ-wasm-v2-probe", probe_code, PROBE_SUBST, 29, 5, 12)):
    check("%s substitution lines exactly, $( %d, $(( %d, "
          "backticks %d, no [[ or bare (("
          % (label, subst, arith, backticks),
          [line.strip() for line in code.splitlines()
           if "$(" in line] == lines
          and code.count("$(") == subst
          and code.count("$((") == arith
          and code.count("`") == backticks
          and "[[" not in code
          and code.count("((") == arith,
          repr([line.strip() for line in code.splitlines()
                if "$(" in line]))

# Control-flow shape (2026-12-31): see docstring.
CONTROL_RE = re.compile(
    r"^(?:- )?\(?\s*(?:if|elif|else|fi|for|while|until|done|"
    r"case|esac|break|continue|return)\b"
    r"|^[a-z_]+\(\)\s*\{|;;$")
CONTROL_KW = ["if", "then", "else", "elif", "fi", "for",
              "while", "until", "do", "done", "case", "esac",
              "break", "continue", "return", "function"]
REL_CONTROL = [
    '( while :; do',
    'done > "$B/mem-samples.txt" ) &',
    'compile() {  # $1=日志名 $2=FN_LIMIT（空=默认）',
    'if [ -n "$limit" ]; then export OCAML_SA_FN_LIMIT="$limit";'
    ' else unset OCAML_SA_FN_LIMIT; fi',
    'return $rc',
    'if compile compile-default ""; then',
    'elif grep -q "still has .* lines after splitting"'
    ' "$B/compile-default.log"; then',
    'else',
    'fi',
    'if [ "$FN_LIMIT_USED" = 4900 ]; then',
    'else',
    'fi',
    'case "$TAG" in',
    '*[!A-Za-z0-9._-]*|"") echo "标签不合法：$TAG" >&2; exit 2 ;;',
    'esac',
    'if gh release view "$TAG" --repo "$GITHUB_REPOSITORY"'
    ' >/dev/null 2>&1; then',
    'else',
    'fi',
    'if: always()',
]
PROBE_CONTROL = [
    'if [ -x _build/default/test/test_wasm.exe ]; then',
    'else',
    'fi',
    'for args in "--version" "--help"; do',
    'done',
    'if [ -f "$B/sa-authfs.mjs" ]; then cp "$B/sa-authfs.mjs"'
    ' "$S/wasm-browser/"; fi',
    'for arg in --version --help; do',
    'if [ $rc -ne 0 ]; then kill $server_pid; exit $rc; fi',
    'done',
    'if: always()',
    'if [ -s "$B/readings.env" ]; then',
    'else',
    'fi',
    'if [ $account_rc -ne 0 ] && grep -qE'
    ' "^(LIFTOFF_ONLY|MODULE_PROBE|MODULE_LIFTOFF)=1"'
    ' "$B/readings.env" 2>/dev/null; then',
    'fi',
    '- if: always()',
    'if-no-files-found: error',
]
for label, code, lines, counts, defs, calls in (
        ("ci", ci_code, [], [0] * 16, [], []),
        ("ococ-release", rel_code, REL_CONTROL,
         [5, 5, 4, 1, 4, 0, 1, 0, 1, 1, 1, 1, 0, 0, 1, 0],
         ["compile"],
         ['if compile compile-default ""; then',
          'compile compile-4900 4900 || { echo "4900 重编也失败，日志尾部：";'
          ' tail -n 40 "$B/compile-4900.log"; exit 1; }']),
        ("ococ-wasm-v2-probe", probe_code, PROBE_CONTROL,
         [8, 5, 2, 0, 5, 2, 0, 0, 2, 2, 0, 0, 0, 0, 0, 0],
         [], [])):
    stripped = [line.strip() for line in code.splitlines()]
    check("%s control lines exactly" % label,
          [s for s in stripped if CONTROL_RE.search(s)] == lines,
          repr([s for s in stripped if CONTROL_RE.search(s)]))
    check("%s control keyword counts exactly" % label,
          [len(re.findall(r"\b%s\b" % kw, code))
           for kw in CONTROL_KW] == counts,
          repr([len(re.findall(r"\b%s\b" % kw, code))
                for kw in CONTROL_KW]))
    check("%s function definitions and call sites exactly" % label,
          re.findall(r"^\s+([a-z_]+)\(\)\s*\{", code, re.M) == defs
          and [s for s in stripped
               if any(re.search(r"\b%s\s" % d, s)
                      and not s.startswith(d + "()")
                      for d in defs)] == calls,
          repr((re.findall(r"^\s+([a-z_]+)\(\)\s*\{", code, re.M),
                [s for s in stripped
                 if any(re.search(r"\b%s\s" % d, s) for d in defs)])))

# Flag shape (2026-12-31): see docstring.
CI_FLAGS = ["--self-test"] + ["--expose-gc"] * 16 + [
            "--version", "--filter=blob:none"]
REL_FLAGS = ["--output=avail", "--version", "--version",
             "--filter=blob:none", "--filter=blob:none",
             "--separate", "--project", "--help", "--version",
             "--version", "--help", "--version", "--help",
             "--version", "--help", "--repo", "--repo",
             "--clobber", "--repo", "--title", "--notes-file",
             "--prerelease", "--repo", "--target", "--title",
             "--notes-file", "--prerelease", "--repo", "--json",
             "--jq"]
PROBE_FLAGS = ["--version", "--version", "--filter=blob:none",
               "--filter=blob:none", "--chunks-only", "--project",
               "--strip-names", "--version", "--help",
               "--version", "--help", "--stack-size=16384",
               "--expose-gc", "--version", "--stack-size=16384",
               "--expose-gc", "--liftoff-only", "--version",
               "--version", "--stack-size=16384", "--expose-gc",
               "--version", "--version", "--stack-size=16384",
               "--expose-gc", "--liftoff-only", "--version",
               "--version", "--help", "--version",
               "--bind", "--directory", "--version", "--help",
               "--url", "--version"]
for label, code, flags, jobs, levels in (
        ("ci", ci_code, CI_FLAGS, ["2", "2"], []),
        ("ococ-release", rel_code, REL_FLAGS, ["2", "2"], ["9"]),
        ("ococ-wasm-v2-probe", probe_code, PROBE_FLAGS,
         ["2", "2", "2"], ["9"])):
    check("%s long flags in order, dune -j and xz/gzip levels"
          " exactly" % label,
          re.findall(r"--[a-z][a-z0-9-]*(?:=[^\s\\\"]+)?", code)
          == flags
          and re.findall(r"dune build -j (\d+)", code) == jobs
          and re.findall(r"\b(?:xz|gzip) -(\d) -c\b", code)
          == levels,
          repr((re.findall(r"--[a-z][a-z0-9-]*(?:=[^\s\\\"]+)?",
                           code),
                re.findall(r"dune build -j (\d+)", code),
                re.findall(r"\b(?:xz|gzip) -(\d) -c\b", code))))

# Short-flag shape (2026-12-31): see docstring.
CI_SHORT = ["-y", "-version", "-version", "-j", "-x", "-j"]
REL_SHORT = ["-euo", "-m", "-h", "-a", "-p", "-BG", "-1", "-dc", "-euo",
    "-y", "-version", "-1", "-version", "-euo", "-j", "-x", "-euo",
    "-j", "-x", "-euo", "-n", "-p", "-s", "-eq", "-l", "-l", "-uo",
    "-n", "-v", "-o", "-o", "-n", "-E", "-q", "-n", "-n", "-x",
    "-n", "-1", "-1", "-c", "-c", "-euo", "-p", "-n", "-q", "-9",
    "-euo", "-c", "-d", "-f1", "-9", "-c", "-c", "-d", "-f1", "-t",
    "-dc", "-d", "-f1", "-d", "-f2", "-l", "-euo", "-a", "-n", "-9",
    "-9", "-c", "-d", "-c", "-euo"]
PROBE_SHORT = ["-euo", "-m", "-h", "-a", "-p", "-euo", "-y", "-version",
    "-version", "-euo", "-j", "-x", "-j", "-x", "-e", "-n", "-euo",
    "-j", "-x", "-euo", "-C", "-C", "-p1", "-l", "-uo", "-v", "-o",
    "-o", "-n", "-E", "-eq", "-s", "-c", "-uo", "-v", "-o", "-o",
    "-n", "-E", "-eq", "-s", "-s", "-c", "-9", "-c", "-c", "-c",
    "-l", "-uo", "-d", "-E", "-20", "-eq", "-n", "-q", "-n", "-E",
    "-20", "-eq", "-n", "-q", "-n", "-E", "-20", "-eq", "-n", "-q",
    "-n", "-E", "-20", "-eq", "-n", "-q", "-n", "-uo", "-p", "-f",
    "-eq", "-m", "-d", "-ne", "-euo", "-s", "-ne", "-qE"]
for label, code, flags, nvals in (
        ("ci", ci_code, CI_SHORT, []),
        ("ococ-release", rel_code, REL_SHORT, ['1', '5', '40', '40', '5']),
        ("ococ-wasm-v2-probe", probe_code, PROBE_SHORT, ['5', '10', '20', '30', '30', '30', '30', '30', '30', '30', '30'])):
    check("%s short flags in order and -n values exactly" % label,
          re.findall(r"(?<= )-[a-zA-Z][a-zA-Z0-9]*|(?<= )-\d+",
                     code) == flags
          and re.findall(r" -n (\d+)", code) == nvals,
          repr((re.findall(
              r"(?<= )-[a-zA-Z][a-zA-Z0-9]*|(?<= )-\d+", code),
              re.findall(r" -n (\d+)", code))))

# Assertion shape (2026-12-31): see docstring.
CI_ASSERT = ['test "$(ocamlc -version)" = "4.14.1"', 'test -x _build/default/bin/main.exe']
REL_ASSERT = ['test "$(ocamlc -version)" = "4.14.1"', 'test -x _build/default/bin/main.exe', 'test -x _build/default/bin/main.exe', 'test "$(git rev-list -n 1 "$OCOC_TAG")" = "$OCOC_SHA"', 'mli=(lib/*.mli); [ ${#mli[@]} -eq 0 ] || cp "${mli[@]}" "$B/src/"', 'if [ -n "$limit" ]; then export OCAML_SA_FN_LIMIT="$limit"; else unset OCAML_SA_FN_LIMIT; fi', 'grep -E "Maximum resident|Elapsed" "$B/$log.time" || true', 'elif grep -q "still has .* lines after splitting" "$B/compile-default.log"; then', 'grep "still has .* lines after splitting" "$B/compile-default.log"', 'test -x "$B/opencode"', 'FINAL=compile-default; [ "$FN_NOTE" = 4900 ] && FINAL=compile-4900', 'grep "ocaml-sa: separate:" "$B/$FINAL.log" > "$B/separate-line.txt" || true', 'grep "fn-size-guard" "$B/$FINAL.log" > "$B/fn-warnings.txt" || true', 'grep -q "opencode-fast 0.1.24" "$B/help.out"', 'test "$(xz -dc "$ASSET" | sha256sum | cut -d\' \' -f1)" = "$(grep ^STRIPPED_SHA256= readings.env | cut -d= -f2)"', 'if [ "$FN_LIMIT_USED" = 4900 ]; then', '[ -n "$WARNINGS" ] || WARNINGS="（无 fn-size 警告）"']
PROBE_ASSERT = ['test "$(ocamlc -version)" = "4.14.1"', 'test "$(git rev-parse HEAD)" = "$BACKEND_SHA"', 'test -x _build/default/bin/main.exe', 'if [ -x _build/default/test/test_wasm.exe ]; then', 'test -x _build/default/bin/main.exe', 'test "$(git -C "$B/ococ" rev-parse HEAD)" = "$OCOC_SHA"', 'grep -E "Maximum resident|Elapsed" "$B/frontend.time" || true', '[ $rc -eq 0 ] || exit $rc', 'test -s "$B/ococ.sa" || exit 1', 'grep -E "Maximum resident|Elapsed" "$B/backend.time" || true', '[ $rc -eq 0 ] || exit $rc', 'test -s "$B/ococ.wasm" || exit 1', 'test -s "$B/ococ.wasm.glue.mjs" || exit 1', 'grep -E "^\\[guest\\]|^\\[result\\]|^\\[mem\\] linear|nonzero" "$B/run-$name.log" | head -20 || true', 'grep "^\\[result\\]" "$B/run-$name.log" >> "$B/readings.env" || true', 'grep "^\\[mem\\] stream compile" "$B/run-$name.log" >> "$B/readings.env" || true', 'grep "^\\[mem\\] after release bytes" "$B/run-$name.log" >> "$B/readings.env" || true', '[ $rc -eq 0 ] || { tail -n 30 "$B/run-$name.log"; exit $rc; }', 'grep -q "opencode v2.6.6" "$B/run-version.log" || { tail -n 30 "$B/run-version.log"; exit 1; }', 'grep -E "^\\[guest\\]|^\\[result\\]|after release bytes" "$B/run-liftoff.log" | head -20 || true', 'grep "^\\[result\\]" "$B/run-liftoff.log" >> "$B/readings.env" || true', 'grep "^\\[mem\\] after release bytes" "$B/run-liftoff.log" >> "$B/readings.env" || true', '[ $rc -eq 0 ] || { tail -n 30 "$B/run-liftoff.log"; exit $rc; }', 'grep -q "opencode v2.6.6" "$B/run-liftoff.log" || { tail -n 30 "$B/run-liftoff.log"; exit 1; }', 'grep -E "^\\[guest\\]|^\\[result\\]|after compileStreaming|after release bytes" "$B/run-module.log" | head -20 || true', 'grep "^\\[result\\]" "$B/run-module.log" >> "$B/readings.env" || true', 'grep "^\\[mem\\] after release bytes" "$B/run-module.log" >> "$B/readings.env" || true', '[ $rc -eq 0 ] || { tail -n 30 "$B/run-module.log"; exit $rc; }', 'grep -q "opencode v2.6.6" "$B/run-module.log" || { tail -n 30 "$B/run-module.log"; exit 1; }', 'grep -E "^\\[guest\\]|^\\[result\\]|after compileStreaming|after release bytes" "$B/run-module-liftoff.log" | head -20 || true', 'grep "^\\[result\\]" "$B/run-module-liftoff.log" >> "$B/readings.env" || true', 'grep "^\\[mem\\] after release bytes" "$B/run-module-liftoff.log" >> "$B/readings.env" || true', '[ $rc -eq 0 ] || { tail -n 30 "$B/run-module-liftoff.log"; exit $rc; }', 'grep -q "opencode v2.6.6" "$B/run-module-liftoff.log" || { tail -n 30 "$B/run-module-liftoff.log"; exit 1; }', 'if [ -f "$B/sa-authfs.mjs" ]; then cp "$B/sa-authfs.mjs" "$S/wasm-browser/"; fi', '[ $rc -eq 0 ] || exit $rc', 'grep "^\\[chrome\\] BROWSER_" "$B/browser-$name.log" >> "$B/readings.env" || true', 'if [ $rc -ne 0 ]; then kill $server_pid; exit $rc; fi', 'if [ -s "$B/readings.env" ]; then', 'if [ $account_rc -ne 0 ] && grep -qE "^(LIFTOFF_ONLY|MODULE_PROBE|MODULE_LIFTOFF)=1" "$B/readings.env" 2>/dev/null; then']
for label, code, want in (("ci", ci_code, CI_ASSERT),
                          ("ococ-release", rel_code, REL_ASSERT),
                          ("ococ-wasm-v2-probe", probe_code,
                           PROBE_ASSERT)):
    got = [line.strip() for line in code.splitlines()
           if re.search(r"(^|\s|;|\|\||&&)(test |\[ |grep )",
                        line.strip())]
    check("%s assertion lines exactly (%d)" % (label, len(want)),
          got == want, repr(got))

# Assignment shape (2026-12-31): see docstring.
CI_ASSIGN = []
REL_ASSIGN = ['B="$RUNNER_TEMP/ococ-build"', 'mli=(lib/*.mli); [ ${#mli[@]} -eq 0 ] || cp "${mli[@]}" "$B/src/"', 'B="$RUNNER_TEMP/ococ-build"', 'SAMPLER=$!', 'local log="$1" limit="$2" start end', 'start=$(date +%s)', 'OCAML_SA_SEPARATE_STATS=1 /usr/bin/time -v -o "$B/$log.time" \\', 'local rc=$?', 'end=$(date +%s)', 'FN_NOTE=default', 'FN_NOTE=4900', 'FINAL=compile-default; [ "$FN_NOTE" = 4900 ] && FINAL=compile-4900', 'B="$RUNNER_TEMP/ococ-build"', 'HOME="$B/smoke-home" timeout 60 "$B/opencode" --help > "$B/help.out" 2> "$B/help.err"', 'HOME="$B/smoke-home" timeout 60 "$B/opencode" --version > "$B/version.out" 2> "$B/version.err"', 'B="$RUNNER_TEMP/ococ-build"', 'start=$(date +%s)', 'B="$RUNNER_TEMP/ococ-build"', 'FN_TEXT="前端拆分器还切不开 ococ 的两个巨型子模块（Pty.Persistent、Machine_link，一个结构项两千多条指令），默认上限 2000 下这次编译被响亮拒绝，workflow 才用 \\`OCAML_SA_FN_LIMIT=4900\\` 重编。sci 的 2000 警告、5000 报错是故意约束，这个包在报错线内、警告线外，警告原文在构建日志里。拆分落地后重跑这个 workflow，说明会自动改口径。"', 'FN_TEXT="这次编译在默认函数上限（2000）下直接通过，没用 \\`OCAML_SA_FN_LIMIT\\` 放宽。"', 'WARNINGS=$(cat "$B/fn-warnings.txt" 2>/dev/null || true)', '[ -n "$WARNINGS" ] || WARNINGS="（无 fn-size 警告）"', 'VERSION=$(cat "$B/version.out")', 'SEPARATE=$(cat "$B/separate-line.txt" 2>/dev/null || true)', 'B="$RUNNER_TEMP/ococ-build"', 'TITLE="ococ 0.1.24 via ocaml-sa (experimental, ff080bf)"', 'B="$RUNNER_TEMP/ococ-build"']
PROBE_ASSIGN = ['B="$RUNNER_TEMP/wasm-build"', 'start=$(date +%s)', 'B="$RUNNER_TEMP/wasm-build"', 'B="$RUNNER_TEMP/wasm-build"', 'start=$(date +%s)', 'OCAML_SA_WASM_PROFILE=1 OCAML_SA_KEEP_SA=1 SA_CLEAR_OUTLINE=1 \\', 'OCAML_SA_JOBS=2 OCAML_SCI="$B/ocaml-sci/_build/default/bin/main.exe" \\', 'rc=$?', 'B="$RUNNER_TEMP/wasm-build"', 'start=$(date +%s)', 'SA_MAX_SOURCE_BYTES=536870912 SA_WASM_GC_RESERVE_MIB=128 \\', 'rc=$?', 'B="$RUNNER_TEMP/wasm-build"', 'name=$(echo "$args" | tr -d \'-\')', 'STREAM_PROBE=1 timeout 300 node --stack-size=16384 --expose-gc \\', 'rc=$?', 'rc=$?', 'MODULE_PROBE=1 timeout 300 node --stack-size=16384 --expose-gc \\', 'rc=$?', 'MODULE_PROBE=1 timeout 300 node --stack-size=16384 --expose-gc --liftoff-only \\', 'rc=$?', 'B="$RUNNER_TEMP/wasm-build"', 'S="$B/browser-stage"', 'rc=$?', 'server_pid=$!', 'name=$(echo "$arg" | tr -d \'-\')', 'rc=$?', 'B="$RUNNER_TEMP/wasm-build"', 'account_rc=0', '> "$B/account.txt" 2>&1 || account_rc=$?', 'account_rc=1']
for label, code, want in (("ci", ci_code, CI_ASSIGN),
                          ("ococ-release", rel_code, REL_ASSIGN),
                          ("ococ-wasm-v2-probe", probe_code,
                           PROBE_ASSIGN)):
    got = [line.strip() for line in code.splitlines()
           if re.match(r"^(local )?[A-Za-z_][A-Za-z0-9_]*"
                       r"(\+?=|=\()", line.strip())
           or re.search(r"(\|\||&&)\s*[A-Za-z_][A-Za-z0-9_]*\+?=",
                        line.strip())]
    check("%s assignment lines exactly (%d)" % (label, len(want)),
          got == want, repr(got))

# Echo shape (2026-12-31): see docstring.
CI_ECHO = []
REL_ECHO = ['echo "nproc=$(nproc)"', 'echo "RUNNER_NPROC=$(nproc)"', 'echo "RUNNER_MEM_MIB=$(awk \'/MemTotal/{printf "%d", $2/1024}\' /proc/meminfo)"', 'echo "RUNNER_DISK_FREE_GIB=$(df -BG --output=avail . | tail -1 | tr -dc \'0-9\')"', 'echo "src .ml 数：$(ls "$B/src"/*.ml | wc -l)"', 'echo "SRC_ML_COUNT=$(ls "$B/src"/*.ml | wc -l)" >> "$B/readings.env"', 'awk \'/MemTotal/{t=$2} /MemAvailable/{a=$2} END{printf "%d\\n",(t-a)/1024}\' /proc/meminfo', 'echo "$log: rc=$rc wall=$((end-start))s"', 'echo "$((end-start))" > "$B/$log.wall"', 'echo "默认 FN_LIMIT（2000）编过了，拆分已经落地。"', 'echo "默认上限撞上已知的巨型初始化块拒绝，原文："', 'echo "用 OCAML_SA_FN_LIMIT=4900 重编（警告线外、5000 报错线内）。"', 'compile compile-4900 4900 || { echo "4900 重编也失败，日志尾部："; tail -n 40 "$B/compile-4900.log"; exit 1; }', 'echo "默认编译失败且不是已知的拆分拒绝，不重试。日志尾部："', 'echo "FN_LIMIT_USED=$FN_NOTE"', 'echo "COMPILE_DEFAULT_WALL_S=$(cat "$B/compile-default.wall")"', 'echo "COMPILE_FINAL_WALL_S=$(cat "$B/$FINAL.wall")"', 'echo "MEM_PEAK_USED_MIB=$(sort -n "$B/mem-samples.txt" | tail -1)"', 'echo "MEM_BASELINE_USED_MIB=$(head -1 "$B/mem-samples.txt")"', 'echo "TIME_MAX_RSS_KB=$(awk \'/Maximum resident/{print $6}\' "$B/$FINAL.time")"', 'echo "SA_BYTES=$(stat -c %s "$B/opencode.sa")"', 'echo "BINARY_BYTES=$(stat -c %s "$B/opencode")"', 'echo "STRIPPED_BYTES=$(stat -c %s opencode)" >> readings.env', 'echo "STRIPPED_SHA256=$(sha256sum opencode | cut -d\' \' -f1)" >> readings.env', 'echo "XZ_WALL_S=$(( $(date +%s) - start ))" >> readings.env', 'echo "XZ_BYTES=$(stat -c %s "$ASSET")" >> readings.env', 'echo "XZ_SHA256=$(cut -d\' \' -f1 "$ASSET.sha256")" >> readings.env', '*[!A-Za-z0-9._-]*|"") echo "标签不合法：$TAG" >&2; exit 2 ;;', 'echo "release $TAG 已存在，覆盖 asset 并更新说明。"', 'echo "## ococ 0.1.24 SA 实验包读数"', "echo '```'", 'cat "$B/readings.env" 2>/dev/null || echo "(readings.env 缺失)"', "echo '```'"]
PROBE_ECHO = ['echo "nproc=$(nproc)"; free -m; df -h . "$RUNNER_TEMP"; uname -a', 'echo "RUNNER_NPROC=$(nproc)"', 'echo "RUNNER_MEM_MIB=$(awk \'/MemTotal/{printf "%d", $2/1024}\' /proc/meminfo)"', 'echo "FRONTEND_SHA=$(git rev-parse HEAD)"', 'echo "BACKEND_SHA=$BACKEND_SHA"', 'echo "OCOC_SHA=$OCOC_SHA"', 'echo "BACKEND_BUILD_WALL_S=$(( $(date +%s) - start ))" >> "$B/readings.env"', 'echo "TEST_WASM_RC=$?" >> "$B/readings.env"', 'echo "TEST_WASM_RC=no-exe" >> "$B/readings.env"', 'echo "SRC_ML_COUNT=$(ls "$B/src194"/*.ml | wc -l)" >> "$B/readings.env"', 'echo "frontend rc=$rc wall=$(( $(date +%s) - start ))s"', 'echo "FRONTEND_WALL_S=$(( $(date +%s) - start ))"', 'echo "FRONTEND_MAX_RSS_KB=$(awk \'/Maximum resident/{print $6}\' "$B/frontend.time")"', 'echo "SA_BYTES=$(stat -c %s "$B/ococ.sa")"', 'echo "backend rc=$rc wall=$(( $(date +%s) - start ))s"', 'echo "BACKEND_WALL_S=$(( $(date +%s) - start ))"', 'echo "BACKEND_MAX_RSS_KB=$(awk \'/Maximum resident/{print $6}\' "$B/backend.time")"', 'echo "WASM_BYTES=$(stat -c %s "$B/ococ.wasm")"', 'echo "WASM_GZIP_BYTES=$(gzip -9 -c "$B/ococ.wasm" | wc -c)"', 'echo "GLUE_BYTES=$(stat -c %s "$B/ococ.wasm.glue.mjs")"', 'name=$(echo "$args" | tr -d \'-\')', 'echo "=== guest $args ==="', 'echo "run $args rc=$rc"', 'echo "RUN_${name}_RC=$rc" >> "$B/readings.env"', 'echo "=== guest --version (liftoff-only) ==="', 'echo "run liftoff-only rc=$rc"', 'echo "LIFTOFF_ONLY=1"', 'echo "RUN_liftoff_RC=$rc"', 'echo "=== guest --version (module probe) ==="', 'echo "run module-probe rc=$rc"', 'echo "MODULE_PROBE=1"', 'echo "RUN_module_RC=$rc"', 'echo "=== guest --version (module+liftoff) ==="', 'echo "run module+liftoff rc=$rc"', 'echo "MODULE_LIFTOFF=1"', 'echo "RUN_module_liftoff_RC=$rc"', 'echo "BROWSER_CHROME_RC=$rc" >> "$B/readings.env"', 'name=$(echo "$arg" | tr -d \'-\')', 'echo "=== browser guest $arg ==="', 'echo "BROWSER_${name}_RC=$rc" >> "$B/readings.env"', 'echo "(readings.env 缺失，无对账)" > "$B/account.txt"', 'echo "ACCOUNT_RC=$account_rc" >> "$B/account.txt"', 'echo "## ococ WASM v2 CI 探针读数"', "echo '```'", 'cat "$B/readings.env" 2>/dev/null || echo "(readings.env 缺失)"', "echo '```'", 'echo "### 对账（readings-account.py）"', "echo '```'", "echo '```'", 'echo "对照：v1 linear 204.69MiB/非零 14.1MiB/Node 峰值 RSS 399.4MiB；原生 --version 峰值 RSS 27.8MiB；v2 估算 linear 约 56MiB。"', 'echo "readings 形状完整但对账失败，响亮红"']
for label, code, want in (("ci", ci_code, CI_ECHO),
                          ("ococ-release", rel_code, REL_ECHO),
                          ("ococ-wasm-v2-probe", probe_code,
                           PROBE_ECHO)):
    got = [line.strip() for line in code.splitlines()
           if re.search(r"(^|\s|;|\|\||&&|\(|\{)"
                        r"(echo|printf)( |$)", line.strip())]
    check("%s echo/printf lines exactly (%d)" % (label, len(want)),
          got == want, repr(got))

# Invocation shape (2026-12-31): see docstring.
INVOKE_RE = re.compile(
    r"^(?:(?:dune|python3|gh|sleep|strip|sed|mkdir|cat|ls|head|"
    r"tail|xz|sha256sum|free|df|uname|git|cd|cp|chmod|apt-get|"
    r"ocamlc|node) |timeout \d|/usr/bin/time |\./|scripts/)")
CI_INVOKE = ['node --expose-gc scripts/wasm-ci/entry.test.mjs', 'node --expose-gc scripts/wasm-ci/host.test.mjs', 'node --expose-gc scripts/wasm-ci/run-mem-lib.test.mjs', 'node --expose-gc scripts/wasm-browser/ci-chrome.test.mjs', 'node --expose-gc scripts/wasm-browser/contract.test.mjs', 'node --expose-gc scripts/wasm-browser/entry.test.mjs', 'node --expose-gc scripts/wasm-browser/fetch.test.mjs', 'node --expose-gc scripts/wasm-browser/gate.test.mjs', 'node --expose-gc scripts/wasm-browser/host-glue.test.mjs', 'node --expose-gc scripts/wasm-browser/main.test.mjs', 'node --expose-gc scripts/wasm-browser/opfs-fs.test.mjs', 'node --expose-gc scripts/wasm-browser/opfs-probe.test.mjs', 'node --expose-gc scripts/wasm-browser/protocol.test.mjs', 'node --expose-gc scripts/wasm-browser/query.test.mjs', 'node --expose-gc scripts/wasm-browser/sleep.test.mjs', 'node --expose-gc scripts/wasm-browser/worker-run.test.mjs', 'ocamlc -version', 'dune --version', 'git clone --filter=blob:none https://github.com/layola13/ocaml-sci.git ../ocaml-sci-81e801c', 'cd ../ocaml-sci-81e801c', 'git checkout "$BACKEND_SHA"', 'dune build -j 2']
REL_INVOKE = ['free -m', 'df -h . "$RUNNER_TEMP"', 'uname -a', 'mkdir -p "$RUNNER_TEMP/ococ-build"', 'cat "$RUNNER_TEMP/ococ-build/readings.env"', 'ocamlc -version', 'dune --version', 'xz --version | head -1', 'git clone --filter=blob:none https://github.com/layola13/ocaml-sci.git ../ocaml-sci-81e801c', 'cd ../ocaml-sci-81e801c', 'git checkout "$BACKEND_SHA"', 'dune build -j 2', 'git rev-parse HEAD', 'dune build -j 2', 'git rev-parse HEAD', 'git clone --filter=blob:none https://github.com/layola13/ococ.git "$B/ococ"', 'cd "$B/ococ"', 'git checkout "$OCOC_SHA"', 'git rev-parse HEAD', 'mkdir -p "$B/src"', 'cp lib/*.ml "$B/src/"', 'sed \'s/Ocaml_opencode_lib\\.//g\' bin/main.ml > "$B/src/main.ml"', 'sleep 2', './compile.sh --separate --project "$B/src" -o "$B/opencode" \\', 'tail -n 5 "$B/$log.log"', 'tail -n 40 "$B/compile-default.log"', 'cat "$B/readings.env"; cat "$B/separate-line.txt"; cat "$B/fn-warnings.txt"', 'mkdir -p "$B/smoke-home"', 'head -n 5 "$B/help.out"', 'cat "$B/version.out"', 'cd "$B"', 'strip opencode', 'xz -9 -c opencode > "$ASSET"', 'sha256sum "$ASSET" > "$ASSET.sha256"', 'xz -t "$ASSET"', 'ls -l "$ASSET" "$ASSET.sha256"', 'cat readings.env', 'cat > "$B/notes.md" <<EOF', 'sha256sum -c ${ASSET}.sha256', 'xz -d ${ASSET} -c > opencode && chmod +x opencode', './opencode --help', 'cat "$B/notes.md"', 'gh release upload "$TAG" "$B/$ASSET" "$B/$ASSET.sha256" \\', 'gh release edit "$TAG" --repo "$GITHUB_REPOSITORY" \\', 'gh release create "$TAG" "$B/$ASSET" "$B/$ASSET.sha256" \\', 'gh release view "$TAG" --repo "$GITHUB_REPOSITORY" \\', 'cat "$B/readings.env" 2>/dev/null || echo "(readings.env 缺失)"', 'cat "$B/separate-line.txt" 2>/dev/null || true', 'cat "$B/fn-warnings.txt" 2>/dev/null || true']
PROBE_INVOKE = ['mkdir -p "$RUNNER_TEMP/wasm-build"', 'cat "$RUNNER_TEMP/wasm-build/readings.env"', 'ocamlc -version; dune --version', 'git clone --filter=blob:none https://github.com/layola13/ocaml-sci.git "$B/ocaml-sci"', 'cd "$B/ocaml-sci"', 'git checkout "$BACKEND_SHA"', 'dune build -j 2', 'dune build -j 2 test/test_wasm.exe || true', 'timeout 1800 ./_build/default/test/test_wasm.exe > "$B/test-wasm.log" 2>&1', 'tail -n 5 "$B/test-wasm.log"', 'dune build -j 2', 'git rev-parse HEAD', 'git clone --filter=blob:none https://github.com/layola13/ococ.git "$B/ococ"', 'git -C "$B/ococ" checkout "$OCOC_SHA"', './patches/flatten-ococ194.sh "$B/ococ" "$B/src194"', 'python3 patches/catalog-raw-194.py "$B/src194"', 'cat "$B/readings.env"', '/usr/bin/time -v -o "$B/frontend.time" \\', './compile.sh --chunks-only --project "$B/src194" -o "$B/ococ" \\', 'tail -n 10 "$B/frontend.log"', 'cat "$B/readings.env"', '/usr/bin/time -v -o "$B/backend.time" \\', 'tail -n 20 "$B/backend.log"', 'ls -l "$B"/ococ.wasm* "$B"/sa-authfs.mjs 2>/dev/null || true', 'cat "$B/readings.env"', 'scripts/wasm-ci/run-mem.mjs "$B" $args \\', 'timeout 300 node --stack-size=16384 --expose-gc --liftoff-only \\', 'scripts/wasm-ci/run-mem.mjs "$B" --version \\', 'scripts/wasm-ci/run-mem.mjs "$B" --version \\', 'scripts/wasm-ci/run-mem.mjs "$B" --version \\', 'cat "$B/readings.env"', 'mkdir -p "$S/wasm-browser" "$S/wasm-ci"', 'cp scripts/wasm-browser/*.mjs scripts/wasm-browser/index.html "$S/wasm-browser/"', 'cp scripts/wasm-ci/host.mjs "$S/wasm-ci/"', 'cp "$B/ococ.wasm" "$S/wasm-browser/ococ.wasm"', 'cp "$B/ococ.wasm.glue.mjs" "$S/wasm-browser/glue.mjs"', 'cat "$B/browser-chrome-version.log"', 'python3 -m http.server 8901 --bind 127.0.0.1 --directory "$S" > "$B/browser-server.log" 2>&1 &', 'timeout 360 node scripts/wasm-browser/ci-chrome.mjs \\', 'cat "$B/browser-$name.log"', 'cat "$B/readings.env"', 'python3 scripts/wasm-ci/readings-account.py "$B/readings.env" \\', 'cat "$B/account.txt"', 'cat "$B/readings.env" 2>/dev/null || echo "(readings.env 缺失)"', 'cat "$B/account.txt"']
for label, code, want, py_count in (
        ("ci", ci_code, CI_INVOKE, 422),
        ("ococ-release", rel_code, REL_INVOKE, 0),
        ("ococ-wasm-v2-probe", probe_code, PROBE_INVOKE, 3)):
    got = [line.strip() for line in code.splitlines()
           if INVOKE_RE.match(line.strip())]
    check("%s invocation lines exactly (%d+%d python3)"
          % (label, len(want), py_count),
          [s for s in got if label != "ci"
           or not s.startswith("python3 ")] == want
          and sum(1 for s in got
                  if s.startswith("python3 ")) == py_count,
          repr(got))


# Notes-body shape (2026-12-31): see docstring.
CI_NOTES = []
REL_NOTES = ['## 实验包：ococ 0.1.24 经 ocaml-sa 编译的 x86-64 二进制', '', '这是实验产物，不是 ococ 的正式发布，也不是 ocaml-sa 的版本发布。lion 的 ococ 0.1.24（\\`ff080bf\\`，标签 \\`v2.5.1-0.1.24\\`，${SRC_ML_COUNT} 个 .ml：lib 全量加 bin/main.ml 去掉两处 dune 命名空间前缀）在 GitHub Actions 里经 ocaml-sa（提交 \\`${GITHUB_SHA}\\`）和钉死的 bear 后端（\\`${BACKEND_SHA}\\`）全量编译，strip 后 xz -9。源码一字没改，lib 文件与 ococ 仓库字节相同。', '', '已知问题在下面写全了，包括冷启动会退出码 2 那条。拿它当日常工具之前先读完。', '', '### 这次构建的读数', '', '| 项 | 读数 |', '|---|---|', '| runner | ubuntu-24.04，${RUNNER_NPROC} 核，内存 ${RUNNER_MEM_MIB} MiB，磁盘可用 ${RUNNER_DISK_FREE_GIB} GiB |', '| 编译（成功那轮，含 .cmi、前端、后端分离汇编、链接） | ${COMPILE_FINAL_WALL_S}s |', '| 默认上限那轮 | ${COMPILE_DEFAULT_WALL_S}s |', '| 编译期间系统已用内存峰值（2 秒采样，基线 ${MEM_BASELINE_USED_MIB} MiB） | ${MEM_PEAK_USED_MIB} MiB |', '| 最大单个子进程 RSS（GNU time） | ${TIME_MAX_RSS_KB} KB |', '| 生成的 .sa | ${SA_BYTES} 字节 |', '| 二进制 / strip 后 / xz -9 后 | ${BINARY_BYTES} / ${STRIPPED_BYTES} / ${XZ_BYTES} 字节 |', '| xz 耗时 | ${XZ_WALL_S}s |', '| asset SHA256 | \\`${XZ_SHA256}\\` |', '| 解压后二进制 SHA256 | \\`${STRIPPED_SHA256}\\` |', '| \\`--version\\` | ${VERSION} |', '', '分离链接一行：\\`${SEPARATE}\\`', '', 'fn-size 警告：', '', '\\`\\`\\`', '${WARNINGS}', '\\`\\`\\`', '', '函数上限：${FN_TEXT}', '', '### 验过什么，没验什么', '', 'CI 里只跑了 \\`--help\\`（含 opencode-fast 0.1.24 字样）和 \\`--version\\`，都正常。serve 没在 CI 里验：它首跑要联网拉模型目录，runner 上的网络和缓存状态不可控，冒烟红了也分不清是谁的。', '', '本地（komodo-evidence/ococ-0.1.24-ff080bf，同一个 ococ 提交、同一套编译形状）验到的：\\`--help\\`、\\`--version\\` 正常；暖启动的 serve 3.91 秒到首页 200，回真实前端 HTML 10,152 字节，sqlite 库建了，RSS 约 99 MB。0.1.24 的深度测试还没跑，API 路由逐条、真实会话、TUI 终端驱动、sqrequest 的 TLS 指纹、长跑 RSS 和 idle CPU 都没验过。', '', '### 冷启动退出码 2（已归因，没修）', '', '全新 HOME 首跑 serve 时，本地那次进程没起来监听：依赖检查后，拉模型目录的 curl 响应（13,649,449 字节，含响应头）整份漏进服务器自己的 stdout，约 65 秒后 \\`Sys_error("Broken pipe")\\` 以退出码 2 退出，全程没监听，根路径请求是 000。目录的 Marshal 缓存和 sqlite 库在死前已落盘，所以同一个 HOME 第二次跑（暖启动）3.91 秒就 200。根因已经用最小复现差分归因了，不靠猜：6 线程并发做 Http_engine 形状的 create_process 管道捕获，原版 90/90 全对，ocaml-sa 的运行时每线程拿到别人子进程的输出、一份漏真 stdout、最后挂住——\\`with_stdio\\` 在父进程换 0/1/2、dup 靠循环，都是 Threads 之前的单线程假设。这是 ocaml-sa 的洞，不是 ococ 的；串行化 spawn 窗口的修法排在深测轮，这个包还没修它。整程序没拿原版构建的同版 ococ 对照，归因靠最小复现，这点也写明。', '', '### 已知缺口和 known-fail', '', '- 只有主二进制，没有 sqrequest。ococ 的压缩响应解压（decode_dl，dlopen brotli/zstd）在 sqrequest 里，SA 侧没做，压缩响应路径是明确缺口；sqrequest 还得和主程序同目录才找得到。', '- 零桩：全程序只有 pty.ml 两个 external（spawn_native/resize_native），都映射在原语表的真 forkpty 上，没替掉任何模块。但 pty 终端和 TUI 都没真机验过，不算通过。', '- 后端的 pipe 是 socketpair，保持双向：往读端写会成功，原版回 EBADF（test/unix 的 known-fail）。工具 fork 和管道语义可能踩。', '- 后端启动时忽略 SIGPIPE，写死管道回 EPIPE 而不是死于信号（io 的 known-fail）；ococ 自己也在 main 里忽略 SIGPIPE，这条对它影响小。Threads 里 worker 线程调 exit 会丢退出码，等后端的 exit_group 批接上；10 万层非尾递归会撞 8MiB 机器栈段错误（threads 的 known-fail）。', '- setitimer/getitimer 家族后端出口还没接，ococ 的定时路径没验。', '- 体积就这么大：strip 后约 62 MB，text 占绝大部分，288 MB 的 bss 是堆预留。xz 后约 7.8 MB，本地量过 61,695,192 到 7,810,380。', '- 运行时依赖照 ococ 自己的检查走，sqlite3 是必需的，curl、git、rg 等是可选的。二进制本身是 ld 直链的，不依赖 libc。', '', '### 用法', '', '\\`\\`\\`', 'sha256sum -c ${ASSET}.sha256', 'xz -d ${ASSET} -c > opencode && chmod +x opencode', './opencode --help', '\\`\\`\\`', '', '构建过程全在 \\`.github/workflows/ococ-release.yml\\`，workflow_dispatch 手动触发，或 SSH 推 ococ-*-sa-experimental* 标签触发，钉死的提交都在文件头里。']
PROBE_NOTES = []
for label, code, want in (("ci", ci, CI_NOTES),
                          ("ococ-release", rel, REL_NOTES),
                          ("ococ-wasm-v2-probe", probe,
                           PROBE_NOTES)):
    got = []
    inside = False
    for line in code.splitlines():
        stripped = line.strip()
        if not inside and stripped.endswith("<<EOF"):
            inside = True
            continue
        if inside and stripped == "EOF":
            inside = False
            continue
        if inside:
            got.append(stripped)
    check("%s heredoc body lines exactly (%d)"
          % (label, len(want)), got == want and not inside,
          repr(got))


# Comment shape (2026-12-31): see docstring.
CI_COMMENTS = ['# Independent referee for this compiler. The development machine gets', '# replaced often enough that "it passed locally" stopped being a', '# durable claim; CI rebuilds the toolchain and the backend from', '# pinned sources and runs the full differential gate against stock', '# OCaml 4.14.1.', '#', '# The backend commit is pinned on purpose. bear moves fast, and a CI', '# that chases his head would go red for reasons that have nothing to', '# do with the change under test. Bumping the pin is a deliberate', '# commit here, with the retest readings in the message.', '# Node 24 for the wasm-ci/wasm-browser tests below,', '# same major as the probe workflow that runs run-mem.mjs.', '# Static audits first: they read sources only (the two that', '# spawn processes run validation shapes and synthetic inputs,', '# never a build), so a drift they pin fails in seconds', '# instead of after the toolchain and backend builds.', '# ci_audit_wiring_audit keeps this list complete: a new', '# scripts/*_audit.py that is not named here goes red.', "# The gate's stock reference is 4.14.1 by claim; assert", '# it like the release/probe workflows do, so a runner', '# image OCaml bump goes red instead of silently', '# re-basing every differential reading.']
REL_COMMENTS = ['# 实验发包：把 lion 的 ococ 0.1.24 用 ocaml-sa 全量编译成 x86-64', '# 原生二进制，strip、xz、SHA256 之后传到本仓库的 GitHub Release。', '#', '# 为什么在 Actions 里编，而不是从开发机传现成的产物：', '#   1. 开发机的 fine-grained token 只注册了 api.github.com，asset 上传', '#      走 uploads.github.com，那条路没验通；Actions 里的 GITHUB_TOKEN', '#      对本仓库有 contents: write，上传是官方路。', '#   2. 开发机换得勤、内存小（本地全量是 4 核 8GB 上量出来的），', '#      CI 从钉死的源码重编，产物和读数都可复现，不依赖谁的盘。', '#', '# 钉死的东西（改任何一个都是有意的提交，不追头）：', '#   - ococ ff080bf，即标签 v2.5.1-0.1.24。lion 的 main 已经走远了，', '#     深测基线锁的是这个标签，包也必须和基线同一个提交。', '#   - 后端 81e801c，和 ci.yml 同一个 pin。两处重复是故意的：', '#     抬 pin 时两边一起改、一起看读数，别让发包悄悄跑新后端。', '#   - OCaml 4.14.1（ubuntu-24.04 的 apt 包），和 ci.yml 一样。', '#', '# FN_LIMIT 的情况如实说：ococ 有两个巨型子模块（Pty.Persistent、', '# Machine_link），一个结构项就是两千多条指令，前端拆分器目前切不开，', '# 默认上限 2000 下前端会响亮拒绝。这个 workflow 先按默认上限编一次；', '# 只有当失败原因确切是那条拆分拒绝时，才用 OCAML_SA_FN_LIMIT=4900', '# 重编（sci 2000 警告、5000 报错是故意约束，4900 在报错线内、警告', '# 照样打）。拆分落地之后第一次编译就会过，release 说明也会自动', '# 改口径，不用记得回来改这里。别的失败不重试，直接红。', '#', '# lion 在中继 63712 回了他的发法：直接 API（api.github.com 建', '# release、uploads.github.com 传 asset），前提是用户在安全连接页把', '# 同一 token 重连一次、两个主机都登记。那条路要用户动手，且产物还是', '# 开发机上的；Actions 这条不用凭证操作、从钉死源码重编，所以不换。', '# 用户哪天想直传，lion 的答复就是说明书。', '#', '# 本地读数（komodo-evidence/ococ-0.1.24-ff080bf，4 核 8GB）：', '# .cmi 34s、前端(4900) 108s、后端分离汇编链接 171s（4 jobs，', '# 326 个目标文件），产物 66,294,656 字节，strip 后 61,695,192，', '# xz -9 后 7,810,380。CI 的机器规格不猜，这个 workflow 自己打印', '# 核数、内存、磁盘，并采样编译期间的内存峰值，读数进日志、', '# step summary 和 release 说明。', '# workflow_dispatch 是正门，但开发机的 fine-grained token 没有', '# Actions 写权限，API 触发实测 403（Resource not accessible by', '# personal access token），网页上点当然可以。标签推送是第二条路：', '# SSH 推 ococ-*-sa-experimental* 标签就触发，标签名即 release 名，', '# 不用谁去改 token 权限。构建失败的话标签还在，修好删了重推即可。', '# 标签必须正好指着钉死的提交，对不上就停，不悄悄编别的。', '# compile.sh --project 吃的是一个目录顶层的 .ml/.mli。', '# ococ 的形状是 lib/ 261 个模块加 bin/main.ml，main 里只有', '# 两处 Ocaml_opencode_lib. 前缀（dune 的库命名空间），', '# 平铺之后去掉前缀即可。lib 文件一字不改，这和本地证据', '# komodo-evidence/ococ-0.1.24-ff080bf/src 的摆法逐文件相同', '# （本地核过：261 个 lib 文件字节相同，main 只差这两处前缀）。', '# 编译期间每 2 秒采样一次系统已用内存（MemTotal-MemAvailable），', '# 后端是并行的，GNU time 的 max RSS 只算最大的单个子进程，', '# 两个数都记，峰值以采样为准。', '# 解回来核一遍，压缩不是单程票。', '## 实验包：ococ 0.1.24 经 ocaml-sa 编译的 x86-64 二进制', '### 这次构建的读数', '### 验过什么，没验什么', '### 冷启动退出码 2（已归因，没修）', '### 已知缺口和 known-fail', '### 用法']
PROBE_COMMENTS = ['# WASM v2 实证探针（2026-12-30 用户定走 CI）：本机内存整天', '# 0.6-1.7GB 开不了约 3GB 构建门，照 ococ-release.yml 骨架在', '# Actions 全量编。钉死三头，不追头：', '#   前端 本分支 feat/wasm-mem-v2-20261228（标签所指提交）', '#   后端 layola13/ocaml-sci 小火车整合头 646edb7（cluster104-115', '#   重放到冻结头 3ff6aaa7 之上，glue Module 直入 cluster115）', '#   ococ layola13/ococ 194 054bc18c（与 v0.1.87 同基线）', '# 触发：fine-grained token 无 Actions 写权限，SSH 推专用标签', '# ococ-wasm-v2-probe-*；失败删标签重推。产物只传 artifact，', '# 不发 release、不动版本号。读数分 linear 跨度/非零页/Node', '# 峰值 RSS，与原生 --version 峰值 RSS 27.8MiB 对照。', '# 整合头 448/448 此前是我方未亲验，CI 亲跑补这一环；', '# 红了不挡后面的 ococ 编译读数，但如实记账。', '# v1 配方是 stage1+NO_*；整合头 structured/coalesce', '# 已打通，默认 stage4 全形 + strip-names 是下一轮口径。', '# 默认形若失败响亮红，不静默退 stage1 冒充。', '# liftoff-only 对照（2026-12-30 第三轮对账后加）：第三轮', '# 释放 Buffer 后常驻 179.3MiB、峰值 347.5MiB 发生在 main', '# 阶段、after main 常驻 259.3MiB。这段 main 期增长大概率', '# 是 tier-up 编译码缓存；liftoff-only 禁掉 tier-up 同跑', '# --version，峰值/常驻差即 tier-up 份额，wall 差是代价。', '# 不开 STREAM_PROBE，保持单变量。失败响亮红，不静默跳过。', '# MODULE_PROBE 全程流式实例化（2026-12-30 第四轮对账后', '# 预接）：compileStreaming 出 Module 直喂 glue，第一参', '# bytes|Module 形状已与小火车对齐（107776），量全程峰值', '# 对默认整文件 Buffer 路径的差。BACKEND_SHA 已抬到', '# cluster115 落地头 646edb7 并核远端（muse 107896）；', '# 这一步若红是真问题响亮红，不许删步绕过、不许', '# 静默退 Buffer 路径冒充。标记 MODULE_PROBE=1 必须写在', '# result 行之前，readings-account.py 靠它分类。', '# 组合跑 module+liftoff（2026-12-30 预接）：服务器版配方', '# 要的是两刀叠加的最低峰值路，单切两条量不出叠加是否', '# 成立、wall 代价多少。第五轮一次量齐，免再等一整轮 CI。', '# 同 module 步的 BACKEND_SHA 前提（646edb7）。标记', '# MODULE_LIFTOFF=1 写在', '# result 行之前，readings-account.py 靠它分类组合行。', '# 浏览器门上 CI（2026-12-31）：本机无 Chrome 且内存远低于', '# 构建门，BROWSER_OK 只能在这里验。staging 按 query.mjs', '# 默认形摆：wasm-browser/ococ.wasm + glue.mjs +', '# ../wasm-ci/host.mjs，静态服务无 COOP/COEP（无 SAB', '# 裁定），python http.server 给 .wasm 正确的', '# application/wasm（compileStreaming 要这个 MIME）。', '# 驱动 ci-chrome.mjs 无依赖 CDP 轮询页面判定行：', '# BROWSER_OK rc0、BROWSER_FAIL rc1、无 Chrome/CDP 坏/', '# 超时 rc2，响亮红，不静默跳过、不冒充已过。', '# 对账工具随 artifact 一起出（2026-12-30，107832 落地后接线）：', '# version/help/liftoff/module/module+liftoff 五条', '# result 行靠 LIFTOFF_ONLY/MODULE_PROBE/MODULE_LIFTOFF', '# 标记分类，', '# 手工对账易串行。readings 形状完整（有 liftoff 标记）却对账', '# 失败是真问题，响亮红；形状不完整多半是上游步先红，只记', '# ACCOUNT_RC 进 summary，不掩盖上游失败、不断 artifact 上传。']
for label, code, want in (("ci", ci, CI_COMMENTS),
                          ("ococ-release", rel, REL_COMMENTS),
                          ("ococ-wasm-v2-probe", probe,
                           PROBE_COMMENTS)):
    got = [line.strip() for line in code.splitlines()
           if line.strip().startswith("#")]
    check("%s comment lines exactly (%d)" % (label, len(want)),
          got == want, repr(got))



# Yaml-structure shape (2026-12-31): see docstring.
CI_STRUCTURE = ['name: ci', 'on:', '  push:', '    branches: [main]', '  pull_request:', 'env:', '  BACKEND_SHA: 81e801cf6f809bbcef576e6a47ba3d8b153c31bc', 'jobs:', '  gate:', '    runs-on: ubuntu-24.04', '    timeout-minutes: 60', '    steps:', '      - uses: actions/checkout@v4', '      - uses: actions/setup-node@v4', '        with:', '      - name: Static audits', '        run: |', '      - name: Install OCaml 4.14.1 and dune', '        run: |', '      - name: Build the pinned bear backend', '        run: |', '      - name: Build ocaml-sa', '        run: dune build -j 2', '      - name: Full differential gate', '        run: ./test/run_tests.sh']
REL_STRUCTURE = ['name: ococ-release', 'on:', '  push:', '    tags: ["ococ-*-sa-experimental*"]', '  workflow_dispatch:', '    inputs:', '      release_tag:', '        description: "Release tag（实验包，标 prerelease；已存在则覆盖 asset）"', '        required: true', '        default: "ococ-0.1.24-sa-experimental"', 'permissions:', '  contents: write', 'concurrency:', '  group: ococ-release', '  cancel-in-progress: false', 'env:', '  BACKEND_SHA: 81e801cf6f809bbcef576e6a47ba3d8b153c31bc', '  OCOC_SHA: ff080bfcf794142ae9da713e0fa14945eb7a9479', '  OCOC_TAG: v2.5.1-0.1.24', '  ASSET: opencode-ococ-0.1.24-ff080bf-ocaml-sa-linux-x86_64.xz', 'jobs:', '  build-and-release:', '    runs-on: ubuntu-24.04', '    timeout-minutes: 120', '    steps:', '      - uses: actions/checkout@v4', '      - name: 机器读数（不猜 runner 规格）', '        run: |', '      - name: 装 OCaml 4.14.1、dune 和打包工具', '        run: |', '      - name: 编钉死的 bear 后端', '        run: |', '      - name: 编 ocaml-sa', '        run: |', '      - name: 拉 ococ 0.1.24（ff080bf 钉死）并摆成项目目录', '        run: |', '      - name: 全量编译（默认 FN_LIMIT 先试，确切撞拆分拒绝才用 4900 重编）', '        run: |', '      - name: 冒烟（help 和 version；serve 不在 CI 里验，理由见 release 说明）', '        run: |', '      - name: strip、xz -9、SHA256', '        run: |', '      - name: 写 release 说明（读数现填，已知问题写实）', '        run: |', '      - name: 用 GITHUB_TOKEN 发 release asset', '        env:', '        run: |', '      - name: 读数进 step summary', '        if: always()', '        run: |']
PROBE_STRUCTURE = ['name: ococ-wasm-v2-probe', 'on:', '  push:', '    tags: ["ococ-wasm-v2-probe-*"]', '  workflow_dispatch:', 'permissions:', '  contents: read', 'concurrency:', '  group: ococ-wasm-v2-probe', '  cancel-in-progress: false', 'env:', '  BACKEND_SHA: 646edb7678f0a3da3a12e10515827229a2834380', '  OCOC_SHA: 054bc18c9debd03d5da9062392bb08bc07ab75b9', 'jobs:', '  build-and-run:', '    runs-on: ubuntu-24.04', '    timeout-minutes: 120', '    steps:', '      - uses: actions/checkout@v4', '      - name: 机器读数（不猜 runner 规格）', '        run: |', '      - name: 装 OCaml 4.14.1、dune、Node 24', '        run: |', '      - uses: actions/setup-node@v4', '        with:', '      - run: node --version', '      - name: 编后端整合头并亲跑 test_wasm', '        run: |', '      - name: 编 ocaml-sa 前端', '        run: |', '      - name: 拉 ococ 194 平铺+补丁+catalog', '        run: |', '      - name: 前端出整份 SA（wasm profile v2）', '        run: |', '      - name: 后端 build-wasm（整合头默认形，strip-names）', '        run: |', '      - name: Node 跑 --version 与 --help（内存三读数）', '        run: |', '      - name: Chrome 跑 --version 与 --help（BROWSER_OK 门）', '        run: |', '      - name: 读数进 step summary 并传 artifact', '        if: always()', '        run: |', '      - if: always()', '        uses: actions/upload-artifact@v4', '        with:']
for label, code, want, blanks in (("ci", ci, CI_STRUCTURE, 8),
                                  ("ococ-release", rel,
                                   REL_STRUCTURE, 36),
                                  ("ococ-wasm-v2-probe", probe,
                                   PROBE_STRUCTURE, 15)):
    got = []
    inside = False
    for line in code.splitlines():
        stripped = line.strip()
        if not inside and stripped.endswith("<<EOF"):
            inside = True
            continue
        if inside:
            if stripped == "EOF":
                inside = False
            continue
        if not stripped or stripped.startswith("#"):
            continue
        if len(line) - len(line.lstrip(" ")) <= 8:
            got.append(line)
    check("%s yaml structure lines exactly (%d), blank %d, "
          "no trailing ws/tab/CR, one final newline"
          % (label, len(want), blanks),
          got == want and not inside
          and sum(1 for l in code.splitlines()
                  if not l.strip()) == blanks
          and all(l == l.rstrip() for l in code.splitlines())
          and "\t" not in code and "\r" not in code
          and code.endswith("\n")
          and not code.endswith("\n\n"),
          repr(got))

check("README scripts index lists this audit",
      "scripts/workflow_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/workflow_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
