#!/usr/bin/env python3
"""Dead-code elimination, tested where it could be wrong.

A pass that deletes code has one failure mode that matters: deleting
something live, which the program then notices as a crash or as a
different answer. The corpus already runs everything with
elimination on, because it is the default, so this file does not
repeat that. It aims at the shapes the analysis reasons about
explicitly -- closures that only exist inside blocks, functors and
first-class packages, exception identifiers and their counter,
initialization effects, outlined data, loops that must not be
called pure -- and it checks both directions: the program matches
stock 4.14.1, and the code that should be gone is gone. A pass that
kept everything would pass the first half alone.

Structural checks read the .sa the build left behind. They look for
names the source chose, since generated function names carry the
display name of the binding they came from.
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work", "dce")
os.makedirs(WORK, exist_ok=True)

# The case roster is pinned: deleting a case must fail loudly,
# not shrink the gate to fewer shapes that still read green.
EXPECTED_CASES = 15

CASES = {
    # A dead function and everything only it mentioned.
    "dead_fn": ("""
let dead_helper x = x * 3 + 1
let dead_caller x = dead_helper (dead_helper x)
let live x = x + 1
let () = print_int (live 41); print_newline ()
""", ["dead_caller", "dead_helper"], []),
    # Initialization effects are effects, even when nobody reads the
    # value. Stock runs them, so we run them.
    "init_effect": ("""
let unused = (print_endline "effect ran"; 17)
let also_unused = List.map (fun x -> print_int x; x) [1; 2; 3]
let () = print_endline " main"
""", [], []),
    # A closure that only exists inside a block, called through a
    # list, partially applied, and bounced in tail position.
    "closures_in_blocks": ("""
let fs = [ (fun x -> x + 1); (fun x -> x * 2); (fun x -> x - 3) ]
let dead_fs = [ (fun x -> x * 99) ]
let add a b = a + b
let rec loop n f = if n = 0 then f 0 else loop (n - 1) (fun x -> f (x + 1))
let () =
  let v = List.fold_left (fun a f -> f a) 10 fs in
  print_int (v + add 5 6 + loop 1000 (fun x -> x));
  print_newline ()
""", [], []),
    # A functor application keeps its whole result, because the
    # result is a block and the block is live. The unused functor
    # beside it should go.
    "functors": ("""
module type S = sig val x : int val f : int -> int end
module F (X : S) = struct
  let y = X.f X.x
  let g n = X.f (n + y)
  let unused_in_result n = n * 7
end
module Dead (X : S) = struct let z = X.x * 12345 end
module A = struct let x = 3 let f n = n * 10 end
module B = F (A)
let () = print_int (B.g 1); print_newline ()
""", [], []),
    # First-class packages materialize every exported field, so the
    # exports stay; the point is that the program still works.
    "first_class": ("""
module type S = sig val x : int val f : int -> int end
module M = struct let x = 4 let f n = n + x let hidden = 99 end
let packed = (module M : S)
let () =
  let module N = (val packed) in
  print_int (N.f N.x); print_newline ()
""", [], []),
    # Map and Set through the vendored functors, with most of the
    # library unused around them.
    "map_set": ("""
module M = Map.Make (String)
module S = Set.Make (Int)
let () =
  let m = M.add "b" 2 (M.add "a" 1 M.empty) in
  let s = S.add 3 (S.add 1 S.empty) in
  print_int (M.find "a" m + M.find "b" m + S.cardinal s + List.length [0]);
  print_newline ()
""", [], []),
    # Exceptions: a dead declaration between live ones, local
    # exceptions, re-raising, and an uncaught-shaped handler chain.
    # The identifier counter is a root, so live identifiers keep the
    # numbers they would have had.
    "exceptions": ("""
exception Live_a of int
exception Dead_one of string
exception Live_b
let maker () =
  let exception Local of int in
  ((fun () -> raise (Local 5)), (fun f -> try f () with Local n -> n))
let () =
  let raise_it, catch = maker () in
  let a = try raise (Live_a 3) with Live_a n -> n in
  let b = try raise Live_b with Live_b -> 4 in
  print_int (a + b + catch raise_it); print_newline ()
""", [], ["+40,"]),
    # Recursive modules and lazy streams: blocks filled in after the
    # closures that mention them, suspensions that force themselves
    # through a sibling.
    "rec_lazy": ("""
module rec A : sig val f : int -> int end = struct
  let f n = if n = 0 then 0 else B.g (n - 1) + 1
end
and B : sig val g : int -> int end = struct
  let g n = if n = 0 then 0 else A.f (n - 1) + 1
end
let rec nats n = Seq.Cons (n, fun () -> nats (n + 1))
let () =
  print_int (A.f 10 + List.length (List.of_seq (Seq.take 5 (fun () -> nats 0))));
  print_newline ()
""", [], []),
    # Pure data nobody reads should vanish, outlined helpers and
    # consts together; data built by a call stays, because the call
    # is an effect until someone proves otherwise.
    "dead_data": ("""
let table = [ "deadliteral_one"; "deadliteral_two"; "deadliteral_three" ]
let big = List.init 3 (fun i -> i)
let () = print_endline "data"
""", ["deadliteral_one", "deadliteral_three"], []),
    # at_exit, the shared empty array, argv and buffered output: the
    # runtime roots main reaches without the program naming them.
    "runtime_roots": ("""
