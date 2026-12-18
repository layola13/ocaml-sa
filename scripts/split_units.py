#!/usr/bin/env python3
"""Separate assembly and linking, one object per unit.

The frontend still compiles the whole program, and that is a
deliberate choice rather than a stage we have not reached. The
scale probe (komodo-evidence/ococ-scale) put the wall in two later
places: build-asm charges by function count and the charge per
function rises, and `as` on a single 2.78M-line file already took
1,323 MiB, which extrapolates past this machine for the full
target. The frontend, by contrast, was 26 s of CPU and 409 MiB for
87 modules. So the cut goes exactly where the cost is: after
dead-code elimination, before the backend. Everything semantic
stays whole-program and therefore stays exact.

What that buys, item by item, because these were the open questions:

- Global slots. Every module-level value is a numbered word in the
  shared buffer, allocated by one counter in the frontend. The
  splitter never renumbers anything, so a slot offset in a unit
  file means what it meant in the whole file. The buffer size is
  already baked into ocaml_make_bounce.
- Exception identifiers. Builtins live at fixed offsets that main
  fills in, a unit's exceptions live in global slots (or in
  closure captures, which are heap words), and local exceptions
  draw from the identifier counter in the buffer at run time. None
  of that is a link-time symbol, so none of it can disagree between
  objects.
- DCE roots. Elimination runs first, on the whole program, with
  main as the root, exactly as it does for a single file. There is
  no per-unit root set to get wrong and nothing conservative to
  apologise for: the units together contain precisely the functions
  the single file contained, and the splitter checks that partition
  before it writes anything.

Why the SA splits so cleanly is worth stating, since it is a
property of the generated code and not of this script. A generated
function never calls another generated function by name. Closures
name their code through a vtable const, cross-module values are
slot loads, and the only direct calls are to the hand-written
runtime, to declared externs, and (from main) to init chunks. A
unit file therefore needs extern declarations for the runtime
helpers it calls, for the init chunks main calls, and for vtable
targets that landed in another chunk. Consts travel with whichever
chunk references them and may repeat across objects: a string const
is copied into the heap on every use and a vtable is only ever read
through ocaml_code_of, so neither address escapes and duplicates
cannot be observed.

Ownership comes from the init chunks. Each unit's inits reach their
own closures through vtables, and those closures reach the ones
nested inside them, so a walk from the inits attributes every
generated function to a unit. The walk is not load-bearing for
correctness -- any partition would link, because vtables carry
extern declarations for foreign targets -- which is what makes it
safe to cut a large unit further by size, and safe to keep going
when a function turns out to be shared or orphaned. Those cases
are recorded in the manifest instead of being silently absorbed.

The one place this has to know about the backend's output is the
prelude. build-asm has no object mode: every .s carries the heap
allocator, _start when main is present, an implementation for each
declared builtin extern, a loud exit-99 stub for each extern it does
not know, and .data/.bss for the heap and every sa_std table, almost
all of it under local labels. Linking those as they stand would give
each object its own heap, its own modstate table and its own errno,
which is the kind of wrong that runs. So the runtime object keeps
the whole prelude (it declares every extern the program declared,
which reproduces the single file's prelude), the stubs come out
everywhere -- a stub for an init chunk is a local definition that
would shadow the real one in another object -- the builtin labels
the program uses become global, and every other object keeps only
its functions and its read-only consts. Direct calls need one more
line of glue: the backend calls an extern by its bare name and
defines a function as sa_f_<name>, so each object aliases the bare
name of every function it defines.

Every assumption above is guarded at build time rather than
trusted. A chunk whose kept assembly references a local label the
strip removed (SA `alloc` would do it, by reaching for the heap
allocator), a builtin extern the runtime prelude did not define, a
prelude that validates code pointers against its own text bounds,
or a partition that loses a function all stop the build with the
name that tripped them. The proper fix is an object mode in the
backend, and docs/SEPLINK.md writes that ask down; until it exists,
loud and checked beats waiting.

usage: split_units.py PROG.sa --backend PATH --out PROG
                      [--dir DIR] [--jobs N] [--budget-lines N]
                      [--budget-funcs N] [--stats]
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys
import time

IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
CALL_REF = re.compile(r"\bcall @(%s)" % IDENT)
AMP_REF = re.compile(r"&(%s)" % IDENT)


def die(msg):
    sys.stderr.write("ocaml-sa: separate: %s\n" % msg)
    sys.exit(1)


# ---------- the SA parse, mirroring bin/dce.ml ----------

class Item:
    __slots__ = ("kind", "name", "trivia", "head", "body", "order")

    def __init__(self, kind, name, trivia, head, order):
        self.kind, self.name, self.trivia, self.head = kind, name, trivia, head
        self.body = []
        self.order = order

    def text(self):
        return "\n".join(self.trivia + [self.head] + self.body)

    def lines(self):
        return 1 + len(self.body)


def parse(sa):
    """Items in order, trivia attached to the item it precedes.

    Same rules as the DCE parse, because this script reads DCE's
    output and two parsers disagreeing about where a comment belongs
    is a silly way to lose one. Anything that is not an extern, a
    const or a function definition stops the build: the frontend
    does not emit it today, and if it starts to, someone has to
    decide which object it belongs in rather than have this script
    guess.
    """
    items, pending, cur, preamble = [], [], None, None
    for line in sa.split("\n"):
        if line == "" or line.startswith("//") or line.strip() == "":
            pending.append(line)
            continue
        if line.startswith("@"):
            m = re.match(r"@(extern |const |ffi_wrapper )?(%s)" % IDENT, line)
            if not m:
                die("top-level line I cannot place: %r" % line[:120])
            kind = (m.group(1) or "func").strip()
            name = m.group(2)
            if kind == "ffi_wrapper":
                # Bear's thread entry wrapper: a function with a body,
                # placed by its name like any other, which puts it in
                # the runtime object beside the scheduler.
                kind = "func"
            if kind == "func" and not re.match(r"@(ffi_wrapper )?%s\(" % IDENT, line):
                die("top-level form I cannot place: %r" % line[:120])
            trivia, pending = pending, []
            if preamble is None:
                preamble, trivia = trivia, []
            cur = Item(kind, name, trivia, line, len(items))
            items.append(cur)
        elif cur is not None:
            cur.body.extend(pending)
            pending = []
            cur.body.append(line)
        else:
            die("line before any item: %r" % line[:120])
    return preamble or [], items


def references(item, const_names):
    """Direct calls and const addresses, which is all a body can name.

    `&name` also spells the address of a local register in extern
    calls, so a name counts as a const only when the program defines
    a const by that name. Calls inside comments would count too, and
    that direction is safe: it can only add an extern declaration or
    a const copy that nothing uses.
    """
    calls, consts = set(), set()
    for line in item.body:
        if "call @" in line:
            calls.update(CALL_REF.findall(line))
        if "&" in line:
            consts.update(n for n in AMP_REF.findall(line)
                          if n in const_names)
    return calls, consts


# ---------- the partition ----------

def partition(items, budget_lines, budget_funcs):
    funcs = {it.name: it for it in items if it.kind == "func"}
    consts = {it.name: it for it in items if it.kind == "const"}
    externs = {it.name: it for it in items if it.kind == "extern"}
    if len(funcs) + len(consts) + len(externs) != len(items):
        die("duplicate top-level names in the .sa; the frontend's counters "
            "should make that impossible")
    if "main" not in funcs:
        die("no @main in the .sa, so there is nothing to link around")
    vt = {}
    for name, it in consts.items():
        m = re.search(r"vtable \{ call = @(%s) \}" % IDENT, it.head)
        if m:
            if m.group(1) not in funcs:
                die("vtable %s names %s, which the program does not define"
                    % (name, m.group(1)))
            vt[name] = m.group(1)
    refs = {n: references(it, consts) for n, it in funcs.items()}
    for name, (calls, _) in refs.items():
        for c in calls:
            if c not in funcs and c not in externs:
                die("%s calls @%s, which is neither defined nor declared"
                    % (name, c))

    # Segment functions are main's own bookkeeping, not a unit: the
    # scale section moves initialization calls into
    # ocaml_init_segment_N when main would grow past its gate, and
    # the init-name regex would otherwise read "segment" as a unit
    # name and give main's calls their own object. They ride with
    # the runtime, beside the main that calls them, and name the
    # init chunks they call through externs like main does.
    segments = [it for it in items if it.kind == "func"
                and re.match(r"ocaml_init_segment_\d+$", it.name)]
    inits = [it for it in items
             if it.kind == "func" and re.match(r"ocaml_init_.+_\d+$", it.name)
             and it not in segments]
    hand = [it for it in items if it.kind == "func"
            and not it.name.startswith(("ocaml_fn_", "ocaml_init_"))
            and it.name != "main"] + segments
    # A unit owns its init chunks and everything they reach through
    # vtables. Init names carry a global counter as the last field,
    # so the unit is everything before it, digits in unit names
    # included.
    units, order, owner, notes = {}, [], {}, []
    for it in inits:
        unit = re.match(r"ocaml_init_(.+)_\d+$", it.name).group(1)
        if unit not in units:
            units[unit] = []
            order.append(unit)
    for unit in order:
        stack = [it.name for it in inits
                 if re.match(r"ocaml_init_(.+)_\d+$", it.name).group(1) == unit]
        while stack:
            name = stack.pop()
            if name in owner:
                if owner[name] != unit:
                    notes.append("%s is reachable from %s and %s; it stays "
                                 "in %s and the other unit names it through "
                                 "an extern vtable" % (name, owner[name], unit,
                                                       owner[name]))
                continue
            owner[name] = unit
            for c in refs[name][1]:
                target = vt.get(c)
                if target and target.startswith("ocaml_fn_"):
                    stack.append(target)
    orphans = [n for n in funcs if n.startswith("ocaml_fn_") and n not in owner]
    if orphans:
        # DCE kept them, so something reaches them that is not an
        # init chunk -- main building a closure directly would do
        # it. They get their own unit rather than a guess.
        units["Ocaml_sa_shared"] = []
        order.append("Ocaml_sa_shared")
        for n in orphans:
            owner[n] = "Ocaml_sa_shared"
        notes.append("%d generated functions are not reachable from any "
                     "init chunk; they went into Ocaml_sa_shared (%s)"
                     % (len(orphans), ", ".join(sorted(orphans)[:5])))
    for name, unit in owner.items():
        units[unit].append(funcs[name])

    chunks = [{"name": "runtime", "unit": None, "runtime": True,
               "funcs": hand + [funcs["main"]]}]
    for unit in order:
        owned = sorted(units[unit], key=lambda it: it.order)
        # A unit is the natural object, but a data module can be
        # 7,681 functions on its own and the backend's per-function
        # charge rises, so size gets the last word. Cutting inside a
        # unit costs nothing semantically, for the vtable reason
        # above.
        parts, cur, cur_lines = [], [], 0
        for it in owned:
            if cur and (cur_lines + it.lines() > budget_lines
                        or len(cur) >= budget_funcs):
                parts.append(cur)
                cur, cur_lines = [], 0
            cur.append(it)
            cur_lines += it.lines()
        if cur:
            parts.append(cur)
        for i, part in enumerate(parts):
            name = unit if len(parts) == 1 else "%s.part%d" % (unit, i + 1)
            chunks.append({"name": name, "unit": unit, "runtime": False,
                           "funcs": part})
    seen = [it.name for ch in chunks for it in ch["funcs"]]
    if sorted(seen) != sorted(funcs):
        die("the partition lost or duplicated functions (%d placed, %d in "
            "the program); refusing to link a program that is not the one "
            "DCE produced" % (len(seen), len(funcs)))
    return chunks, funcs, consts, externs, vt, refs, notes


def chunk_sa(chunk, preamble, funcs, consts, externs, vt, refs):
    local = {it.name for it in chunk["funcs"]}
    wanted_consts, foreign, used_externs = set(), set(), set()
    for it in chunk["funcs"]:
        calls, cs = refs[it.name]
        wanted_consts |= cs
        for c in calls:
            if c in externs:
                used_externs.add(c)
            elif c not in local:
                foreign.add(c)
    for c in wanted_consts:
        target = vt.get(c)
        if target and target not in local:
            foreign.add(target)
    if chunk["runtime"]:
        # Every extern the program declared, not just the ones the
        # runtime calls: the backend emits a builtin because it was
        # declared, and this object is where all of them live.
        used_externs = set(externs)
    out = []
    out.append("// %s, split from the whole-program .sa after DCE by "
               "scripts/split_units.py" % chunk["name"])
    out.extend(preamble)
    for name in sorted(used_externs, key=lambda n: externs[n].order):
        out.append(externs[name].head)
    for name in sorted(foreign, key=lambda n: funcs[n].order):
        head = funcs[name].head
        if not head.endswith(":"):
            die("function header without its colon: %r" % head[:120])
        # The definition's own header, so the signature cannot drift
        # from the body in the other object.
        out.append("@extern " + head[1:-1])
    out.append("")
    for name in sorted(wanted_consts, key=lambda n: consts[n].order):
        out.append(consts[name].head)
    for it in chunk["funcs"]:
        out.append("")
        out.append(it.text())
    return "\n".join(out) + "\n", sorted(foreign), sorted(wanted_consts)


# ---------- the assembly: one prelude, and the glue ----------

STUB = re.compile(r"^# ocaml-sci stub for extern (%s):" % IDENT)


def strip_stubs(lines):
    """Remove the backend's exit-99 stubs for externs it does not know.

    In a single file they are a loud failure for a missing runtime.
    Across objects a stub is a local definition of, say,
    ocaml_init_Json_41, and the call in main would bind to it instead
    of to the real init in Json's object. Removing them turns a
    genuinely missing symbol into a linker error, which is louder
    and earlier.
    """
    out, removed, i = [], [], 0
    while i < len(lines):
        m = STUB.match(lines[i]) if lines[i].startswith("#") else None
        if not m:
            out.append(lines[i])
            i += 1
            continue
        removed.append(m.group(1))
        i += 1
        # The label and its body, up to the next label or directive at
        # column zero. Written against the shape rather than a line
        # count, so a backend that adds a diagnostic to its stub does
        # not leave half of one behind.
        if i < len(lines) and re.match(r"^%s:" % IDENT, lines[i]):
            i += 1
        while i < len(lines) and (lines[i].startswith("    ")
                                  and not lines[i].startswith("    .")):
            i += 1
    return out, removed


LABEL = re.compile(r"^(\.?%s):" % IDENT)
STRING_LIT = re.compile(r'"(?:\\.|[^"\\])*"')
LOCAL_REF = re.compile(r"(\.L[A-Za-z0-9_.]+)")


def defined_labels(lines):
    # A label sits at column zero and carries a colon; most of the
    # twelve million lines are indented instructions, and asking the
    # regex about each one was a measurable part of the build.
    out = set()
    for l in lines:
        if l and l[0] not in " \t#" and ":" in l:
            m = LABEL.match(l)
            if m:
                out.add(m.group(1))
    return out


def check_local_refs(name, lines):
    defined = defined_labels(lines)
    missing = set()
    for l in lines:
        # Only a line that spells .L can reference a local label.
        # The first version stripped string literals out of every
        # line with a regex, which on ococ was 42s of Python running
        # under the GIL inside the worker threads -- serial work
        # hiding inside the parallel phase, and most of the gap
        # between the summed backend+as work and the wall clock.
        if ".L" not in l or l.lstrip().startswith("#"):
            continue
        # String data is not a reference: an exception named
        # Deep.Lost puts ".Lost" inside an .ascii, and the first
        # version of this guard refused the program for it.
        if '"' in l:
            l = STRING_LIT.sub('""', l)
        for ref in LOCAL_REF.findall(l):
            if ref not in defined:
                missing.add(ref)
    if missing:
        die("%s references local labels the prelude strip removed (%s). "
            "Some instruction shape reaches for a backend helper -- SA "
            "`alloc` and the heap allocator are the known pair -- and "
            "that helper has to become a real symbol before this program "
            "can link separately. docs/SEPLINK.md has the ask."
            % (name, ", ".join(sorted(missing)[:8])))


def finish_asm(chunk, text, extern_names):
    lines = text.split("\n")
    lines, stubs = strip_stubs(lines)
    glue = []
    if chunk["runtime"]:
        # The prelude stays whole. Two checks before it does: it must
        # define every builtin the program declared, and it must not
        # validate code pointers against its own text, because a
        # unit's functions are not inside those bounds. sa_task_spawn
        # is the backend helper that does that today, and threads are
        # the reason to keep watching it.
        if any("sa_text_end]" in l or "sa_text_begin]" in l for l in lines):
            die("the runtime prelude checks code pointers against "
                "sa_text_begin/sa_text_end, which cover only the runtime "
                "object once units link separately. That check needs "
                "linker-provided bounds or none at all; see "
                "docs/SEPLINK.md.")
        defined = defined_labels(lines)
        missing = [n for n in extern_names if n not in defined]
        if missing:
            die("the backend defines no builtin for %s, so the single "
                "file would have carried an exit-99 stub. Separate "
                "linking refuses to invent one."
                % ", ".join(sorted(missing)))
        glue.append("# builtins the units call by bare name")
        for n in sorted(extern_names):
            glue.append("    .globl %s" % n)
        kept = lines
    else:
        start = next((i for i, l in enumerate(lines)
                      if l.startswith("    .globl sa_f_")), None)
        data = next((i for i, l in enumerate(lines)
                     if l.strip() == ".section .data"), None)
        if start is None or data is None or data < start:
            die("%s: the backend's .s no longer has the shape this script "
                "strips (functions under .globl sa_f_, then .rodata, then "
                ".section .data). Read the new output before trusting a "
                "guess." % chunk["name"])
        head = [l for l in lines[:start]
                if l.startswith("# generated") or ".intel_syntax" in l
                or l.strip() == ".text"]
        kept = head + lines[start:data]
        check_local_refs(chunk["name"], kept)
    # Bare-name aliases: the backend calls an extern as `ocaml_alloc`
    # and defines the function as `sa_f_ocaml_alloc`.
    glue.append("# bare names for the functions this object defines")
    glue.append("    .text")
    for it in chunk["funcs"]:
        if it.name == "main":
            continue
        glue.append("    .globl %s" % it.name)
        glue.append("    .set %s, sa_f_%s" % (it.name, it.name))
    return "\n".join(kept + glue) + "\n", stubs


# ---------- driving the backend, as, and ld ----------

def run(cmd, **kw):
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        sys.stderr.write(r.stdout + r.stderr)
        die("%s failed with %d" % (" ".join(cmd[:3]), r.returncode))
    if r.stderr:
        sys.stderr.write(r.stderr)
    return time.time() - t0


def chunk_digest(sa_path, stamp):
    # Content addressing, honestly scoped. The unit cache keeps
    # names unit-scoped, so a chunk whose units didn't move really
    # does come out byte-identical, and this catches it for the
    # price of one hash of a file we just wrote.
    return hashlib.sha256(open(sa_path, "rb").read()
                          + stamp.encode()).hexdigest()


def chunk_cached(sa_path, digest):
    o_path = sa_path[:-3] + ".o"
    stamp_path = sa_path[:-3] + ".stamp"
    return (not os.environ.get("OCAML_SA_NO_CACHE")
            and os.path.exists(o_path) and os.path.exists(stamp_path)
            and open(stamp_path).read().strip() == digest)


BATCH_LINE = re.compile(
    r"build-asm batch files=(\d+) jobs=(\d+) cache_hits=(\d+) "
    r"misses=(\d+) failures=(\d+) total=([0-9.]+)s")
FILE_LINE = re.compile(r"^\[timing\] build-asm load_parse=.* total=([0-9.]+)s")


def run_backend_batch(backend, paths, jobs, cache_dir):
    """Every stale chunk through one backend invocation.

    bear's batch mode (9449e68, in the f8a20a0 pin) forks its own
    pool over the file list and caches each unit's .s on a digest
    of its dependency manifest -- the source, any import closure
    or sidecar, the link and mode flags, the fn-size thresholds,
    the environment that steers emission, and a fingerprint of
    the backend executable itself, so a rebuilt backend can't
    serve its predecessor's output. Our own .o cache above still
    catches the common rebuild before this runs at all, which
    leaves the backend cache the cases the .o stamp can't see: a
    chunk that returns to an earlier text after an edit is
    reverted, a units directory that was deleted while the
    project build directory kept its cache, and chunks two
    builds happen to share. Paths arrive longest first and the
    pool takes them in order, so the scheduling this script used
    to do itself survives the move.

    --timing is on so the summary can say hits and misses instead
    of guessing, and the per-file totals sum to the backend work
    the batch wall hides. Profile and timing lines don't reach
    the terminal; everything else does, fn-size warnings above
    all, because those are the backend telling the user something
    true about their program.

    Direct .o emission is U1 in this pin (25bb4f0): a parser, an
    instruction ADT and shape classification behind SA_OBJ_STATS,
    observation only, and only in --object mode. There's nothing
    to switch on here yet, and this script doesn't pretend
    otherwise; the batch pool and the cache are the parts bear
    has shipped that a build can use, and the encoder will land
    behind the same invocation.
    """
    if not paths:
        return {"wall_s": 0.0, "work_s": 0.0, "hits": 0, "misses": 0,
                "files": 0}
    cmd = [backend, "build-asm", "--timing", "--jobs", str(jobs)]
    if cache_dir and not os.environ.get("OCAML_SA_NO_CACHE"):
        cmd += ["--cache-dir", cache_dir]
    cmd += paths
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True)
    wall = time.time() - t0
    hits = misses = 0
    work = 0.0
    seen_batch = False
    rest = []
    for line in r.stderr.splitlines():
        m = BATCH_LINE.search(line)
        if m:
            seen_batch = True
            hits, misses = int(m.group(3)), int(m.group(4))
            continue
        m = FILE_LINE.match(line)
        if m:
            work += float(m.group(1))
            continue
        if line.startswith(("[timing]", "[profile]")):
            continue
        rest.append(line)
    if rest:
        sys.stderr.write("\n".join(rest) + "\n")
    if r.returncode != 0:
        sys.stderr.write(r.stdout)
        die("backend batch of %d chunks failed with %d; the "
            "diagnostics above name the units" % (len(paths), r.returncode))
    if not seen_batch:
        die("the backend printed no batch summary, so it predates "
            "bear's batch mode (9449e68). The pin is f8a20a0; point "
            "OCAML_SCI at a backend at least that new, or at none.")
    return {"wall_s": wall, "work_s": work, "hits": hits,
            "misses": misses, "files": len(paths)}


def finish_chunk(job):
    chunk, sa_path, extern_names, digest = job
    s_path = sa_path[:-3] + ".s"
    o_path = sa_path[:-3] + ".o"
    stamp_path = sa_path[:-3] + ".stamp"
    t0 = time.time()
    text = open(s_path).read()
    finished, stubs = finish_asm(chunk, text, extern_names)
    chunk["finish_s"] = time.time() - t0
    open(s_path, "w").write(finished)
    chunk["stubs_removed"] = stubs
    chunk["asm_lines"] = finished.count("\n")
    t_as = run(["as", "-o", o_path, s_path])
    open(stamp_path, "w").write(digest + "\n")
    return chunk["name"], t_as, False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sa")
    ap.add_argument("--backend", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dir")
    ap.add_argument("--backend-cache-dir",
                    help="bear's batch content cache; defaults to "
                         "<units>/.backend-cache")
    ap.add_argument("--jobs", type=int,
                    default=int(os.environ.get("OCAML_SA_JOBS", "0")) or None)
    ap.add_argument("--budget-lines", type=int,
                    default=int(os.environ.get("OCAML_SA_UNIT_LINES", "60000")))
    ap.add_argument("--budget-funcs", type=int,
                    default=int(os.environ.get("OCAML_SA_UNIT_FUNCS", "800")))
    ap.add_argument("--stats", action="store_true",
                    default=bool(os.environ.get("OCAML_SA_SEPARATE_STATS")))
    a = ap.parse_args()
    jobs = a.jobs or min(4, os.cpu_count() or 1)
    directory = a.dir or (a.out + ".units")
    os.makedirs(directory, exist_ok=True)
    t0 = time.time()
    # Early cutoff at the .sa: the same SA, the same backend and the
    # same budgets already produced this binary, so re-splitting
    # five million lines to discover every chunk is cached is work
    # with a known answer. A comment-only edit lands here, because
    # the frontend's output does not move.
    st0 = os.stat(a.backend)
    sa_digest = hashlib.sha256(open(a.sa, "rb").read()).hexdigest()
    build_stamp = "%s %s %d %d %d %d" % (
        sa_digest, a.backend, st0.st_size, int(st0.st_mtime),
        a.budget_lines, a.budget_funcs)
    stamp_path = os.path.join(directory, ".build-stamp")
    if (os.path.exists(a.out) and os.path.exists(stamp_path)
            and open(stamp_path).read().strip() == build_stamp
            and not os.environ.get("OCAML_SA_NO_CACHE")):
        # The manifest describes the last build, so it says cached
        # rather than keeping the cold run's timings as if they just
        # happened again.
        manifest_path = os.path.join(directory, "manifest.json")
        if os.path.exists(manifest_path):
            doc = json.load(open(manifest_path))
            for ch in doc.get("chunks", []):
                ch["cached"] = True
            doc["split_s"] = 0.0
            doc["ld_s"] = 0.0
            doc["total_s"] = round(time.time() - t0, 3)
            json.dump(doc, open(manifest_path, "w"), indent=1)
        if a.stats:
            sys.stderr.write(
                "ocaml-sa: separate: .sa digest unchanged; %s is "
                "already this build (%.2fs)\n" % (a.out, time.time() - t0))
        return
    preamble, items = parse(open(a.sa).read())
    chunks, funcs, consts, externs, vt, refs, notes = partition(
        items, a.budget_lines, a.budget_funcs)
    st = os.stat(a.backend)
    stamp = "%s %d %d %s" % (a.backend, st.st_size, int(st.st_mtime),
                             os.path.basename(__file__))
    manifest, work = [], []
    for ch in chunks:
        text, foreign, cs = chunk_sa(ch, preamble, funcs, consts, externs,
                                     vt, refs)
        path = os.path.join(directory, ch["name"] + ".sa")
        if not os.path.exists(path) or open(path).read() != text:
            open(path, "w").write(text)
        ch.update(sa=path, foreign=foreign, consts=cs,
                  sa_lines=text.count("\n"))
        work.append((ch, path, list(externs), stamp))
    t_split = time.time() - t0
    # Longest first. Chunk order is unit order, and the biggest
    # chunks (Cli, Tui_app, Server_handlers) sit at the end of it,
    # so the old schedule saved its longest jobs for the tail. The
    # backend's fork pool takes its file list in order, so this
    # sort is still the schedule.
    work.sort(key=lambda w: -w[0]["sa_lines"])
    stale, results = [], {}
    for ch, path, extern_names, stamp in work:
        digest = chunk_digest(path, stamp)
        if chunk_cached(path, digest):
            results[ch["name"]] = (0.0, True)
        else:
            stale.append((ch, path, extern_names, digest))
    backend_batch = run_backend_batch(
        a.backend, [w[1] for w in stale], jobs,
        a.backend_cache_dir or os.path.join(directory, ".backend-cache"))
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        results.update(dict((r[0], r[1:])
                            for r in pool.map(finish_chunk, stale)))
    objects = [ch["sa"][:-3] + ".o" for ch in chunks]
    t_ld = run(["ld", "-o", a.out] + objects)
    open(stamp_path, "w").write(build_stamp + "\n")
    for ch in chunks:
        ta, cached = results[ch["name"]]
        manifest.append({
            "name": ch["name"], "unit": ch["unit"], "runtime": ch["runtime"],
            "functions": len(ch["funcs"]),
            "inits": [it.name for it in ch["funcs"]
                      if it.name.startswith("ocaml_init_")
                      and not re.match(r"ocaml_init_segment_\d+$", it.name)],
            "segments": [it.name for it in ch["funcs"]
                         if re.match(r"ocaml_init_segment_\d+$", it.name)],
            "sa_lines": ch["sa_lines"], "asm_lines": ch.get("asm_lines"),
            "consts": len(ch["consts"]), "foreign": ch["foreign"],
            # No per-chunk backend time any more: one batch
            # invocation doesn't attribute its pool's wall to
            # files, and inventing a share would be worse than
            # saying so. The batch totals live at the top level.
            "backend_s": None, "as_s": round(ta, 3),
            "finish_s": round(ch.get("finish_s", 0.0), 3),
            "cached": cached, "stubs_removed": ch.get("stubs_removed", []),
        })
    doc = {"source": os.path.basename(a.sa),
           "budget_lines": a.budget_lines, "budget_funcs": a.budget_funcs,
           "jobs": jobs, "notes": notes, "chunks": manifest,
           "split_s": round(t_split, 3), "ld_s": round(t_ld, 3),
           "backend_batch": {k: (round(v, 3) if isinstance(v, float) else v)
                             for k, v in backend_batch.items()},
           "total_s": round(time.time() - t0, 3)}
    json.dump(doc, open(os.path.join(directory, "manifest.json"), "w"),
              indent=1)
    for n in notes:
        sys.stderr.write("ocaml-sa: separate: %s\n" % n)
    if a.stats:
        biggest = max(manifest, key=lambda m: m["sa_lines"])
        sys.stderr.write(
            "ocaml-sa: separate: %d objects (%d units), %d functions, "
            "biggest chunk %s at %d .sa lines / %d functions, split %.2fs, "
            "backend batch %.2fs wall / %.2fs of work (%d files, "
            "%d cache hits, %d misses), finish %.2fs, as %.2fs, "
            "ld %.2fs, wall %.2fs on %d jobs, %d chunks cached\n"
            % (len(manifest), len({m["unit"] for m in manifest if m["unit"]}),
               sum(m["functions"] for m in manifest), biggest["name"],
               biggest["sa_lines"], biggest["functions"], t_split,
               backend_batch["wall_s"], backend_batch["work_s"],
               backend_batch["files"], backend_batch["hits"],
               backend_batch["misses"],
               sum(m["finish_s"] for m in manifest),
               sum(m["as_s"] for m in manifest), t_ld, doc["total_s"], jobs,
               sum(1 for m in manifest if m["cached"])))


if __name__ == "__main__":
    main()
