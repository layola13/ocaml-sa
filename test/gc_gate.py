#!/usr/bin/env python3
"""Runtime root discipline, checked mechanically.

A hand-written runtime function may skip its own shadow frame only
while it allocates at most once and never runs user code, because
then the caller's frame already holds its arguments. This gate reads
the runtime SA out of bin/main.ml and refuses any function that
breaks that shape without pushing a frame, so the next person who
adds a second allocation to a helper gets told here instead of
finding a dangling pointer in a stress run.

Allocation is counted transitively through runtime helpers that
allocate (ocaml_bytes_alloc, ocaml_raw_pair and friends), one call
counting as the callee's own count. The collector itself and the
bounce constructor are exempt by name: the collector never allocates
OCaml blocks, and make_bounce roots the buffer through GC state
before its second allocation.
"""
import re, sys
from pathlib import Path

src = Path(sys.argv[1]).read_text() if len(sys.argv) > 1 else \
    (Path(__file__).parent.parent / "bin" / "main.ml").read_text()
runtime = src[src.index("let runtime = {|"):src.index("\n|}\n", src.index("let runtime = {|"))]
funcs = {}
for m in re.finditer(r"^@(\w+)\([^)]*\) -> [^:]+:\n(.*?)(?=^@\w+\(|^@const |\Z)",
                     runtime, re.M | re.S):
    funcs[m.group(1)] = "\n".join(l for l in m.group(2).splitlines()
                                   if not l.strip().startswith("//"))

# raw_desc/open/seek and their callers hold two allocations in
# mutually exclusive branches, one per path, with scalar arguments.
# ocaml_thr_entry holds no unrooted value across its apply: the thunk
# lives in the descriptor the marker scans, the bounce in GC state,
# and the argument is unit.
EXEMPT = {"ocaml_make_bounce", "ocaml_raw_desc", "ocaml_raw_open",
          "ocaml_raw_seek", "ocaml_raw_getcwd", "ocaml_raw_exe",
          "ocaml_thr_entry",
          # ocaml_apply is only the exact-call fast path now: it
          # allocates nothing itself, the caller's frame holds the
          # closure and argument registers for the indirect call,
          # and everything that allocates lives in
          # ocaml_apply_general, which carries the frame and is
          # checked below like anything else.
          "ocaml_apply",
          # ocaml_run_bounce is the same pickup as ocaml_apply's
          # L_FBOUNCE, for a direct call whose callee tail-bounced:
          # it allocates nothing itself, the bounce buffer roots
          # the pending closure (word 1) and the argument area up
          # to the count for the whole handoff, and
          # ocaml_apply_general carries the frame from there.
          "ocaml_run_bounce",
          # ocaml_uname_field allocates on mutually exclusive paths
          # and holds no heap register across any of them: the path
          # string is dead the moment it is bounced off the heap,
          # the /proc read lands in a stack buffer, and the result
          # string is built from that buffer after the last call
          # that could collect.
          "ocaml_uname_field"}
USER_CODE = {"ocaml_apply", "ocaml_apply_general", "ocaml_lazy_force", "call_indirect"}

def direct(body):
    return re.findall(r"call @(\w+)", body) + (["call_indirect"] if "call_indirect" in body else [])

allocs = {}
def count(name, seen):
    if name in ("ocaml_alloc", "ocaml_alloc_st"):
        return 1
    if name in allocs:
        return allocs[name]
    if name not in funcs or name in seen:
        return 0
    n = 0
    for c in direct(funcs[name]):
        if c.startswith("ocaml_gc_"):
            continue
        n += count(c, seen | {name})
    allocs[name] = n
    return n