let () =
  at_exit (fun () -> print_endline "at exit");
  let a = [||] and b = Array.make 0 1 in
  print_string (if a == b then "same empty " else "different ");
  print_int (Array.length Sys.argv); print_newline ()
""", [], []),
    # A loop is not pure, however little it does. This one
    # terminates, so the test can run it; what it locks is that the
    # outlined body with a backward jump keeps its call.
    "loop_not_pure": ("""
let counted =
  let n = ref 0 in
  let big = [1;2;3;4;5;6;7;8;9;10;11;12;13;14;15;16;17;18;19;20] in
  List.iter (fun x -> n := !n + x) big;
  !n
let () = print_endline "loop ran or not, output is the same"
""", [], []),
    # The three roots that arrived after this pass was written, each
    # with a dead helper beside it so the check runs both ways.
    # Marshal closures carry a raw code address, so a closure the
    # program can write is one it references statically and the
    # vtable edge already keeps it; shared structure and a marshalled
    # exception (whose identity stock also does not restore) ride
    # along. A finaliser closure is an argument to a call, and the
    # weak array is a slot somebody loads, so both stay by the
    # ordinary rules -- the point of the case is that the collector
    # still finds them after everything around them went. Unix is
    # externs and runtime helpers, kept whole or not at all.
    "marshal_closure": ("""
exception Live_exn of int
exception Dead_exn of string
let dead_marshal_helper x = x * 12345
let f x = x * 2 + 1
let () =
  let s = Marshal.to_string f [Marshal.Closures] in
  let g = (Marshal.from_string s 0 : int -> int) in
  let shared = [1;2;3] in
  let s2 = Marshal.to_string (shared, shared) [] in
  let a, b = (Marshal.from_string s2 0 : int list * int list) in
  let s3 = Marshal.to_string (Live_exn 7) [] in
  let e = (Marshal.from_string s3 0 : exn) in
  let n = match e with Live_exn n -> n | _ -> -1 in
  Printf.printf "%d %b %d %d\n" (g 20) (a == b) (List.length a) n
""", ["dead_marshal_helper"], []),
    "weak_finalise": ("""
let dead_weak_helper x = x + 9999
let w = Weak.create 2
let register () =
  let drop = String.make 50 'd' in
  Weak.set w 1 (Some drop);
  Gc.finalise (fun _ -> print_endline "finalised") drop
let () =
  let keep = String.make 50 'k' in
  Weak.set w 0 (Some keep);
  register ();
  Gc.full_major ();
  Gc.full_major ();
  Printf.printf "keep=%b drop=%b len=%d\n"
    (Weak.check w 0) (Weak.check w 1) (String.length keep)
""", ["dead_weak_helper"], []),
    # A closure is an address-of, one vtable load and a block now,
    # with no helper call between them. The address-of line had to
    # become pure before the emitter could write it: as a root it
    # would have survived a dead closure and held the dead function
    # alive behind its vtable, so a dead local closure and a dead
    # recursive pair have to vanish with their code here. (A dead
    # table large enough to outline was the other shape I wanted,
    # and it survives on the old compiler too -- the tick's store
    # and call keep a part helper from counting as pure -- so it
    # cannot lock this change and is not claimed for it. The
    # closure-target walk that follows the vtable register through
    # its load is held instead by the ococ census in the evidence:
    # the same functions survive elimination as before, bar the
    # helper that no longer exists.)
    "dead_closure_local": ("""
let live x =
  let dead_local_closure y = y * 31337 + x in
  let also_dead = (fun y -> dead_local_closure y + 1) in
  let _ = also_dead in
  x + 1
let rec dead_rec_a n = if n = 0 then 0 else dead_rec_b (n - 1)
and dead_rec_b n = if n = 0 then 1 else dead_rec_a (n - 1)
let () = print_int (live 41); print_newline ()
""", ["dead_local_closure", "dead_rec_a", "dead_rec_b"], ["&VT_"]),
    "unix_roots": ("""
let dead_unix_helper x = x - 7777
let () =
  let r, w = Unix.pipe () in
  let n = Unix.write_substring w "pipe-ok" 0 7 in
  Unix.close w;
  let buf = Bytes.create 16 in
  let m = Unix.read r buf 0 16 in
  Unix.close r;
  Printf.printf "%d %d %s pid=%b\n" n m (Bytes.sub_string buf 0 m)
    (Unix.getpid () > 0)
