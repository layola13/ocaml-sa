#!/usr/bin/env python3
"""Runtime root discipline, checked mechanically.

The old rule was about staying alive: a hand-written runtime
function could skip its own shadow frame while it allocated at
most once and never ran user code, because the caller's frame
already held its arguments. A moving collector makes that rule
insufficient rather than wrong -- the caller's slot gets updated,
the register the helper arrived with does not -- so this gate now
checks both halves. The frame check below is the old one, and the
stale check after it replays may-stale over every runtime function
that can collect: a value register used after a collection point,
with no re-read from a frame (or a fresh definition) in between,
is refused here instead of becoming an occasional read of an old
object in a stress run.

Allocation is counted transitively through runtime helpers that
allocate (ocaml_bytes_alloc, ocaml_raw_pair and friends), one call
counting as the callee's own count. The collector itself and the
bounce constructor are exempt by name from the frame count: the
collector never allocates OCaml blocks, and make_bounce's buffer is
its own mmap off the heap, registered in GC state before the shared
empty array is allocated into it. The stale check still covers it.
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

# An empty or gutted extraction must fail loudly, not pass: with
# zero functions every rule below holds vacuously and the gate
# printed success over nothing (red probe 2026-12-31).  The floor
# sits far under the real runtime (342 functions) and the core
# names pin that the extraction found the runtime it claims to
# check, so a drifted marker or regex says so instead of going
# green.
if len(funcs) < 100 or not {"ocaml_alloc", "ocaml_gc_collect",
                            "ocaml_apply"} <= set(funcs):
    print("gc root gate FAILED: only %d runtime functions extracted "
          "(core present: %s); the gate checked nothing"
          % (len(funcs), sorted({"ocaml_alloc", "ocaml_gc_collect",
                                  "ocaml_apply"} & set(funcs))))
    sys.exit(1)

# The floor above only refuses a gutted extraction. A drifted
# marker or regex that still finds a third of the runtime passed
# green over the rest (red probe 2026-12-31: 123 of 342 functions
# extracted, gate rc0), and an orphan VALUES entry for a function
# that no longer exists was silently ignored. So the roster is
# pinned exactly: adding or removing a runtime function, a
# collecting function, or a blocking window updates these counts
# in the same change, and the drift says so instead of shrinking
# the gate. EXPECTED_COLLECTING and EXPECTED_BLOCKING_WINDOWS are
# checked where those counts are known, below.
EXPECTED_FUNCTIONS = 342
EXPECTED_COLLECTING = 108
EXPECTED_BLOCKING_WINDOWS = 20
if len(funcs) != EXPECTED_FUNCTIONS:
    print("gc root gate FAILED: %d runtime functions extracted, "
          "expected %d; the runtime roster drifted or the "
          "extraction shrank" % (len(funcs), EXPECTED_FUNCTIONS))
    sys.exit(1)

# raw_desc/open/seek and their callers hold two allocations in
# mutually exclusive branches, one per path, with scalar arguments.
# ocaml_thr_entry holds no unrooted value across its apply: the thunk
# is loaded from the descriptor after the wait, ocaml_thr_mark scans
# the owner's thunk as well as everybody else's, and the apply copies
# what it needs into its own frame before anything can collect.
EXEMPT = {"ocaml_make_bounce", "ocaml_raw_desc", "ocaml_raw_open",
          "ocaml_raw_seek", "ocaml_raw_getcwd", "ocaml_raw_exe",
          "ocaml_thr_entry",
          # ocaml_apply is only the exact-call fast path now: it
          # allocates nothing itself, and no collection point sits
          # between the caller filling its argument buffer and the
          # callee mirroring those parameters into its own frame
          # (a generated entry does that before its tick, the
          # runtime's closures before they run anything). That
          # absence is the licence, not the caller's frame, and
          # everything that allocates lives in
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

if io_sites != EXPECTED_BLOCKING_WINDOWS:
    bad.append(f"{io_sites} blocking windows found, expected "
               f"{EXPECTED_BLOCKING_WINDOWS}; the blocking roster "
               f"drifted or the extraction shrank")

# --- the stale check -------------------------------------------------
#
# Collection points are the calls that can collect, run user code, or
# let another thread do either: allocation, an explicit collection,
# a dropped runtime lock, a park, a tick, a yield, and the indirect
# call into generated code, plus everything that reaches one of
# those transitively. Shadow pushes, scratch bounces, memmove and
# the externs collect nothing -- the lock is held, so nobody else
# can either.
#
# VALUES names, per collecting function, the registers that can hold
# an OCaml value or an address into the heap. Everything else is a
# scalar or an off-heap address (the bounce, IO scratch, a
# descriptor, a stack buffer, a code pointer), and those do not
# move. The table is the audit, and two rules keep it honest: a
# function that can collect and has no entry is refused, so a new
# helper cannot slip in unaudited, and the result of a value-
# returning call (or a load out of a shadow frame) must be in the
# entry, so the commonest omission is caught mechanically. A float's
# bit pattern is deliberately never in the table -- it is a scalar,
# and the sites that split a word into value-or-bits rename the bits
# arm so the two kinds never share a name.
#
# What this cannot see is a bare address stored in off-heap scratch
# and loaded back fresh-looking. The Marshal reader's object table
# and parent stack are a registered root region now (the scratch
# hangs on st+976 and both collectors rewrite the slots), and the
# collector's own mark stack and registries are rewritten by the
# collector itself. The reader's input, atoms and error bytes live
# only in its frame.
COLLECTS = {"ocaml_alloc_st", "ocaml_gc_collect", "ocaml_thr_release",
            "ocaml_thr_park", "ocaml_thr_tick", "ocaml_thr_yield_now"}
may = set(COLLECTS) | {n for n, b in funcs.items() if "call_indirect" in b}
grew = True
while grew:
    grew = False
    for n, b in funcs.items():
        if n not in may and any(c in may for c in re.findall(r"call @(\w+)", b)):
            may.add(n); grew = True

# Calls whose result is a value. ocaml_gc_shadow_push answers a
# shadow address and the stat/tag/length family answers scalars, so
# they are not here.
VALUE_CALLS = {"ocaml_alloc", "ocaml_alloc_st", "ocaml_bytes_alloc",
               "ocaml_bytes_alloc_checked",
               "ocaml_apply", "ocaml_apply_general", "ocaml_run_bounce",
               "ocaml_lazy_force", "ocaml_lazy_closure",
               "ocaml_lazy_from_val", "ocaml_lazy_map",
               "ocaml_lazy_map_val", "ocaml_ephe_some", "ocaml_ephe_copy",
               "ocaml_raw_pair", "ocaml_raw_desc", "ocaml_raw_cstr",
               "ocaml_str_of_const", "ocaml_array_make", "ocaml_array_sub",
               "ocaml_u_stat_block"}

def V(*names):
    return set(names)

VALUES = {
    # The collector and the scheduler themselves: state, descriptors
    # and scalars, plus the block the allocator is handing out, which
    # is re-tried after every collection on the slow path.
    "ocaml_gc_collect": V(), "ocaml_gc_collect_now": V(),
    "ocaml_gc_pressure": V(), "ocaml_thr_park": V(),
    "ocaml_thr_release": V(), "ocaml_thr_tick": V(),
    "ocaml_thr_yield_now": V(), "ocaml_alloc": V("r"),
    "ocaml_alloc_st": V("p", "c"), "ocaml_bytes_alloc": V("s"),
    "ocaml_alloc_major": V("r"), "ocaml_bytes_alloc2": V("s"),
    "ocaml_bytes_alloc_checked": V("s"),
    "ocaml_gc_minor_now": V(), "ocaml_gc_major_now": V(),
    "ocaml_gc_major_slice_now": V(),
    "ocaml_gc_run_pending": V("clos", "arg", "r"),
    "ocaml_signal_poll": V("clos", "arg"),
    "ocaml_thr_entry": V("thunk", "res"),
    "ocaml_thr_token": V("p"),
    "ocaml_ephe_create": V("e"), "ocaml_ephe_some": V("v", "b"),
    "ocaml_ephe_copy": V("v", "b"), "ocaml_ephe_get": V("e", "v", "r"),
    # Scalar in, a fresh block of tagged ints or bytes out.
    "ocaml_sigprocmask": V("a"), "ocaml_sigpending": V("a"),
    "ocaml_itimer": V("a"), "ocaml_bytes_make": V("s"),
    "ocaml_i64_to_string": V("s"), "ocaml_string_of_float_bits": V("s"),
    "ocaml_random_seed": V("a"), "ocaml_u_pipe": V("a"),
    "ocaml_u_pair": V("a"), "ocaml_u_ids": V("a"),
    "ocaml_u_raw_enter": V("a"), "ocaml_u_waitpid": V("a"),
    "ocaml_u_sockopt_int": V("a"), "ocaml_u_fsync": V(),
    "ocaml_u_sleep_ns": V(), "ocaml_u_lockf": V(),
    "ocaml_str_of_const": V("s"), "ocaml_raw_cstr": V("s"),
    "ocaml_raw_desc": V("s", "s2"), "ocaml_raw_getcwd": V("s"),
    "ocaml_raw_exe": V("s"), "ocaml_u_stat_block": V("a"),
    "ocaml_lit_string": V("v"), "ocaml_lit_string_h": V("v"),
    "ocaml_lit_float": V("v"),
    "ocaml_lit_sized": V("v"),
    "ocaml_str_cat": V("a", "b", "s"), "ocaml_str_copy": V("a", "s"),
    "ocaml_str_sub": V("a", "s"), "ocaml_raw_pair": V("a", "p"),
    "ocaml_digest_to_hex": V("d", "r"), "ocaml_digest_from_hex": V("s", "r"),
    "ocaml_getenv": V("name", "s"), "ocaml_md5_string": V("s", "d"),
    # Blocking IO. The bytes block is re-read from the frame after
    # the window; paths and hosts are dead once they are bounced off
    # the heap, and the spawn family hands its strings to an extern
    # with the lock held and builds its result from scalars.
    "ocaml_raw_read": V("buf", "buf2"), "ocaml_raw_write": V("buf"),
    "ocaml_raw_open": V("path", "pr"), "ocaml_raw_seek": V("p"),
    "ocaml_uname_field": V("m", "path", "s", "e"),
    "ocaml_raw_argv": V("a", "s"),
    "ocaml_raw_readdir": V("path", "a0", "p0", "a", "s", "pr"),
    "ocaml_raw_command": V("cmd"),
    "ocaml_u_stat": V("path", "a0", "p0", "a", "p"),
    "ocaml_u_fstat": V("a0", "p0", "a", "p"),
    "ocaml_u_path_str": V("path", "s0", "p0", "s", "p"),
    "ocaml_u_spawn": V("argv", "arg0", "s", "a"),
    "ocaml_pty_spawn": V("file", "argv", "cwd", "str", "a"),
    "ocaml_pty_read": V("buf", "buf2", "a"), "ocaml_pty_write": V("buf", "a"),
    "ocaml_pty_op": V("a"), "ocaml_u_epoll": V("fds", "wants", "a"),
    "ocaml_u_tcp_listen": V("host", "a"),
    "ocaml_u_tcp_connect": V("host", "a"),
    "ocaml_u_unix_listen": V("host", "a"),
    "ocaml_u_unix_connect": V("host", "a"),
    "ocaml_u_accept": V("peer", "a", "p", "peer2"),
    "ocaml_u_peek": V("buf", "buf2"),
    "ocaml_u_resolve": V("host", "a", "s", "pr"),
    # Arrays and lists. w in array_make is rebuilt after the
    # allocation from the frame or from the bits, never carried
    # across it; cur and tail in list_append have slots of their own.
    "ocaml_array_make": V("v", "w", "a", "e"),
    "ocaml_array_sub": V("a", "r", "e"),
    "ocaml_array_sub_checked": V("a", "r"),
    "ocaml_array_append": V("a", "b", "r", "e"),
    "ocaml_array_concat": V("l0", "l", "a", "a2", "r", "e"),
    "ocaml_array_matrix": V("v", "e", "res", "row"),
    "ocaml_list_append": V("a", "b", "cur", "head", "tail", "cell", "v"),
    "ocaml_array_get_word": V("a", "v", "b"),
    "ocaml_array_maybe_float": V("a", "v", "r", "b"),
    "ocaml_array_create_float": V("a", "e"),
    # The trampoline. src0 is the arguments' arriving address --
    # stack, bounce or heap -- and it is in the table because the
    # loop may only touch it before the tick; args and complete are
    # shadow or bounce addresses and stay true.
    "ocaml_make_bounce": V("e"),
    "ocaml_apply": V("clos0", "args0", "fsup", "fraw", "fres", "clos", "args", "r", "fv"),
    "ocaml_run_bounce": V("clos", "args", "r"),
    "ocaml_apply_general": V("clos", "src0", "supplied", "newsup",
                             "newclos", "rem", "res", "raw"),
    "ocaml_lazy_map_fn": V("clos", "fn", "src", "v", "r"),
    "ocaml_lazy_closure": V("a", "b", "supplied", "c"),
    "ocaml_lazy_force": V("v", "clos", "hole", "res", "e", "again", "r"),
    "ocaml_lazy_from_val": V("v", "f"),
    "ocaml_lazy_map": V("fn", "src", "clos", "s"),
    "ocaml_lazy_map_val": V("fn", "src", "s", "v", "r", "w"),
    # Marshal. The writer allocates once, at the end, and touches
    # only scratch after it. The reader's hv is fresh on every arm
    # that reaches the delivery; at, bb and errb come out of the
    # frame. b is the parent block loaded from the scratch stack --
    # fresh as a register, and the stack itself is the root region
    # the minor collector's section registers.
    "ocaml_marshal_out": V("v0", "v", "fv", "outb"),
    "ocaml_marshal_in": V("buf", "atoms", "errb", "hv", "at", "bb", "b", "root"),
    # Crypto seams. aes_gcm roots key/nonce/aad/data/out in its
    # frame across both allocations and re-reads them after the
    # output block lands; mode, the lengths and the status are
    # scalars, olenp is a stack slot. ecdsa allocates only the
    # answer pair, after the inputs are dead; valid/st are scalars
    # and validp is a stack slot.
    "ocaml_aes_gcm_sa": V("key", "nonce", "aad", "data", "out", "pair"),
    "ocaml_ecdsa_p256_verify_sa": V("pk", "msg", "sig", "pair"),
    "ocaml_ecdsa_p384_verify_sa": V("pk", "msg", "sig", "pair"),
    "ocaml_x25519_sa": V("scalar", "u", "out", "pair"),
}

# The collecting roster is pinned like the function roster, and
# VALUES must name exactly that roster: a missing entry is refused
# in the loop below, and an orphan entry -- a function renamed or
# deleted, its audit left behind -- is refused here instead of
# silently auditing nothing (red probe 2026-12-31).
if len(may & set(funcs)) != EXPECTED_COLLECTING:
    bad.append(f"{len(may & set(funcs))} functions can collect, "
               f"expected {EXPECTED_COLLECTING}; the collecting "
               f"roster drifted or the extraction shrank")
for name in sorted(set(VALUES) - (may & set(funcs))):
    bad.append(f"{name}: VALUES entry in gc_gate.py but no such "
               f"collecting runtime function; the audit is orphaned")

stale_sites = 0
for name in sorted(may & set(funcs)):
    if name not in VALUES:
        bad.append(f"{name}: can collect and has no VALUES entry in "
                   f"gc_gate.py, so nobody has audited which of its "
                   f"registers hold values")
        continue
    values = VALUES[name]
    body = funcs[name]
    # Blocks in textual order; a block with no terminator falls into
    # the next one, the way the SA reads.
    blocks, order = {}, []
    cur = None
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"(L_\w+):$", line)
        if m:
            cur = m.group(1); blocks[cur] = []; order.append(cur)
        elif cur is not None:
            blocks[cur].append(line)
    if not order:
        continue
    def succs(i, lines):
        for line in reversed(lines):
            m = re.match(r"br \w+ -> (L_\w+), (L_\w+)$", line)
            if m:
                return [m.group(1), m.group(2)]
            m = re.match(r"jmp (L_\w+)$", line)
            if m:
                return [m.group(1)]
            if line.startswith("return"):
                return []
            break
        return order[i + 1:i + 2]
    # Forward may-stale: a collection point stales every value
    # register but its own result, any other definition freshens
    # its register, and a block entry takes the union of its
    # predecessors. Loops are why this iterates.
    entry = {b: set() for b in order}
    reported = set()
    for _ in range(len(order) + 2):
        changed = False
        for i, bname in enumerate(order):
            stale = set(entry[bname])
            for line in blocks[bname]:
                if line.startswith("!"):
                    continue
                m = re.match(r"(\w+) = (.*)$", line)
                dest, rest = (m.group(1), m.group(2)) if m else (None, line)
                callee = re.search(r"call @(\w+)", rest)
                callee = callee.group(1) if callee else None
                if dest and callee in VALUE_CALLS and dest not in values:
                    reported.add(f"{name}: {dest} holds the value "
                                 f"{callee} answered and is not in VALUES")
                if dest and re.match(r"load fr[+-]", rest) and dest not in values:
                    reported.add(f"{name}: {dest} is loaded out of the "
                                 f"shadow frame and is not in VALUES")
                if dest and "call_indirect" in rest and dest not in values:
                    reported.add(f"{name}: {dest} holds a callee's result "
                                 f"and is not in VALUES")
                for tok in set(re.findall(r"[A-Za-z_]\w*", rest)) & values:
                    if tok in stale:
                        reported.add(f"{name}: {tok} is used stale in "
                                     f"{bname} ({line}); a collection "
                                     f"point ran since it was defined and "
                                     f"nothing re-read it from a frame")
                if callee in may or "call_indirect" in rest:
                    stale = set(values)
                if dest:
                    stale.discard(dest)
            for sname in succs(i, blocks[bname]):
                if sname in entry and not stale <= entry[sname]:
                    entry[sname] |= stale; changed = True
        if not changed:
            break
    stale_sites += sum(1 for lines in blocks.values() for line in lines
                       if (m := re.search(r"call @(\w+)", line)) and m.group(1) in may
                       or "call_indirect" in line)
    bad.extend(sorted(reported))


if bad:
    print("gc root gate FAILED:")
    for b in bad:
        print(" ", b)
    sys.exit(1)
print(f"gc root gate: {len(funcs)} runtime functions, frame discipline holds; "
      f"{io_sites} blocking windows, {io_ptrs} pointer arguments, all off the heap; "
      f"{len(may & set(funcs))} functions can collect, {stale_sites} collection "
      f"points, no value register used stale")