bad = []
for name, body in sorted(funcs.items()):
    if name.startswith("ocaml_gc_") or name in ("ocaml_alloc", "ocaml_alloc_st") or name in EXEMPT:
        continue
    calls = direct(body)
    n = sum(count(c, {name}) for c in calls if not c.startswith("ocaml_gc_"))
    user = [c for c in calls if c in USER_CODE]
    # ocaml_apply_general writes its frame out against the state pointer
    # it already holds (L_FRAME, restored by storing the frame
    # back into st+40).
    frame = "ocaml_gc_shadow_push" in body or "L_FRAME:" in body
    # A loop makes one textual allocation many, so a back-edge plus
    # any allocation counts as allocating twice.
    loop = False
    for j in re.findall(r"jmp (L_\w+)", body):
        if j + ":" in body and body.index(j + ":") < body.rindex("jmp " + j):
            region = body[body.index(j + ":"):body.rindex("jmp " + j)]
            if any(count(c, {name}) for c in direct(region)
                   if not c.startswith("ocaml_gc_")):
                loop = True
    if (n >= 2 or (n >= 1 and loop) or user) and not frame:
        bad.append(f"{name}: {n} allocation(s){', loop' if loop else ''}"
                   f"{', runs ' + '/'.join(user) if user else ''}, no shadow frame")
    if frame and "ocaml_gc_shadow_restore" not in body and "store st+40, fr" not in body:
        bad.append(f"{name}: pushes a shadow frame and never restores it")

# Blocking IO must never show the kernel a heap address. Between
# ocaml_thr_release and ocaml_thr_acquire another thread may collect,
# and a moving collector would leave the kernel writing into
# from-space; so every pointer argument an external call sees in
# that window has to be a machine-stack slot, the per-thread bounce
# scratch, an address derived from one of those by a constant, or a
# constant. The check is textual and deliberately strict -- no
# ocaml_* call at all inside the window, and no allocation between a
# bounce and the syscall or copy that finishes it, because an
# allocation can run a finaliser whose own IO would reuse the
# scratch. A new blocking site gets audited by existing, which is
# the point: the inventory of twenty sites was a snapshot, this is
# the rule.
io_sites = io_ptrs = 0
for name, body in sorted(funcs.items()):
    offheap = set()
    released = False
    bounced = False      # scratch holds bytes nobody may disturb
    for raw in body.splitlines():
        line = raw.strip()
        m = re.match(r"(\w+) = stack_alloc \d+", line)
        if m:
            offheap.add(m.group(1))
        m = re.match(r"(\w+) = call @ocaml_io_(scratch|bounce_out)\(", line)
        if m:
            # A snapshot going out is dead once the syscall returns;
            # a read buffer stays live until the copy home.
            offheap.add(m.group(1))
            bounced = "out" if m.group(2) == "bounce_out" else "in"
        m = re.match(r"(\w+) = add (\w+), -?\d+$", line)
        if m and m.group(2) in offheap:
            offheap.add(m.group(1))
        for callee, args in re.findall(r"call @(\w+)\(([^)]*)\)", line):
            if callee == "ocaml_thr_release":
                if released:
                    bad.append(f"{name}: release inside a released window")
                released = True; io_sites += 1
                continue
            if callee == "ocaml_thr_acquire":
                if not released:
                    bad.append(f"{name}: acquire without a release")
                released = False
                if bounced == "out":
                    bounced = False
                continue
            if released:
                if callee.startswith("ocaml_"):
                    bad.append(f"{name}: calls {callee} with the runtime lock dropped")
                for a in args.split(","):
                    a = a.strip()
                    if a.startswith("&"):
                        io_ptrs += 1
                        v = a[1:]
                        if v not in offheap and not v.isupper():
                            bad.append(f"{name}: {callee} sees &{v} while the lock is "
                                       f"dropped, and {v} is neither a stack slot "
                                       f"nor the bounce scratch")
            elif bounced and callee not in ("ocaml_io_bounce_in", "ocaml_io_scratch_done",
                                           "ocaml_io_scratch", "ocaml_io_bounce_out"):
                if count(callee, {name}) or callee in USER_CODE:
                    bad.append(f"{name}: {callee} can allocate or run user code "
                               f"while the bounce scratch is live")
            if callee in ("ocaml_io_bounce_in", "ocaml_io_scratch_done"):
                bounced = False
    if released:
        bad.append(f"{name}: released window never re-acquires")

if bad:
    print("gc root gate FAILED:")
    for b in bad:
        print(" ", b)
    sys.exit(1)
print(f"gc root gate: {len(funcs)} runtime functions, frame discipline holds; "
      f"{io_sites} blocking windows, {io_ptrs} pointer arguments, all off the heap")