""", ["dead_unix_helper"], []),
}


MIRROR = re.compile(r"^    store v_sh\+(\d+), ")
TOP = re.compile(r"^    v_sht = add v_sh, (\d+)$")


DEF = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*) = (.*)$")
CALL = re.compile(r"call @([A-Za-z0-9_]+)")
REG = re.compile(r"\b(v_[A-Za-z0-9_]+|t\d+)\b")
MIRROR_REG = re.compile(r"^store v_sh\+(\d+), ([A-Za-z_][A-Za-z0-9_]*)$")
RELOAD_REG = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_]*) = load v_sh\+(\d+)$")


def check_shadow_reuse(name, func, body, fails):
    """No mirror store lands on a root a collection still needs.

    Slot reuse lets registers whose lifetimes never overlap share a
    slot, and a colouring bug there does not crash -- it quietly
    stops rooting a live value, which only shows once the collector
    reuses the block. So this replays the classifier's own question
    on the emitted text, independently: one backward walk of the
    control-flow graph carrying live and danger sets, where danger
    means a call ahead can still catch the register mattering (live
    after the call, an operand of it, or stored into v_ab with
    a call ahead; shadow pushes and sa_math_ externs do not
    collect). At every mirror store, no other register in danger
    just after the store may mirror to the same slot. The emitted
    danger sets can only be smaller than the classifier's, since
    everything after the colouring deletes lines, so a correct
    colouring passes and a clobbered root fails here rather than
    under a collection. Returns how many slots several registers
    share, so the caller can insist reuse actually happened."""
    n = len(body)
    labels = {}
    kind = [None] * n
    mslot = [-1] * n
    mreg = [None] * n
    defn = [None] * n
    ops = [()] * n
    collects = [False] * n
    argbuf = [False] * n
    targets = [()] * n
    slot_of = {}
    regs_of = {}
    for k, line in enumerate(body):
        if line.endswith(":") and " " not in line:
            kind[k] = "label"
            labels[line[:-1]] = k
            continue
        m = MIRROR_REG.match(line)
        if m:
            kind[k] = "mirror"
            mslot[k] = int(m.group(1)) // 8
            mreg[k] = m.group(2)
            if slot_of.setdefault(mreg[k], mslot[k]) != mslot[k]:
                fails.append(f"{name}: {func} mirrors {mreg[k]} to two slots")
            regs_of.setdefault(mslot[k], set()).add(mreg[k])
            continue
        m = RELOAD_REG.match(line)
        if m and m.group(1) != "v_sh":
            kind[k] = "reload"
            mreg[k] = m.group(1)
            mslot[k] = int(m.group(2)) // 8
            continue
        if line.startswith("jmp "):
            kind[k] = "jmp"
            targets[k] = (line[4:].strip(),)
            continue
        if line.startswith("br "):
            kind[k] = "br"
            cond, _, tg = line[3:].partition("->")
            targets[k] = tuple(t.strip() for t in tg.split(","))
            ops[k] = tuple(REG.findall(cond))
            continue
        if line == "return" or line.startswith("return "):
            kind[k] = "return"
            ops[k] = tuple(REG.findall(line))
            continue
        kind[k] = "op"
        rhs = line
        m = DEF.match(line)
        if m:
            defn[k], rhs = m.group(1), m.group(2)
        ops[k] = tuple(set(REG.findall(rhs)))
        cm = CALL.search(line)
        if cm:
            fn = cm.group(1)
            collects[k] = fn not in ("ocaml_gc_shadow_push",
                                     "ocaml_gc_shadow_push_st",
                                     "ocaml_modify_st") \
                and not fn.startswith("sa_math_")
        elif "call_indirect " in line or rhs.startswith("call "):
            collects[k] = True
        argbuf[k] = line.startswith("store v_ab+")
    for k in range(n):
        if kind[k] == "reload":
            if mreg[k] not in slot_of:
                fails.append(f"{name}: {func} reloads {mreg[k]}, "
                             "which nothing mirrors")
            elif slot_of[mreg[k]] != mslot[k]:
                fails.append(f"{name}: {func} reloads {mreg[k]} from "
                             f"slot {mslot[k]}, not its own "
                             f"{slot_of[mreg[k]]}")
    shared = sum(1 for rs in regs_of.values() if len(rs) > 1)
    if not slot_of:
        return shared
    for k in range(n):
        if kind[k] in ("jmp", "br") and any(t not in labels for t in targets[k]):
            return shared  # a graph this check cannot spell; the
            # classifier refused it too and kept the frame uncoloured
    starts = [0] + [k for k in range(1, n)
                    if kind[k] == "label" or kind[k - 1] in ("jmp", "br", "return")]
    nb = len(starts)
    block_of = [0] * n
    for b, s in enumerate(starts):
        for k in range(s, starts[b + 1] if b + 1 < nb else n):
            block_of[k] = b
    succ = []
    for b in range(nb):
        last = (starts[b + 1] if b + 1 < nb else n) - 1
        if kind[last] in ("jmp", "br"):
            succ.append([block_of[labels[t]] for t in targets[last]])
        elif kind[last] == "return":
            succ.append([])
        else:
            succ.append([b + 1] if b + 1 < nb else [])
    preds = [[] for _ in range(nb)]
    for b, ss in enumerate(succ):
        for s in ss:
            preds[s].append(b)
    call_in = [any(collects[k] for k in range(
        starts[b], starts[b + 1] if b + 1 < nb else n)) for b in range(nb)]
    q = [b for b in range(nb) if call_in[b]]
    while q:
        b = q.pop()
        for p in preds[b]:
            if not call_in[p]:
                call_in[p] = True
                q.append(p)
    live_in = [frozenset()] * nb
    danger_in = [frozenset()] * nb

    def walk(b, note=None):
        live, danger = set(), set()
        for s in succ[b]:
            live |= live_in[s]
            danger |= danger_in[s]
        call_ahead = any(call_in[s] for s in succ[b])
        for k in range((starts[b + 1] if b + 1 < nb else n) - 1, starts[b] - 1, -1):
            if kind[k] == "mirror":
                if note:
                    note(k, danger)
                continue
            if kind[k] == "label":
                continue
            if kind[k] == "reload":
                # The reload reads the slot, so the register is in
                # danger just before it even when no call is ahead:
                # a register live and stale past its last call is
                # exactly the one the old licence would have let a
                # neighbour's mirror clobber.
                live.add(mreg[k])
                danger.add(mreg[k])
                live.add("v_sh")
                continue
            if defn[k]:
                live.discard(defn[k])
                danger.discard(defn[k])
            if collects[k]:
                call_ahead = True
                danger |= live
            ab = argbuf[k] and call_ahead and not collects[k]
            for r in ops[k]:
                live.add(r)
                if collects[k] or (ab and r != "v_ab"):
                    danger.add(r)
        return frozenset(live), frozenset(danger)

    q = list(range(nb - 1, -1, -1))
    inq = [True] * nb
    while q:
        b = q.pop()
        inq[b] = False
        live, danger = walk(b)
        if live != live_in[b] or danger != danger_in[b]:
            live_in[b], danger_in[b] = live, danger
            for p in preds[b]:
                if not inq[p]:
                    inq[p] = True
                    q.append(p)

    def note(k, danger):
        for r in danger:
            if r != mreg[k] and slot_of.get(r) == mslot[k]:
                fails.append(
                    f"{name}: {func} mirrors {mreg[k]} into slot "
                    f"{mslot[k]} while {r} is still in danger there")

    for b in range(nb):
        walk(b, note)
    # The other direction, on the same graph: may-stale forward.
    # A collection point stales every mirrored register, a
    # definition or a reload freshens its own, and no use of a
    # stale register may stand without a reload in front of it.
    # Mirrored registers are the ones this text can name as values;
    # the generator knows the rest (carry fields ride their block,
    # and a value whose mirror the analysis pruned had no danger
    # use to begin with), so this holds the emitted shape to the
    # contract without pretending to re-derive the classification.
    stale_in = [None] * nb
    stale_in[0] = frozenset()

    def forward(b, check=False):
        stale = set(stale_in[b])
        for k in range(starts[b], starts[b + 1] if b + 1 < nb else n):
            if kind[k] in ("label", "mirror"):
                continue
            if kind[k] == "reload":
                stale.discard(mreg[k])
                continue
            if check:
                for r in ops[k]:
                    if r in stale:
                        fails.append(
                            f"{name}: {func} uses stale {r} in "
                            f"{body[k]!r} with no reload in front")
            if collects[k]:
                stale = set(slot_of)
            if defn[k]:
                stale.discard(defn[k])
        return frozenset(stale)

    q = [0]
    while q:
        b = q.pop()
        out = forward(b)
        for s_ in succ[b]:
            new = out if stale_in[s_] is None else stale_in[s_] | out
            if new != stale_in[s_]:
                stale_in[s_] = new
                q.append(s_)
    for b in range(nb):
        if stale_in[b] is not None:
            forward(b, check=True)
    return shared


ENTRY_LOAD = "v_sh = load v_shs+40"
LEAF_LOAD = "v_sht = load v_shs+40"
PUSH_STRIPPED = re.compile(
    r"^v_sh = call @ocaml_gc_shadow_push(?:_st\(v_shs, |\()(-?\d+)\)$")
ZERO_STORE = re.compile(r"^store v_sh\+(\d+), 0$")
MIRROR_STORE = re.compile(r"^store v_sh\+(\d+), ")


def prologue_mirrored(body, start):
    """Slots mirrored straight-line from [start]: no label, branch,
    return, call or trapping division intervenes, so no safepoint
    can scan the frame before these stores land."""
    slots = set()
    for line in body[start:]:
        if (line.endswith(":") or line.startswith(("br ", "jmp ", "return",
                                                    "call "))
                or " call " in line or " = div " in line
                or " = rem " in line):
            break
        m = MIRROR_STORE.match(line)
        if m and int(m.group(1)) % 8 == 0:
            slots.add(int(m.group(1)) // 8)
    return slots


def check_shadow_entry(name, func, body, fails):
    """One function's frame entry, read exactly, and its width.

    A frame now arrives four ways: the call it always made, the
    same call with a negative width -- the outlined entry, where
    the helper bumps and bound-checks and the zeroing stays here,
    one store a slot after the Stack_overflow check -- the bump
    and bound check written out at the entry with a store per
    slot to zero it -- minus the slots the straight-line prologue
    mirrors before any label, branch or call, whose zero store
    would be overwritten before a safepoint could scan it -- or
    -- for a frame of no slots kept only
    because the function names a top -- the top load alone, into
    v_sh or, for a leaf that roots nothing, straight into v_sht
    with no check at all. Each shape has to be checked line for
    line rather than recognised loosely, because every way it can
    be wrong is quiet: a bump that does not match the width hands
    the next frame the tail of this one, a missing bound check
    writes past the reservation on deep recursion, a slot nobody
    zeroed roots whatever the last frame left there, an outlined
    zeroing store ahead of the check stores through a failed
    push's zero, and an overflow branch that calls with a
    different width is a second frame nobody audited. So the
    whole sequence must be the runtime push's own shape at one
    width, the only push call in the function must be the entry's
    or the overflow branch's, and no zeroing store may sit outside
    the entry. Returns (width, kind), with width None when the
    function has no frame at all."""
    loads = [k for k, line in enumerate(body) if line == ENTRY_LOAD]
    calls = [(k, int(m.group(1))) for k, line in enumerate(body)
             for m in [PUSH_STRIPPED.match(line)] if m]
    zeros = [k for k, line in enumerate(body) if ZERO_STORE.match(line)]
    if len(loads) > 1 or len(calls) > 1:
        fails.append(f"{name}: {func} enters its frame twice")
        return None, None
    if not loads:
        leaf = [k for k, line in enumerate(body) if line == LEAF_LOAD]
        if leaf:
            # The leaf entry is the top load and nothing else: no
            # push, no zeroing, no check on a value that cannot be
            # zero, and the state pointer loaded ahead of it.
            if len(leaf) > 1 or calls or zeros:
                fails.append(
                    f"{name}: {func} loads a leaf top and also pushes "
                    f"or zeroes")
            if any(line.startswith("br v_sh -> L_SH_GO, ")
                   for line in body):
                fails.append(
                    f"{name}: {func} keeps the check its leaf frame "
                    f"deleted")
            if not any(line.startswith("v_shs = load ")
                       for line in body[:leaf[0]]):
                fails.append(
                    f"{name}: {func} loads a leaf top without a state "
                    f"pointer")
            return 0, "leaf"
        if calls and calls[0][1] < 0:
            # The outlined entry: the negative width is the
            # helper's bump-without-zeroing contract, so the
            # zeroing is here, exactly the frame's slots, and only
            # after the check -- ahead of it, a failed push's zero
            # is the store address.
            k, n = calls[0][0], -calls[0][1]
            # The check branches to the shared return-1 exit when
            # the body wrote one, and keeps its private return
            # when it did not; both spellings are the check.
            heads = [[f"v_sh = call @ocaml_gc_shadow_push_st(v_shs, {-n})",
                      "br v_sh -> L_SH_GO, L_XR", "L_SH_GO:"],
                     [f"v_sh = call @ocaml_gc_shadow_push_st(v_shs, {-n})",
                      "br v_sh -> L_SH_GO, L_SH_RET",
                      "L_SH_RET:", "return 1", "L_SH_GO:"]]
            head = next((h for h in heads if body[k:k + len(h)] == h),
                        heads[0])
            entry_zeros = []
            j = k + len(head)
            while j < len(body) and ZERO_STORE.match(body[j]):
                entry_zeros.append(int(ZERO_STORE.match(body[j]).group(1)) // 8)
                j += 1
            mirrored = prologue_mirrored(body, j)
            if (body[k:k + len(head)] != head
                    or entry_zeros != sorted(set(entry_zeros))
                    or any(slot >= n for slot in entry_zeros)
                    or set(entry_zeros) | mirrored != set(range(n))):
                fails.append(
                    f"{name}: {func} outlined entry of {n} slots "
                    f"breaks: {body[k:j]!r} mirrored {sorted(mirrored)}")
            if zeros[:len(entry_zeros)] != list(range(k + len(head), j)):
                fails.append(
                    f"{name}: {func} zeroes outside its outlined entry")
            return n, "outline"
        # Zero stores here are slot clears before an explicit
        # collection, not entry zeroing; the frame came from the
        # push call below, and check_shadow_frames holds their
        # slots inside it.
        if zeros and not calls:
            fails.append(f"{name}: {func} zeroes a frame it did not inline")
        if calls and "ocaml_gc_shadow_push_st" in body[calls[0][0]]:
            wants = [["br v_sh -> L_SH_GO, L_XR", "L_SH_GO:"],
                     ["br v_sh -> L_SH_GO, L_SH_RET",
                      "L_SH_RET:", "return 1", "L_SH_GO:"]]
            if not any(body[calls[0][0]+1:calls[0][0]+1+len(w)] == w
                       for w in wants):
                fails.append(f"{name}: {func} pushes without the "
                             f"Stack_overflow check")
        return (calls[0][1], "call") if calls else (None, None)
    i = loads[0]
    if not any(line.startswith("v_shs = load ") for line in body[:i]):
        fails.append(f"{name}: {func} inlines without a state pointer")
    if i + 1 >= len(body) or not body[i + 1].startswith("v_shn = "):
        # No slots: the load is the whole entry, and nothing else
        # may push or zero.
        if calls or zeros:
            fails.append(
                f"{name}: {func} loads a top and also pushes or zeroes")
        return 0, "inline"
    m = re.match(r"^v_shn = add v_sh, (\d+)$", body[i + 1])
    if not m or int(m.group(1)) % 8 or int(m.group(1)) == 0:
        fails.append(f"{name}: {func} bumps by {body[i + 1]!r}")
        return None, None
    n = int(m.group(1)) // 8
    head = [ENTRY_LOAD,
            f"v_shn = add v_sh, {8 * n}",
            "v_she = load v_shs+48",
            "v_sho = sgt v_shn, v_she",
            "br v_sho -> L_SH_OVER, L_SH_OK",
            "L_SH_OVER:",
            f"v_sh = call @ocaml_gc_shadow_push_st(v_shs, {n})",
            "jmp L_SH_DONE",
            "L_SH_OK:",
            "store v_shs+40, v_shn",
            ]
    entry_zeros = []
    j = i + 10
    while j < len(body) and ZERO_STORE.match(body[j]):
        entry_zeros.append(int(ZERO_STORE.match(body[j]).group(1)) // 8)
        j += 1
    tails = [["L_SH_DONE:", "br v_sh -> L_SH_GO, L_XR", "L_SH_GO:"],
             ["L_SH_DONE:",
              "br v_sh -> L_SH_GO, L_SH_RET",
              "L_SH_RET:", "return 1", "L_SH_GO:"]]
    tail = next((t for t in tails if body[j:j + len(t)] == t), tails[0])
    mirrored = prologue_mirrored(body, j + len(tail))
    if (body[i:i + 10] != head or body[j:j + len(tail)] != tail
            or entry_zeros != sorted(set(entry_zeros))
            or any(slot >= n for slot in entry_zeros)
            or set(entry_zeros) | mirrored != set(range(n))):
        fails.append(
            f"{name}: {func} entry of {n} slots breaks: "
            f"{body[i:j + len(tail)]!r} mirrored {sorted(mirrored)}")
        return n, "inline"
    if calls != [(i + 6, n)]:
        fails.append(f"{name}: {func} pushes outside its overflow branch")
    if zeros[:len(entry_zeros)] != list(range(i + 10, j)):
        fails.append(f"{name}: {func} zeroes outside its entry")
    return n, "inline"


def check_shadow_frames(name, sa, fails):
    """Every generated frame is exactly its surviving mirrors.

    The generator sizes a frame for every register a function
    touches; emission renumbers the slots the mirror analysis and
    the worklist left behind, and a function with no mirror and no
    shadow top pushes nothing at all. The invariant that makes the
    renumbering checkable from the text: a pushed frame of n slots
    has mirrors in exactly slots 0..n-1, its top (when it names
    one) is 8n, and no mirror or top appears in a function that
    did not push. A hole means the shrink missed a frame, a slot
    past the end means it shrank one it should not have, and both
    would otherwise wait for a collection at the wrong moment to
    say anything. Reuse narrows the frame further without moving
    that invariant -- the colours that survive get recompacted, so
    the slots are still exactly 0..n-1 -- and check_shadow_reuse
    holds the part width alone cannot say, that no store clobbers
    a root still in danger. The entry itself is
    check_shadow_entry's: a small frame's zeroing sits in the
    function whether its check segment is inlined or outlined into
    the helper, and the zeroing stores are deliberately not
    mirrors here -- counting them would make the slots check pass
    on a frame nobody mirrors into."""
    func, slots, top, body = None, set(), None, []
    seen = [0, 0, 0, 0, 0, 0]
    outlined_width = 0
    entry_zeros_left = 0

    def flush():
        if func is None:
            return
        push, kind = check_shadow_entry(name, func, body, fails)
        if push is None:
            if slots or top is not None:
                fails.append(
                    f"{name}: {func} mirrors or names a top without a frame")
            return
        seen[0] += 1
        if slots != set(range(push)):
            fails.append(
                f"{name}: {func} pushes {push} slots for "
                f"{len(slots)} mirrored {sorted(slots)[:8]}")
        if top is not None and top != 8 * push:
            fails.append(f"{name}: {func} top {top} for {push} slots")
        if push == 0:
            seen[1] += 1
        if kind == "inline":
            seen[3] += 1
        if kind == "outline":
            seen[4] += 1
        if kind == "leaf":
            seen[5] += 1
        seen[2] += check_shadow_reuse(name, func, body, fails)

    for line in sa.splitlines():
        if line.startswith("@") and "(" in line and line.endswith(":"):
            flush()
            func, slots, top, body = \
                line[1:line.index("(")], set(), None, []
            outlined_width = 0
            entry_zeros_left = 0
            continue
        stripped = line.strip()
        if stripped and not stripped.startswith("//"):
            body.append(stripped)
        pm = PUSH_STRIPPED.match(stripped)
        if pm and int(pm.group(1)) < 0:
            outlined_width = -int(pm.group(1))
        elif stripped == "L_SH_GO:" and outlined_width:
            entry_zeros_left = outlined_width
            outlined_width = 0
        zm = ZERO_STORE.match(stripped)
        if zm:
            # Entry zeroing covers the whole frame, so counting it
            # would make the slots check vacuous for inlined and
            # outlined frames; a clear before an explicit
            # collection is the one zero store that can name a slot
            # no mirror survived in, and the entry shape check has
            # already separated the two by position. Functions with
            # such an entry and a clear keep the clear's slot in
            # the frame either way, which is what the width check
            # reads here.
            if entry_zeros_left > 0:
                entry_zeros_left -= 1
            elif "L_SH_DONE:" in body or not any(
                    "v_shn" in l for l in body):
                slots.add(int(zm.group(1)) // 8)
            continue
        m = MIRROR.match(line)
        if m:
            off = int(m.group(1))
            if off % 8:
                fails.append(f"{name}: {func} mirror at byte {off}")
            slots.add(off // 8)
            continue
        m = TOP.match(line)
        if m:
            top = int(m.group(1))
    flush()
    return seen


def run(cmd, timeout=180):
    return subprocess.run(cmd, capture_output=True, timeout=timeout)


def check_reload_counterexamples(fails):
    """The checker itself, against the shapes it exists for.

    The counterexample that forced reloads into the danger set: A
    lives across a call and is used after it, B's mirror lands
    between the call and A's reload, and no call stands ahead, so
    the old licence saw no interference and the two could share a
    slot with the reload reading B. That body must fail, the same
    body with B in its own slot must pass, and a stale use with no
    reload at all must fail too -- a checker nobody has watched
    catch anything is decoration."""
    def body(bslot, reload=True):
        lines = ["L_ENTRY:",
                 "v_a = call @ocaml_alloc(1)",
                 "store v_sh+0, v_a",
                 "t1 = call @ocaml_apply(v_a)",
                 "v_b = add t1, 0",
                 f"store v_sh+{8 * bslot}, v_b"]
        if reload:
            lines.append("v_a = load v_sh+0")
        lines += ["t2 = load v_a+0",
                  "t3 = load v_b+0",
                  "t4 = add t2, t3",
                  "return t4"]
        return lines
    bad = []
    check_shadow_reuse("self", "shared_stale", body(0), bad)
    if not any("still in danger" in f for f in bad):
        fails.append(f"self: the shared-slot counterexample passed: {bad}")
    good = []
    check_shadow_reuse("self", "own_slot", body(1), good)
    if good:
        fails.append(f"self: the correct body failed: {good}")
    stale = []
    check_shadow_reuse("self", "no_reload", body(1, reload=False), stale)
    if not any("stale v_a" in f for f in stale):
        fails.append(f"self: a stale use without a reload passed: {stale}")
    wrong = body(1)
    wrong[6] = "v_a = load v_sh+8"
    bad2 = []
    check_shadow_reuse("self", "wrong_slot", wrong, bad2)
    if not any("not its own" in f for f in bad2):
        fails.append(f"self: a reload from the wrong slot passed: {bad2}")


def check_entry_counterexamples(fails):
    """The entry checker, against the shapes it exists for.

    An outlined entry that zeroes one slot short roots whatever
    the last frame left there, one that zeroes ahead of the check
    stores through a failed push's zero, and a leaf that kept the
    check kept the lines the leaf entry exists to delete. Each
    broken body must fail and the whole ones must pass, or the
    checker is decoration."""
    outlined = ["L_ENTRY:",
                "v_shs = load v_b+16576",
                "v_sh = call @ocaml_gc_shadow_push_st(v_shs, -2)",
                "br v_sh -> L_SH_GO, L_SH_RET",
                "L_SH_RET:", "return 1", "L_SH_GO:",
                "store v_sh+0, 0", "store v_sh+8, 0",
                "v_sht = add v_sh, 16",
                "return 1"]
    good = []
    if check_shadow_entry("self", "outlined", outlined, good) != (2, "outline") \
            or good:
        fails.append(f"self: the outlined entry failed: {good}")
    short = outlined[:8] + outlined[9:]
    bad = []
    check_shadow_entry("self", "outlined_short", short, bad)
    if not any("outlined entry" in f for f in bad):
        fails.append(f"self: a short outlined zeroing passed: {bad}")
    elided = outlined[:8] + ["store v_sh+8, v_a"] + outlined[9:]
    good = []
    if check_shadow_entry("self", "outlined_elided", elided, good) \
            != (2, "outline") or good:
        fails.append(f"self: the elided outlined entry failed: {good}")
    late = outlined[:8] + ["t = call @f(v_a)", "store v_sh+8, v_a"] \
        + outlined[9:]
    bad = []
    check_shadow_entry("self", "outlined_late", late, bad)
    if not any("outlined entry" in f for f in bad):
        fails.append(f"self: a mirror after a call covered a slot: {bad}")
    early = outlined[:3] + outlined[7:9] + outlined[3:7] + outlined[9:]
    bad = []
    check_shadow_entry("self", "outlined_early", early, bad)
    if not any("outlined entry" in f for f in bad):
        fails.append(f"self: zeroing ahead of the check passed: {bad}")
    leaf = ["L_ENTRY:",
            "v_shs = load v_b+16576",
            "v_sht = load v_shs+40",
            "return 1"]
    good = []
    if check_shadow_entry("self", "leaf", leaf, good) != (0, "leaf") or good:
        fails.append(f"self: the leaf entry failed: {good}")
    checked = leaf[:3] + ["br v_sh -> L_SH_GO, L_SH_RET",
                          "L_SH_RET:", "return 1", "L_SH_GO:"] + leaf[3:]
    bad = []
    check_shadow_entry("self", "leaf_checked", checked, bad)
    if not any("keeps the check" in f for f in bad):
        fails.append(f"self: a leaf keeping its check passed: {bad}")


def main():
    fails = []
    if len(CASES) != EXPECTED_CASES:
        fails.append(f"case total {len(CASES)} != {EXPECTED_CASES}")
    check_reload_counterexamples(fails)
    check_entry_counterexamples(fails)
    for name, (source, absent, present) in sorted(CASES.items()):
        path = os.path.join(WORK, name + ".ml")
        with open(path, "w") as fh:
            fh.write(source)
        build = run([os.path.join(HERE, "compile.sh"), path, "-o",
                     os.path.join(WORK, name)])
        if build.returncode != 0:
            fails.append(f"{name}: build failed\n{build.stderr.decode()[-500:]}")
            continue
        got = run([os.path.join(WORK, name)], timeout=30)
        ref_cmd = ["ocaml", "-I", "+unix", "unix.cma", path] if "Unix." in source else ["ocaml", path]
        ref = run(ref_cmd, timeout=60)
        # Sys.argv differs in length only if the harness passes
        # arguments, which it does not; stdout is the comparison.
        if got.stdout != ref.stdout or got.returncode != ref.returncode:
            fails.append(
                f"{name}: exit {got.returncode} (stock {ref.returncode})\n"
                f"  stock {ref.stdout!r}\n  ours  {got.stdout!r}\n"
                f"  {got.stderr.decode()[-300:]}")
            continue
        sa = open(os.path.join(WORK, name + ".sa")).read()
        for needle in absent:
            if needle in sa:
                fails.append(f"{name}: {needle!r} survived elimination")
        for needle in present:
            if needle not in sa:
                fails.append(f"{name}: {needle!r} missing from the .sa")
        frames, _zero, shared, _inlined, outlined, _leaf = \
            check_shadow_frames(name, sa, fails)
        if frames == 0:
            fails.append(f"{name}: no shadow frames to check")
        if outlined == 0:
            fails.append(f"{name}: no entry is outlined, so the shape "
                         "this file checks never ran")
        if shared == 0:
            fails.append(f"{name}: no slot is shared, so reuse did not run")
    # The bound check, exercised rather than only read. An entry
    # that forgot it would write past the reservation on deep
    # recursion and say nothing, so recurse past the shadow limit
    # with the machine stack raised out of the way, and insist on an
    # uncaught Stack_overflow: the outlined entry's helper raises
    # on the ordinary channel now rather than exiting, and the
    # zeroing stores behind the check never see its zero.
    # test/gc_policy.py holds the catchable half.
    over = os.path.join(WORK, "shadow_overflow.ml")
    with open(over, "w") as fh:
        fh.write("""
let rec deep n =
  let a1=string_of_int n and a2=string_of_int (n+1)
  and a3=string_of_int (n+2) and a4=string_of_int (n+3)
  and a5=string_of_int (n+4) and a6=string_of_int (n+5)
  and a7=string_of_int (n+6) and a8=string_of_int (n+7)
  and a9=string_of_int (n+8) and a10=string_of_int (n+9) in
  if n = 0 then 0 else deep (n-1) + String.length a1
    + String.length a2 + String.length a3 + String.length a4
    + String.length a5 + String.length a6 + String.length a7
    + String.length a8 + String.length a9 + String.length a10
let () = print_int (deep 2000000); print_newline ()
""")
    build = run([os.path.join(HERE, "compile.sh"), over, "-o",
                 os.path.join(WORK, "shadow_overflow")])
    if build.returncode != 0:
        fails.append("overflow: build failed\n"
                     + build.stderr.decode()[-500:])
    else:
        sa = open(os.path.join(WORK, "shadow_overflow.sa")).read()
        deep = sa[sa.index("\n@ocaml_fn_deep__"):]
        if "ocaml_gc_shadow_push_st(v_shs, -" not in deep[:2000]:
            fails.append("overflow: deep's entry is not outlined, so "
                         "this run would test another shape instead")
        env = dict(os.environ, OCAML_SA_STACK_KB="1048576")
        got = subprocess.run([os.path.join(WORK, "shadow_overflow")],
                             capture_output=True, timeout=120, env=env)
        if got.returncode != 2 or b"Stack_overflow" not in got.stderr:
            fails.append(f"overflow: exit {got.returncode}, "
                         f"stderr {got.stderr[-300:]!r}")
    # The guard, exercised directly: a runtime helper that reaches
    # into the global area must turn slot elimination off loudly,
    # not quietly delete slots it might read. Splice one into a real
    # --no-dce program and check the warning and the slot count.
    full = os.path.join(WORK, "guard_full.sa")
    p = run([os.path.join(HERE, "_build", "default", "bin", "main.exe"),
             "--no-dce", os.path.join(WORK, "dead_fn.ml"), "-o", full])
    if p.returncode != 0:
        fails.append("guard: could not generate the full program")
    else:
        sa = open(full).read()
        evil = ("\n@ocaml_evil_scan(b: i64) -> i64:\nL_ENTRY:\n"
                "    g = add b, 16584\n    v = load g+0\n"
                "    return v\n")
        sa = sa.replace("\n@main() -> i32:\nL_ENTRY:\n",
                        "\n@main() -> i32:\nL_ENTRY:\n"
                        "    t_evil = call @ocaml_evil_scan(0)\n", 1) + evil
        spliced = os.path.join(WORK, "guard.sa")
        open(spliced, "w").write(sa)
        p = run([os.path.join(HERE, "_build", "default", "bin", "main.exe"),
                 "--dce-only", "--dce-stats", spliced, "-o",
                 os.path.join(WORK, "guard_out.sa")])
        err = p.stderr.decode()
        if "every global slot counts as live" not in err or "ocaml_evil_scan" not in err:
            fails.append(f"guard: no loud warning\n  {err}")
        elif "dead_caller" not in open(os.path.join(WORK, "guard_out.sa")).read():
            fails.append("guard: slots were deleted anyway")
    if fails:
        print("dce FAILED:")
        for f in fails:
            print(" " + f)
        sys.exit(1)
    print(f"dce: {len(CASES)} cases match stock, dead code absent where checked")


if __name__ == "__main__":
    main()
