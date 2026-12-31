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
is copied into the heap on every use and a vtable's address only
ever reaches the one load that takes the code pointer out of it,
so neither address escapes and duplicates cannot be observed.

Ownership comes from the init chunks. Each unit's inits reach their
own closures through vtables, and those closures reach the ones
nested inside them, so a walk from the inits attributes every
generated function to a unit. The walk is not load-bearing for
correctness -- any partition would link, because vtables carry
extern declarations for foreign targets -- which is what makes it
safe to cut a large unit further by size, and safe to keep going
when a function turns out to be shared or orphaned. Those cases
are recorded in the manifest instead of being silently absorbed.

The backend's object mode (docs/OBJECT_MODE.md in ocaml-sci, in
the pin since f8a20a0) is the default path now. Every chunk goes
through build-asm --object, which emits only its functions and
read-only consts, exports the bare-name alias beside each
sa_f_ definition, and leaves declared externs and the heap
helpers as undefined symbols; one extra --runtime invocation,
fed nothing but the extern heads the program declared, produces
the prelude object that defines the builtins, the runtime state,
sa_heap_alloc and _start exactly once. The chunk .sa files did
not change shape for this -- the runtime chunk still declares
every extern, which an object unit simply leaves undefined --
so the partition, the identities (past the mode in the stamp
inputs) and bear's batch cache all carry over. Direct .o
emission (bear 7fc4ec6) rides that same invocation and is the
default since the pin passed the encoder (f4454a7): the backend
writes each chunk's ELF object itself, falling back whole-unit
to as for a shape its encoder does not know, and this script's
guard reads the object instead of the text. OCAML_SA_DIRECT_O=0
goes back to object text plus as; the prelude goes through as
in every mode.

OCAML_SA_LEGACY_STRIP=1 keeps the path this replaced, for
bisection against a backend or a mode regression. There, every .s carries the heap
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
trusted, in both modes, though the object path needs far less
guarding because there is no strip to get wrong. A builtin extern
the runtime prelude did not define and a prelude that validates
code pointers against its own text bounds stop the build by name
either way (check_prelude_asm). An object unit that comes back
carrying a prelude or an exit-99 stub -- a backend that ignored
--object would do exactly that, and linking it would give the
unit a private heap -- dies here too. A reference to a local
label nobody defined needs no Python guard any more: --object
turns the heap helpers into real symbols, `as` carries an
undefined .L name into the object rather than dropping it, and
the linker stops with the symbol and the object that named it
(measured, not assumed). That guard was about four seconds of
CPU on the big target's text, and the linker does it for free. The legacy path
keeps its local-label guard, because there the strip is what
could have removed the label.

DCE hands this script an index of the items it kept
(docs/DCE-INCREMENTAL.md), so the usual build slices chunk text out
of the .sa's bytes instead of re-lexing millions of lines to learn
where they sit. The text parse remains as the fallback for a .sa
without an index, and the two paths are tested to cut identical
chunks.

When the splitter is the .sa's only reader, the frontend streams
the index and the bytes straight here (`-` for stdin, from
--split-stream) and no whole .sa is written at all: on the big
target that was 150MB written, read back, hashed by DCE for the
index header and hashed again here to check it, before the chunk
hashes that are the ones a cache actually needs. Streamed, the
index goes straight to chunking, the build's identity is the chunk
digests in link order, and unchanged chunks skip ld. The file path
stays for a saved .sa, a single file, and OCAML_SA_KEEP_SA=1.

Stream version 2 is the splice shape: when DCE reused segment
slices, the frontend sends the partition index, a piece manifest
(segment slices by file path and offset, re-emitted pieces inline)
and only the inline bytes, so an edit build no longer pushes the
whole SA through the pipe for the splitter to drain and slice one
stale chunk out of. The pieces must tile the SA exactly; segment
files are mmap'd and stale chunks slice out of the mapping. A
refused partition index materialises the rope from the same pieces
and reads the text, loudly, exactly as version 1 would.

The stream is read in two parts so the index parse overlaps the
SA's trip through the pipe: the header and index are read first, a
drain thread copies the SA while this process reads the index, and
the chunk phase waits for the drain. Streamed, the index is
version 4: the frontend partitioned the program where its tables
already were (bin/dce.ml spells the rules, which are this script's
partition rule for rule) and the index is chunk-shaped binary -- a
directory of a few hundred records, header sets and function spans
into the SA, and each chunk's content digest -- so an edit build
here is comparing stamps and materialising the one chunk that
moved, where parsing 77k item lines and partitioning them in
Python was about 0.9s of CPU. The budgets the partition was cut
under ride in the header; a run asked for other budgets, a
malformed index, or a frontend that could not spell a partition
falls back to the item index or the text, and the paths are tested
to cut identical chunks under identical stamps. The file path's
index stays item-shaped text: version 2 adds each item's emitted line
count, which is what lets a chunk's .sa lines be arithmetic instead
of a newline scan over 150MB; version 1 indexes still read, with
the scan as their fallback. Index version 3 adds each function's
kept digest -- DCE composes it from the item's original span, the
kept bitmap, resolved slot lines, a rewritten init call and
inherited trivia, the full input list audited in bin/dce.ml -- and
a chunk's identity is composed from those digests plus the header
lines the splitter itself places (preamble, extern and const heads,
foreign declarations), the chunk name, and the stamp inputs below.
The content lines past the stamp inputs are MD5'd -- the digest
DCE composes kept identities from, and what version 4 carries
precomposed -- and the stamp inputs wrap that digest under sha256,
so either path names a chunk identically. An unchanged chunk
therefore costs neither a join nor a hash over its text, and its
pieces are built only when it is stale and has to be written. A version 1 or 2 index, or the text path, has
no kept digests and keeps the old identity: a hash over the chunk
text itself, pieces and all. The stamp inputs are the backend's
stat identity (device, inode, size, mtime in nanoseconds -- a
rebuilt or replaced backend misses even at the same size), every
SA_* environment variable (they steer backend emission, bear adds
new ones per segment, and a toggle must not keep the other
setting's objects), and an identity version that moves whenever
chunk assembly or assembly finishing changes shape. Linking
prefers ld.lld when it is
on PATH (OCAML_SA_LD overrides): on the big target it links the
326 objects in about 0.15s against GNU ld's 0.4s warm, at about a
megabyte of binary size, and the build stamp carries the linker so
switching relinks instead of reusing the other linker's output.
ld.lld also gets --threads=2 by default (OCAML_SA_LD_THREADS
overrides, 0 passes no flag): its all-hardware-threads default
measured slower than two on the big target, where the link is
page-cache IO, not computation.

usage: split_units.py (PROG.sa | -) --backend PATH --out PROG
                      [--dir DIR] [--jobs N] [--budget-lines N]
                      [--budget-funcs N] [--stats]
       split_units.py (PROG.sa | -) --chunks-only --out PROG
                      [--dir DIR] [--budget-lines N]
                      [--budget-funcs N] [--stats]

--chunks-only is the supply shape for a non-asm backend (ruili's
emit_c, docs/SEPARATE-SUPPLY.md): cut the chunks and write
manifest.json, run no backend, link nothing, write no build
stamp. The chunks land in <out>.chunks unless --dir says
otherwise, so a supply run never rewrites the .sa files or the
manifest of the linked build's <out>.units beside it. No
--backend is needed (the consumer's machine may not have one);
passing one anyway lets chunk stamps from a linked build hit,
so unchanged chunk files are not rewritten.
"""
import argparse
import bisect
import mmap
import concurrent.futures
import shutil
import threading
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import version_stamp

# The chunk identity's version. It moves whenever chunk assembly
# (chunk_pieces, chunk_sets) or assembly finishing (finish_asm)
# changes what object a given chunk text produces, because the
# identity is a claim about the object, not only about the text:
# a splitter that started placing a const differently must not
# keep the old placement's objects under a matching stamp.
CHUNK_IDENTITY = b"ocaml-sa-chunk-2"

IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
CALL_REF = re.compile(r"\bcall @(%s)" % IDENT)
AMP_REF = re.compile(r"&(%s)" % IDENT)


def die(msg):
    sys.stderr.write("ocaml-sa: separate: %s\n" % msg)
    sys.exit(1)


def env_count(name, default):
    # The count knobs (OCAML_SA_JOBS, OCAML_SA_UNIT_LINES,
    # OCAML_SA_UNIT_FUNCS) arrive as argparse defaults, so a bare
    # int() here died with a ValueError traceback that never named
    # the knob -- while the frontend spells the same misspelling
    # loud at exit 2 (bin/main.ml, OCAML_SA_JOBS). Name the knob
    # and the bad value, same exit.
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        sys.stderr.write("ocaml-sa: separate: %s is not a count: %r\n"
                         % (name, raw))
        sys.exit(2)


def asm_mode():
    # "object" drives bear's --object/--runtime; "legacy-strip"
    # is the text surgery it replaced, kept behind an environment
    # switch for bisection. "object+direct-o" adds --emit-obj
    # (bear 7fc4ec6 and later): the backend writes each chunk's
    # ELF object itself and falls back to as, whole unit, for a
    # shape its encoder does not know. It is the default since
    # the f4454a7 pin passed the encoder -- the default lives
    # here rather than in compile.sh, so a direct splitter call
    # and a compile.sh build cannot disagree about the mode --
    # and OCAML_SA_DIRECT_O=0 turns it off. The runtime prelude
    # stays on as in every mode. The mode rides in the
    # stamp inputs and the build stamp's tail, so switching
    # rebuilds instead of serving the other path's objects.
    # scripts/frontend_cache.py spells the tail the same way;
    # keep them in step.
    direct = os.environ.get("OCAML_SA_DIRECT_O", "1") not in ("", "0")
    if os.environ.get("OCAML_SA_LEGACY_STRIP") not in (None, "", "0"):
        if direct and "OCAML_SA_DIRECT_O" in os.environ:
            die("OCAML_SA_LEGACY_STRIP and OCAML_SA_DIRECT_O are "
                "both set; direct .o emission lives in object "
                "mode, so pick one")
        return "legacy-strip"
    return "object+direct-o" if direct else "object"


# ---------- the items: DCE's index, or the text itself ----------

class Item:
    """One top-level item, as ranges into the .sa where possible.

    The text stays bytes end to end. Decoding 150MB to slice it back
    into chunk files was work with no reader, and the index path
    never has to look inside a body at all.
    """
    __slots__ = ("kind", "name", "order", "nbody", "nlines", "vt",
                 "calls", "amps", "digest",
                 "_sa", "_span", "_head_span", "_text", "_head")

    def __init__(self, kind, name, order):
        self.kind, self.name, self.order = kind, name, order
        self.nbody, self.nlines, self.vt = 0, None, None
        self.digest = None
        self.calls, self.amps = set(), set()
        self._sa = self._span = self._head_span = None
        self._text = self._head = None

    def text(self):
        if self._text is not None:
            return self._text
        return self._sa[self._span[0]:self._span[1]]

    @property
    def head(self):
        if self._head is not None:
            return self._head
        return self._sa[self._head_span[0]:self._head_span[1]]

    def lines(self):
        return 1 + self.nbody

    def text_piece(self, view):
        # A slice of the SA without copying it: hashing and writing
        # a chunk piece by piece is what lets an unchanged chunk
        # skip the join entirely.
        if self._text is not None:
            return self._text
        return view[self._span[0]:self._span[1]]

    def head_piece(self, view):
        if self._head is not None:
            return self._head
        return view[self._head_span[0]:self._head_span[1]]


class RopeView:
    """The SA as splice pieces: segment-file mmaps plus the inline
    re-emitted bytes, addressed by absolute SA offset. Slicing is
    the only operation the partition path needs (preamble, extern
    heads, a stale chunk's spans), so unchanged chunks cost no
    pipe bytes, no drain buffer and no copy; materialise() is the
    loud fallback for a refused partition index."""

    def __init__(self, pieces, sa_len):
        # pieces: (sa_off, length, source_bytes_or_mmap, src_off)
        self.pieces = pieces
        self.starts = [p[0] for p in pieces]
        self.sa_len = sa_len

    def __len__(self):
        return self.sa_len

    def __getitem__(self, sl):
        if not isinstance(sl, slice) or sl.step not in (None, 1):
            raise TypeError("RopeView slices only")
        a = 0 if sl.start is None else sl.start
        b = self.sa_len if sl.stop is None else sl.stop
        if a < 0:
            a += self.sa_len
        if b < 0:
            b += self.sa_len
        a = max(0, min(a, self.sa_len))
        b = max(a, min(b, self.sa_len))
        if a == b:
            return b""
        i = bisect.bisect_right(self.starts, a) - 1
        out = []
        pos = a
        while pos < b:
            off, length, src, src_off = self.pieces[i]
            end = off + length
            take = min(b, end)
            out.append(bytes(src[src_off + pos - off:
                                   src_off + take - off]))
            pos = take
            i += 1
        return out[0] if len(out) == 1 else b"".join(out)

    def materialise(self):
        buf = bytearray(self.sa_len)
        for off, length, src, src_off in self.pieces:
            buf[off:off + length] = src[src_off:src_off + length]
        return buf


def load_rope(manifest, inline, sa_len):
    """Validate a version 2 piece manifest and mmap its segments.
    Anything that does not tile the SA exactly dies loudly: the
    bytes were not sent, so there is no text to fall back to, and
    chunking a program the manifest does not describe is the one
    outcome worse than stopping."""
    try:
        if len(manifest) < 4:
            raise ValueError("manifest too short")
        n, = struct.unpack_from("<I", manifest, 0)
        pos = 4
        pieces = []
        expect = 0
        inline_off = 0
        mmaps = {}
        for _ in range(n):
            kind = manifest[pos]
            pos += 1
            sa_off, length = struct.unpack_from("<QQ", manifest, pos)
            pos += 16
            if sa_off != expect or length < 0 \
                    or sa_off + length > sa_len:
                raise ValueError("pieces do not tile the SA at %d"
                                 % expect)
            if kind == 0:
                if inline_off + length > len(inline):
                    raise ValueError("inline bytes short")
                pieces.append((sa_off, length,
                               inline[inline_off:inline_off + length],
                               0))
                inline_off += length
            elif kind == 1:
                seg_off, path_len = struct.unpack_from("<QI", manifest,
                                                       pos)
                pos += 12
                path = manifest[pos:pos + path_len].decode()
                pos += path_len
                if path not in mmaps:
                    f = open(path, "rb")
                    if os.fstat(f.fileno()).st_size < seg_off + length:
                        raise ValueError("segment file %s shrank"
                                         % path)
                    mmaps[path] = mmap.mmap(f.fileno(), 0,
                                            access=mmap.ACCESS_READ)
                elif len(mmaps[path]) < seg_off + length:
                    raise ValueError("segment file %s shrank" % path)
                pieces.append((sa_off, length, mmaps[path], seg_off))
            else:
                raise ValueError("piece kind %d" % kind)
            expect += length
        if expect != sa_len or pos != len(manifest) \
                or inline_off != len(inline):
            raise ValueError("manifest ends at %d of %d SA bytes"
                             % (expect, sa_len))
        return RopeView(pieces, sa_len)
    except (ValueError, IndexError, UnicodeDecodeError, OSError,
            struct.error) as e:
        die("split stream version 2 manifest unusable (%s); the "
            "segment bytes were not sent, so there is no text to "
            "fall back to" % e)


def load_index(index_bytes, sa, sa_digest, sa_len=None):
    """DCE's split index, when it describes exactly these bytes.

    bin/dce.ml writes it while the offsets are in hand: where every
    kept item sits, what its body calls, which names it takes by
    address, and which vtable target a const names. That is the whole
    of what this script used to re-lex five million lines for, and on
    a one-line edit the re-lexing was most of the splitter's seven
    seconds. The header carries the .sa's size and digest, and a
    mismatch -- a stale index, a hand-edited .sa, a frontend that
    could not spell one -- falls back to reading the text, loudly
    enough to notice in the stats and never silently wrong.

    Streamed from the frontend there is no file to be stale against:
    the index and the bytes arrived in one pipe from one run, the
    header's digest field is "-" because nobody hashed the whole
    program to fill it, and the size is the check that remains.
    [sa_digest] is None exactly then. Streamed, [sa] may also be
    None while a drain thread is still copying it out of the pipe:
    the parse and the partition need only the index, so they run
    during the transfer, and the caller fills in each item's [_sa]
    and the preamble once the bytes land. [sa_len] is the header's
    promised size either way.

    The format is item-shaped rather than chunk-shaped, which is the
    room bear's batch cache and direct object mode need: chunking is
    policy, and nothing in the index bakes in a budget, so a backend
    that takes units directly can read the same items under its own
    grouping. The version in the header is where that negotiation
    happens.
    """
    if not index_bytes or os.environ.get("OCAML_SA_NO_SPLIT_INDEX") not in (None, "", "0"):
        return None
    try:
        # Bytes end to end, names decoded field by field: 77k items
        # on the big target, and decoding the whole index to split
        # it back into fields was a third of this function's second.
        lines = index_bytes.split(b"\n")
        head = lines[0].split(b" ")
        want = sa_digest.encode() if sa_digest is not None else b"-"
        if sa_len is None:
            sa_len = len(sa)
        if (len(head) != 4 or head[0] != b"ocaml-sa-split-index"
                or head[1] not in (b"1", b"2", b"3")
                or int(head[2]) != sa_len
                or head[3] != want):
            sys.stderr.write("ocaml-sa: separate: the split index does "
                             "not describe this .sa; reading the text\n")
            return None
        preamble_end = int(lines[1].split(b" ")[1])
        if sa is None:
            preamble = preamble_end  # resolved by the caller
        else:
            preamble = sa[:preamble_end].split(b"\n")
            if preamble and preamble[-1] == b"":
                preamble.pop()
            if preamble_end == 0:
                preamble = []
        items = []
        append = items.append
        order = 0
        for line in lines[2:]:
            if not line:
                continue
            f = line.split(b" ")
            it = Item.__new__(Item)
            it.kind = f[0]
            # Names stay bytes end to end, like the text: decoding
            # 77k names and every call/amp list to hash them back
            # into dicts was a visible slice of this parse, and the
            # only readers that need str -- chunk file names, the
            # manifest, the assembler's glue -- decode the few
            # hundred names they actually spell.
            it.name = f[1]
            it.order = order
            order += 1
            it._sa = sa
            it._head_span = (int(f[3]), int(f[4]))
            it._text = None
            it._head = None
            if f[0] == b"f":
                it._span = (int(f[2]), int(f[5]))
                it.nbody = int(f[6])
                # Version 2's eleventh field; a version 1 index
                # leaves the line count to be scanned out of the
                # text.
                it.nlines = int(f[10]) if len(f) > 10 else None
                # Version 3's twelfth field: the kept digest, 32
                # hex digits. A malformed one refuses the whole
                # index for the text rather than naming a chunk
                # with a digest nobody composed -- fromhex raises
                # ValueError, which the handler below turns into
                # the text path. Older indexes leave it None and
                # chunk identity hashes the text, as it did.
                if head[1] == b"3":
                    if len(f) <= 11 or len(f[11]) != 32:
                        raise ValueError("kept digest field for %s"
                                         % it.name.decode())
                    bytes.fromhex(f[11].decode())
                    it.digest = f[11]
                else:
                    it.digest = None
                it.vt = None
                # Lists, not sets: DCE already deduplicated them,
                # and building 77k sets to iterate them once was a
                # visible slice of this function's time on an edit.
                it.calls = [] if f[8] == b"-" else f[8].split(b",")
                it.amps = [] if f[9] == b"-" else f[9].split(b",")
            else:
                # A const or an extern is only ever asked for its
                # head text, and a const for its vtable target:
                # two thirds of the index is consts, and parsing
                # five integers and two name lists per const that
                # no reader opens was most of this function's time
                # on an edit. The fields stay spelled in the index
                # -- the format is item-shaped for bear's object
                # mode -- they are just not decoded here.
                it._span = None
                it.nbody = 0
                it.nlines = None
                it.digest = None
                if head[1] == b"3" and (len(f) <= 11 or f[11] != b"-"):
                    raise ValueError("kept digest field for %s"
                                     % it.name.decode())
                it.vt = None if f[7] == b"-" else f[7]
                it.calls = []
                it.amps = []
            append(it)
        return preamble, items
    except (ValueError, KeyError, IndexError, UnicodeDecodeError) as e:
        sys.stderr.write("ocaml-sa: separate: unreadable split index "
                         "(%s); reading the text\n" % e)
        return None

def load_partition_index(index_bytes, sa_len, budget_lines, budget_funcs):
    """The frontend's partition, index version 4, streamed only.

    bin/dce.ml partitioned the program where the tables already
    were and spelled the result chunk-shaped and binary: a header
    line, the notes, one name blob with offsets, a chunk directory,
    and per chunk the header sets as spans into the SA, the
    function spans, and the content digest composed from the
    identity lines. This reads the directory and each chunk's
    lists -- a few hundred records and flat integer tuples unpacked
    in C, against 77k text lines split and int-parsed before the
    partition could even start -- and the caller materialises a
    chunk's pieces only when its stamp misses.

    The budgets in the header must be the budgets this run was
    given: the partition was cut under them, and a splitter asked
    for other budgets cannot re-cut from chunk records, so it
    refuses the index and reads the text, where its own partition
    still can. The same refusal covers a malformed index --
    offsets, counts, name ids and spans are all bounds-checked
    here, because a streamed index that does not describe the SA
    beside it must cost a slow build, not a wrong one. What is
    trusted is what version 3 trusted: that the digests and spans
    the frontend composed name the text they claim to.
    """
    if not index_bytes or os.environ.get("OCAML_SA_NO_SPLIT_INDEX") not in (None, "", "0"):
        return None
    try:
        nl = index_bytes.index(b"\n")
        head = index_bytes[:nl].split(b" ")
        if (len(head) != 6 or head[0] != b"ocaml-sa-split-index"
                or head[1] != b"4" or int(head[2]) != sa_len
                or head[3] != b"-"):
            return None
        if int(head[4]) != budget_lines or int(head[5]) != budget_funcs:
            sys.stderr.write(
                "ocaml-sa: separate: the partition index was cut "
                "under budgets %s/%s, this run asked %d/%d; reading "
                "the text\n" % (head[4].decode(), head[5].decode(),
                                budget_lines, budget_funcs))
            return None
        buf = index_bytes
        base = nl + 1
        end = len(buf)

        def u32s(off, count):
            if count < 0 or off < base or off + 4 * count > end:
                raise ValueError("partition index out of bounds")
            return struct.unpack_from("<%dI" % count, buf, off)

        def u32(off):
            return u32s(off, 1)[0]

        pos = base
        preamble_end = u32(pos)
        pos += 4
        if preamble_end > sa_len:
            raise ValueError("preamble past the SA")
        n_chunks = u32(pos)
        pos += 4
        if n_chunks == 0 or n_chunks > 100000:
            raise ValueError("chunk count %d" % n_chunks)
        n_notes = u32(pos)
        pos += 4
        notes = []
        for _ in range(n_notes):
            size = u32(pos)
            pos += 4
            if pos + size > end:
                raise ValueError("note out of bounds")
            notes.append(buf[pos:pos + size].decode())
            pos += size
        blob_len = u32(pos)
        pos += 4
        if pos + blob_len > end:
            raise ValueError("name blob out of bounds")
        blob = buf[pos:pos + blob_len]
        pos += blob_len
        n_names = u32(pos)
        pos += 4
        offsets = u32s(pos, n_names + 1)
        pos += 4 * (n_names + 1)
        if (offsets[0] != 0 or offsets[-1] != blob_len
                or any(a > b for a, b in zip(offsets, offsets[1:]))):
            raise ValueError("name offsets do not describe the blob")

        def name_bytes(name_id):
            if name_id >= n_names:
                raise ValueError("name id %d" % name_id)
            return blob[offsets[name_id]:offsets[name_id + 1]]

        directory = u32s(pos, n_chunks)
        pos += 4 * n_chunks
        chunks = []
        seen_names = set()
        total_funcs = 0
        for record_off in directory:
            pos = base + record_off
            (name_id, unit_id, runtime, sa_lines, n_consts) = u32s(pos, 5)
            pos += 20
            if pos + 16 > end or runtime not in (0, 1):
                raise ValueError("chunk record out of bounds")
            content_digest = buf[pos:pos + 16].hex()
            pos += 16
            name = name_bytes(name_id).decode()
            if name in seen_names or "/" in name or name in ("", ".", ".."):
                raise ValueError("chunk name %r" % name)
            seen_names.add(name)
            unit = None if unit_id == 0xFFFFFFFF \
                else name_bytes(unit_id).decode()

            def spans(item_size):
                nonlocal pos
                count = u32(pos)
                pos += 4
                flat = u32s(pos, count * item_size)
                pos += 4 * count * item_size
                return count, flat

            def check_spans(flat, first):
                for i in range(first, len(flat), 3 if first else 2):
                    if flat[i] > flat[i + 1] or flat[i + 1] > sa_len:
                        raise ValueError("span out of bounds")

            _, extern_spans = spans(2)
            check_spans(extern_spans, 0)
            _, foreign = spans(3)
            check_spans(foreign, 1)
            _, const_spans = spans(2)
            check_spans(const_spans, 0)
            if len(const_spans) // 2 != n_consts:
                raise ValueError("const count disagrees with its spans")
            n_funcs, funcs = spans(3)
            check_spans(funcs, 1)
            total_funcs += n_funcs
            _, init_ids = spans(1)
            _, segment_ids = spans(1)
            chunks.append({
                "name": name, "unit": unit, "runtime": bool(runtime),
                "sa_lines": sa_lines, "n_consts": n_consts,
                "content_digest": content_digest,
                "extern_spans": extern_spans, "foreign": foreign,
                "const_spans": const_spans, "funcs": funcs,
                "n_funcs": n_funcs,
                "inits": [name_bytes(i).decode() for i in init_ids],
                "segments": [name_bytes(i).decode() for i in segment_ids],
                "foreign_names": sorted(
                    name_bytes(foreign[i])
                    for i in range(0, len(foreign), 3)),
            })
        if total_funcs == 0:
            raise ValueError("partition places no functions")
        return {"preamble_end": preamble_end, "notes": notes,
                "blob": blob, "offsets": offsets, "chunks": chunks}
    except (ValueError, IndexError, UnicodeDecodeError,
            struct.error) as e:
        sys.stderr.write("ocaml-sa: separate: unreadable partition "
                         "index (%s); reading the text\n" % e)
        return None


def partition_chunk_pieces(chunk, preamble, view):
    """One chunk's .sa pieces from its partition record.

    The same pieces chunk_pieces builds from items, in the same
    order: comment, preamble, extern heads, foreign declarations,
    a blank, const heads, then a blank and the item per function.
    The spans are the frontend's, the bytes are the SA's, and a
    stale chunk is the only one that pays for slicing them.
    """
    out = [("// %s, split from the whole-program .sa after DCE by "
            "scripts/split_units.py" % chunk["name"]).encode()]
    out.extend(preamble)
    spans = chunk["extern_spans"]
    for i in range(0, len(spans), 2):
        out.append(view[spans[i]:spans[i + 1]])
    foreign = chunk["foreign"]
    for i in range(0, len(foreign), 3):
        head = bytes(view[foreign[i + 1]:foreign[i + 2]])
        if not head.endswith(b":"):
            die("function header without its colon: %r" % head[:120])
        out.append(b"@export " + head[1:-1])
    out.append(b"")
    spans = chunk["const_spans"]
    for i in range(0, len(spans), 2):
        out.append(view[spans[i]:spans[i + 1]])
    funcs = chunk["funcs"]
    for i in range(0, len(funcs), 3):
        out.append(b"")
        out.append(view[funcs[i + 1]:funcs[i + 2]])
    return out


def partition_name(partitioned, name_id):
    offsets = partitioned["offsets"]
    return partitioned["blob"][offsets[name_id]:offsets[name_id + 1]]


def parse(sa):
    """Items in order, trivia attached to the item it precedes.

    The fallback for a .sa without an index: --no-dce output, a saved
    file, a shape the index could not spell. Same rules as the DCE
    parse, because this script reads DCE's output and two parsers
    disagreeing about where a comment belongs is a silly way to lose
    one. Anything that is not an extern, a const or a function
    definition stops the build: the frontend does not emit it today,
    and if it starts to, someone has to decide which object it
    belongs in rather than have this script guess.
    """
    if isinstance(sa, (bytes, bytearray)):
        sa = sa.decode()
    items, pending, cur, preamble = [], [], None, None
    trivia_of, body_of = {}, {}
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
            cur = Item({"func": b"f", "const": b"c",
                        "extern": b"e"}[kind], name.encode(), len(items))
            cur._head = line.encode()
            trivia_of[cur.order] = trivia
            body_of[cur.order] = []
            m = re.search(r"vtable \{ call = @(%s) \}" % IDENT, line) \
                if kind == "const" else None
            cur.vt = m.group(1).encode() if m else None
            items.append(cur)
        elif cur is not None:
            body_of[cur.order].extend(pending)
            pending = []
            body_of[cur.order].append(line)
        else:
            die("line before any item: %r" % line[:120])
    for it in items:
        body = body_of[it.order]
        it.nbody = len(body)
        it.nlines = len(trivia_of[it.order]) + 1 + len(body)
        it._text = "\n".join(trivia_of[it.order]
                             + [it._head.decode()] + body).encode()
        # Direct calls and const addresses, which is all a body can
        # name. `&name` also spells the address of a local register
        # in extern calls, so the partition filters amps against the
        # consts the program defines. Calls inside comments count
        # too, and that direction is safe: it can only add an extern
        # declaration or a const copy that nothing uses. The index
        # answers the same question with the same rules.
        for line in body:
            if "call @" in line:
                it.calls.update(n.encode()
                                for n in CALL_REF.findall(line))
            if "&" in line:
                it.amps.update(n.encode()
                               for n in AMP_REF.findall(line))
        it.calls = list(it.calls)
        it.amps = list(it.amps)
    return [l.encode() for l in (preamble or [])], items


# ---------- the partition ----------

def partition(items, budget_lines, budget_funcs):
    funcs = {it.name: it for it in items if it.kind == b"f"}
    consts = {it.name: it for it in items if it.kind == b"c"}
    externs = {it.name: it for it in items if it.kind == b"e"}
    if len(funcs) + len(consts) + len(externs) != len(items):
        die("duplicate top-level names in the .sa; the frontend's counters "
            "should make that impossible")
    if b"main" not in funcs:
        die("no @main in the .sa, so there is nothing to link around")
    vt = {}
    for name, it in consts.items():
        if it.vt:
            if it.vt not in funcs:
                die("vtable %s names %s, which the program does not define"
                    % (name.decode(), it.vt.decode()))
            vt[name] = it.vt
    # An &name is a const reference only if this program defines
    # that const; the rest is address-of-local in the runtime. The
    # filter lands on the item itself rather than in a parallel
    # refs table the chunk phase then has to look up per function.
    for name, it in funcs.items():
        it.amps = [c for c in it.amps if c in consts]
        for c in it.calls:
            if c not in funcs and c not in externs:
                die("%s calls @%s, which is neither defined nor declared"
                    % (name.decode(), c.decode()))

    # Segment functions are main's own bookkeeping, not a unit: the
    # scale section moves initialization calls into
    # ocaml_init_segment_N when main would grow past its gate, and
    # the init-name regex would otherwise read "segment" as a unit
    # name and give main's calls their own object. They ride with
    # the runtime, beside the main that calls them, and name the
    # init chunks they call through externs like main does.
    # Name shapes by hand rather than regex: this runs over every
    # function in the program, and three re.match calls per name
    # were a visible slice of the partition on an edit. The shapes
    # are the regexes they replace -- ocaml_init_segment_<digits>,
    # ocaml_init_<unit>_<digits> with a non-empty unit.
    def init_unit(name):
        # The unit an init chunk belongs to, or None.
        if not name.startswith(b"ocaml_init_"):
            return None
        rest = name[len(b"ocaml_init_"):]
        unit, sep, digits = rest.rpartition(b"_")
        if not sep or not unit or not digits.isdigit():
            return None
        return unit

    segments = [it for it in items if it.kind == b"f"
                and it.name.startswith(b"ocaml_init_segment_")
                and it.name[len(b"ocaml_init_segment_"):].isdigit()]
    segment_names = {it.name for it in segments}
    inits = [it for it in items
             if it.kind == b"f" and init_unit(it.name) is not None
             and it.name not in segment_names]
    hand = [it for it in items if it.kind == b"f"
            and not it.name.startswith((b"ocaml_fn_", b"ocaml_init_"))
            and it.name != b"main"] + segments
    # A unit owns its init chunks and everything they reach through
    # vtables. Init names carry a global counter as the last field,
    # so the unit is everything before it, digits in unit names
    # included.
    units, order, owner, notes = {}, [], {}, []
    inits_of = {}
    for it in inits:
        unit = init_unit(it.name)
        if unit not in units:
            units[unit] = []
            inits_of[unit] = []
            order.append(unit)
        inits_of[unit].append(it.name)
    for unit in order:
        stack = list(inits_of[unit])
        while stack:
            name = stack.pop()
            if name in owner:
                if owner[name] != unit:
                    notes.append("%s is reachable from %s and %s; it stays "
                                 "in %s and the other unit names it through "
                                 "an extern vtable"
                                 % (name.decode(), owner[name].decode(),
                                    unit.decode(), owner[name].decode()))
                continue
            owner[name] = unit
            for c in funcs[name].amps:
                target = vt.get(c)
                if target and target.startswith(b"ocaml_fn_"):
                    stack.append(target)
    orphans = [n for n in funcs
               if n.startswith(b"ocaml_fn_") and n not in owner]
    if orphans:
        # DCE kept them, so something reaches them that is not an
        # init chunk -- main building a closure directly would do
        # it. They get their own unit rather than a guess.
        units[b"Ocaml_sa_shared"] = []
        order.append(b"Ocaml_sa_shared")
        for n in orphans:
            owner[n] = b"Ocaml_sa_shared"
        notes.append("%d generated functions are not reachable from any "
                     "init chunk; they went into Ocaml_sa_shared (%s)"
                     % (len(orphans),
                        ", ".join(n.decode()
                                  for n in sorted(orphans)[:5])))
    for name, unit in owner.items():
        units[unit].append(funcs[name])

    chunks = [{"name": "runtime", "unit": None, "runtime": True,
               "funcs": hand + [funcs[b"main"]]}]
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
            # The chunk's name and unit are spelled in file names
            # and the manifest, so they decode here, once per chunk;
            # item names stay bytes.
            uname = unit.decode()
            name = uname if len(parts) == 1 else "%s.part%d" % (uname, i + 1)
            chunks.append({"name": name, "unit": uname, "runtime": False,
                           "funcs": part})
    seen = [it.name for ch in chunks for it in ch["funcs"]]
    if len(seen) != len(funcs) or set(seen) != set(funcs):
        die("the partition lost or duplicated functions (%d placed, %d in "
            "the program); refusing to link a program that is not the one "
            "DCE produced" % (len(seen), len(funcs)))
    return chunks, funcs, consts, externs, vt, notes


def chunk_sets(chunk, funcs, consts, externs, vt):
    """The header sets a chunk's text is built from.

    Shared by the pieces and by the identity, because the two
    disagreeing about which consts a chunk carries is exactly the
    stale-object shape the identity exists to avoid: the identity
    must name everything the pieces would place, no more and no
    less.
    """
    local = {it.name for it in chunk["funcs"]}
    wanted_consts, foreign, used_externs = set(), set(), set()
    for it in chunk["funcs"]:
        wanted_consts.update(it.amps)
        for c in it.calls:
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
    return wanted_consts, foreign, used_externs


def chunk_identity(chunk, preamble, funcs, consts, externs, vt, orders,
                   view, stamp_inputs):
    """A chunk's identity without hashing its text, or None.

    None when any function lacks a kept digest -- a version 1 or 2
    index, or the text path -- and the caller falls back to hashing
    the pieces, the identity this replaces.

    The preimage is a line list with a count before each section,
    so section boundaries cannot shift: the identity version and
    stamp inputs, the chunk name (it is spelled in the header
    comment), the preamble lines, the extern heads in program
    order, the foreign declarations as placed, the const heads,
    and each function's kept digest in chunk order. Every element
    is a single line -- heads and preamble by construction, digests
    hex, stamp inputs json -- so joining with newlines is an
    unambiguous encoding. What is not here is as deliberate: the
    budgets, because the partition they produced is already in the
    sets and the function list, and the linker, because it does
    not change the object; the build stamp carries that for the
    relink decision. The line count is the pieces' arithmetic
    without the pieces.
    """
    if any(it.digest is None for it in chunk["funcs"]):
        return None
    wanted_consts, foreign, used_externs = chunk_sets(
        chunk, funcs, consts, externs, vt)
    in_order = orders.__getitem__
    lines = [CHUNK_IDENTITY, stamp_inputs,
             chunk["name"].encode(),
             str(len(preamble)).encode()]
    lines.extend(preamble)
    used = sorted(used_externs, key=in_order)
    lines.append(str(len(used)).encode())
    for name in used:
        lines.append(bytes(externs[name].head_piece(view)))
    foreign_ordered = sorted(foreign, key=in_order)
    lines.append(str(len(foreign_ordered)).encode())
    for name in foreign_ordered:
        head = bytes(funcs[name].head_piece(view))
        if not head.endswith(b":"):
            die("function header without its colon: %r" % head[:120])
        lines.append(b"@export " + head[1:-1])
    wanted = sorted(wanted_consts, key=in_order)
    lines.append(str(len(wanted)).encode())
    for name in wanted:
        lines.append(bytes(consts[name].head_piece(view)))
    lines.append(str(len(chunk["funcs"])).encode())
    for it in chunk["funcs"]:
        lines.append(it.digest)
    # The content digest is the MD5 of the identity lines past the
    # stamp inputs -- the same lines bin/dce.ml composes when it
    # hands over the partition (index version 4), because MD5 is
    # the digest that pass already builds kept identities from --
    # and the stamp inputs only this script knows wrap it under
    # sha256. Either path therefore names a chunk identically, and
    # alternating streamed and kept-.sa builds hits the same stamps.
    content = hashlib.md5(b"\n".join(lines[2:])).hexdigest()
    digest = hashlib.sha256(
        CHUNK_IDENTITY + b"\n" + stamp_inputs + b"\n"
        + content.encode()).hexdigest()
    # The pieces' line arithmetic: comment, preamble, externs,
    # foreign, a blank, consts, then a blank and the item per
    # function.
    sa_lines = (1 + len(preamble) + len(used) + len(foreign_ordered)
                + 1 + len(wanted))
    for it in chunk["funcs"]:
        sa_lines += 2 + (it.nlines - 1 if it.nlines is not None
                         else bytes(it.text_piece(view)).count(b"\n"))
    return digest, sorted(foreign), sorted(wanted_consts), sa_lines


def chunk_pieces(chunk, preamble, funcs, consts, externs, vt, orders,
                 view):
    """One chunk's .sa as pieces, in the order the joined file had.

    The pieces are slices of the SA (memoryviews, no copy) and the
    small synthesized heads. Writing them with a newline after each
    is writing the joined text, so a stale chunk never pays for a
    join of its text, and an unchanged one is never built at all:
    its identity came from the index digests. The line count is
    arithmetic on the same pieces: one newline per piece from the
    join, plus each function item's internal newlines, which the
    index's line count knows (trivia, head and kept body, minus the
    last line's own newline, which the span excludes and the join
    puts back). A version 1 index does not carry the count, and
    there the scan over the piece is the fallback.
    """
    wanted_consts, foreign, used_externs = chunk_sets(
        chunk, funcs, consts, externs, vt)

    def in_order(names):
        # Program order, keyed by the dict's own getitem: a Python
        # key function per name was a visible slice of the chunks
        # phase on an edit.
        return sorted(names, key=orders.__getitem__)

    out = []
    out.append(("// %s, split from the whole-program .sa after DCE by "
                "scripts/split_units.py" % chunk["name"]).encode())
    out.extend(preamble)
    for name in in_order(used_externs):
        out.append(externs[name].head_piece(view))
    for name in in_order(foreign):
        head = bytes(funcs[name].head_piece(view))
        if not head.endswith(b":"):
            die("function header without its colon: %r" % head[:120])
        # The definition's own header, so the signature cannot drift
        # from the body in the other object.
        out.append(b"@export " + head[1:-1])
    out.append(b"")
    for name in in_order(wanted_consts):
        out.append(consts[name].head_piece(view))
    sa_lines = len(out)
    for it in chunk["funcs"]:
        out.append(b"")
        piece = it.text_piece(view)
        out.append(piece)
        sa_lines += 2
        if it.nlines is not None:
            sa_lines += it.nlines - 1
        else:
            sa_lines += bytes(piece).count(b"\n")
    return out, sorted(foreign), sorted(wanted_consts), sa_lines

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


LABEL_TEXT = re.compile(r"(?m)^(\.?%s):" % IDENT)
STUB_TEXT = re.compile(
    r"(?m)^# ocaml-sci stub for extern (%s):[^\n]*\n"
    r"(?:%s:[^\n]*\n)?(?:    (?!\.)[^\n]*\n)*" % (IDENT, IDENT))


def strip_stubs_text(text):
    """strip_stubs over the whole text, for the same reason the label
    guard below moved there: the line loop was Python running under
    the GIL inside the worker threads, twelve million lines of it on
    a cold build, and the regex engine does the scan in C."""
    removed = []

    def drop(m):
        removed.append(m.group(1))
        return ""

    return STUB_TEXT.sub(drop, text), removed


def defined_labels(lines):
    return set(LABEL_TEXT.findall("\n".join(lines)))


def check_local_refs_text(name, text):
    # Two regex scans in C, then care only where care is needed. The
    # line-by-line version stripped string literals out of every line
    # that spelled .L, which on ococ was most of the guard's eleven
    # seconds; but a reference only matters when its label is missing,
    # and missing labels are rare. String data is still not a
    # reference -- an exception named Deep.Lost puts ".Lost" inside an
    # .ascii -- so each candidate is checked against the lines it
    # actually appears on, strings and comments excluded, exactly as
    # the slow version judged every line.
    defined = set(LABEL_TEXT.findall(text))
    candidates = set(LOCAL_REF.findall(text)) - defined
    missing = set()
    for ref in candidates:
        start = 0
        while True:
            i = text.find(ref, start)
            if i < 0:
                break
            a = text.rfind("\n", 0, i) + 1
            b = text.find("\n", i)
            line = text[a:len(text) if b < 0 else b]
            if not line.lstrip().startswith("#"):
                if '"' in line:
                    line = STRING_LIT.sub('""', line)
                if ref in LOCAL_REF.findall(line):
                    missing.add(ref)
                    break
            start = i + len(ref)
    if missing:
        die("%s references local labels the prelude strip removed (%s). "
            "Some instruction shape reaches for a backend helper -- SA "
            "`alloc` and the heap allocator are the known pair -- and "
            "that helper has to become a real symbol before this program "
            "can link separately. docs/SEPLINK.md has the ask."
            % (name, ", ".join(sorted(missing)[:8])))


def check_local_refs(name, lines):
    check_local_refs_text(name, "\n".join(lines))


def check_prelude_asm(text, extern_names):
    """The two prelude checks, shared by --runtime and the strip.

    The prelude must define every builtin the program declared --
    --runtime emits no stub for a name it does not know, and the
    linker would eventually say so, but by then the name is one
    undefined symbol among thousands of lines of build output --
    and it must not validate code pointers against its own text,
    because a unit's functions are not inside those bounds.
    sa_task_spawn is the backend helper that did that in whole-
    program mode; --runtime drops the range check and keeps the
    null check, and threads are the reason to keep watching it
    rather than trusting the mode's promise.
    """
    if "sa_text_end]" in text or "sa_text_begin]" in text:
        die("the runtime prelude checks code pointers against "
            "sa_text_begin/sa_text_end, which cover only the runtime "
            "object once units link separately. That check needs "
            "linker-provided bounds or none at all; see "
            "docs/SEPLINK.md.")
    defined = set(LABEL_TEXT.findall(text))
    missing = [n for n in extern_names if n not in defined]
    if missing:
        die("the backend defines no builtin for %s, so the single "
            "file would have carried an exit-99 stub. Separate "
            "linking refuses to invent one."
            % ", ".join(sorted(missing)))


# What an object unit must never carry. A backend that ignored
# --object, or a regression in the mode itself, would hand back
# the whole-program shape: _start, the heap's .equ and state, and
# exit-99 stubs that shadow real definitions in other objects.
# Linking that runs and is wrong, which is the one outcome the
# guards exist to refuse. Three anchored byte searches in C, on
# text already in hand for the line count, is the whole price.
OBJECT_FORBIDDEN = re.compile(
    rb"(?m)^(_start:|# ocaml-sci stub for extern |\.equ SA_HEAP_BYTES)")


def check_object_asm(name, data):
    m = OBJECT_FORBIDDEN.search(data)
    if m:
        die("%s came back from --object carrying %r, which belongs "
            "to the runtime prelude or to no object at all. The "
            "backend ignored the mode or regressed in it; refusing "
            "to link a unit with a private heap or a stub shadowing "
            "a real definition." % (name, m.group(1).decode()))


# The direct-.o counterpart: no .s text reaches this script, so
# the same three shapes are read off the ELF instead -- a defined
# _start, the heap's symbols (sa_heap, and SA_HEAP_BYTES as the
# absolute symbol the .equ becomes), and a defined extern the
# chunk does not own, which is what an exit-99 stub is once the
# comment that named it is gone. Around those, the object has to
# be the relocatable x86-64 ELF the mode promises, carry only
# sections an object unit is known to carry, and define every
# function the partition handed it; anything else is the backend
# ignoring or regressing in the mode, and linking it is the
# outcome the guards exist to refuse. Undefined symbols are the
# linker's to name, as in object mode, and the missing-builtin
# check stays on the prelude text, which still goes through as.
OBJECT_SECTIONS = {".text", ".rodata", ".data", ".data.rel.ro",
                   ".bss", ".note.GNU-stack"}
# Backend COMDAT / function sections (audit 2026-12-26): regalloc
# and FS recipes emit per-helper .text.sa_pr_*/.text.sa_pk_* and
# per-const .rodata.sa_k_<md5> COMDAT groups, and SA_FUNCTION_SECTIONS
# emits .text.sa_f_<fn>.  These are legal object-unit sections, but
# only in the exact shape the backend spells: PROGBITS, alloc+exec
# (text) or alloc-only (rodata), no write/TLS/merge flags, a real
# SHT_GROUP whose COMDAT signature is the section suffix and whose
# member list names the section (group flag required except plain
# function sections), and no duplicate section name in one object
# (a duplicate sa_k_ is the backend const-dedup bug, not a shape to
# link).  Anything else keeps the old refusal.
OBJECT_TEXT_SECTION = re.compile(
    r"^\.text\.(sa_f_|sa_pr_|sa_ep_|sa_pk_)[A-Za-z0-9_.$-]+$")
OBJECT_RODATA_SECTION = re.compile(r"^\.rodata\.(sa_k_[0-9a-f]{32})$")
OBJECT_HEAP_SYMBOLS = {"_start", "sa_heap", "SA_HEAP_BYTES",
                       "sa_modstate_tab"}


def check_object_elf(name, data, func_names, extern_names):
    def bad(why):
        die("%s came back from --emit-obj %s. The backend ignored "
            "the mode or regressed in it; refusing to link it."
            % (name, why))
    if len(data) < 64 or data[:4] != b"\x7fELF" \
            or data[4] != 2 or data[5] != 1:
        bad("as something that is not a 64-bit little-endian ELF "
            "(%d bytes, head %r)" % (len(data), data[:8]))
    (e_type, e_machine) = struct.unpack_from("<HH", data, 16)
    if e_type != 1 or e_machine != 62:
        bad("as ELF type %d machine %d, not an x86-64 relocatable"
            % (e_type, e_machine))
    (e_shoff,) = struct.unpack_from("<Q", data, 0x28)
    (e_shentsize, e_shnum, e_shstrndx) = struct.unpack_from(
        "<HHH", data, 0x3a)
    if e_shoff == 0 or e_shentsize < 64 or e_shnum == 0 \
            or e_shstrndx >= e_shnum \
            or e_shoff + e_shentsize * e_shnum > len(data):
        bad("with a section table this script cannot place "
            "(shoff %d, %d sections)" % (e_shoff, e_shnum))
    sections = []
    for i in range(e_shnum):
        (sh_name, sh_type, sh_flags, _addr, sh_off, sh_size,
         sh_link, _info, _align, sh_entsize) = struct.unpack_from(
            "<IIQQQQIIQQ", data, e_shoff + i * e_shentsize)
        sections.append([sh_name, sh_type, sh_flags, sh_off,
                         sh_size, sh_link, sh_entsize, "", _info])
    shstr = sections[e_shstrndx]
    shstrtab = data[shstr[3]:shstr[3] + shstr[4]]

    def cstr(tab, off):
        if off >= len(tab):
            return ""
        end = tab.find(b"\0", off)
        return tab[off:len(tab) if end < 0 else end].decode(
            errors="replace")

    for s in sections:
        s[7] = cstr(shstrtab, s[0])
    symtab = next((s for s in sections if s[1] == 2), None)
    if symtab is None or symtab[6] < 24 \
            or symtab[5] >= len(sections):
        bad("with no usable symbol table, so nothing here can "
            "tell a stub from a definition")
    strtab_sec = sections[symtab[5]]
    strtab = data[strtab_sec[3]:strtab_sec[3] + strtab_sec[4]]
    defined = set()
    for (st_name, _info, _other, st_shndx, _value,
         _size) in struct.iter_unpack(
            "<IBBHQQ", data[symtab[3]:symtab[3] + symtab[4]]):
        if st_shndx != 0 and st_name:
            defined.add(cstr(strtab, st_name))
    symbols = [cstr(strtab, st_name)
               for (st_name, _i, _o, _x, _v, _z) in
               struct.iter_unpack(
                   "<IBBHQQ", data[symtab[3]:symtab[3] + symtab[4]])]
    groups = {}
    for g in sections:
        if g[1] != 17:  # SHT_GROUP
            continue
        if g[5] != sections.index(symtab) or g[8] >= len(symbols) \
                or g[4] < 4 or g[4] % 4:
            bad("carrying a malformed SHT_GROUP section")
        words = struct.unpack_from("<%dI" % (g[4] // 4), data, g[3])
        if words[0] != 1:  # GRP_COMDAT
            bad("carrying a non-COMDAT SHT_GROUP section")
        groups[symbols[g[8]]] = set(words[1:])
    seen_sections = set()
    for idx, s in enumerate(sections):
        if not s[2] & 0x2 or s[7] in OBJECT_SECTIONS:
            continue
        m = OBJECT_TEXT_SECTION.match(s[7])
        want_flags = 0x6  # ALLOC|EXEC
        if m is None:
            m = OBJECT_RODATA_SECTION.match(s[7])
            want_flags = 0x2  # ALLOC, read-only const
        if m is None:
            bad("carrying allocatable section %r, which no object "
                "unit is known to carry" % s[7])
        if s[7] in seen_sections:
            bad("carrying duplicate section %r; same-content consts "
                "must be deduplicated by the backend, not defined "
                "twice in one object" % s[7])
        seen_sections.add(s[7])
        if s[1] != 1:  # SHT_PROGBITS
            bad("carrying section %r of type %d, not PROGBITS"
                % (s[7], s[1]))
        suffix = s[7].split(".", 2)[2]
        if s[2] == want_flags and s[7].startswith(".text.sa_f_"):
            continue  # plain function section, no group promised
        if s[2] != want_flags | 0x200:  # + SHF_GROUP
            bad("carrying section %r with flags %#x, not the "
                "backend COMDAT shape %#x" % (s[7], s[2],
                                              want_flags | 0x200))
        if suffix not in groups or idx not in groups[suffix]:
            bad("carrying COMDAT section %r whose group signature "
                "is not %r or does not list the section"
                % (s[7], suffix))
        if suffix not in defined:
            bad("carrying COMDAT section %r without defining its "
                "signature %r" % (s[7], suffix))
    heap = sorted(defined & OBJECT_HEAP_SYMBOLS)
    if heap:
        bad("defining %s, which belongs to the runtime prelude; "
            "linking it would give the unit a private heap or a "
            "second entry point" % ", ".join(heap))
    own = set(func_names) | {"sa_f_" + n for n in func_names}
    stubs = sorted((defined & set(extern_names)) - own)
    if stubs:
        bad("defining %s, externs this chunk does not own; that "
            "is an exit-99 stub shadowing the real definition in "
            "another object" % ", ".join(stubs[:8]))
    missing = [n for n in func_names
               if n not in defined and "sa_f_" + n not in defined]
    if missing:
        bad("without defining %s, functions the partition handed "
            "it" % ", ".join(sorted(missing)[:8]))


def finish_asm(chunk, text, extern_names):
    text, stubs = strip_stubs_text(text)
    glue = []
    if chunk["runtime"]:
        # The prelude stays whole, after the checks both modes share.
        check_prelude_asm(text, extern_names)
        glue.append("# builtins the units call by bare name")
        for n in sorted(extern_names):
            glue.append("    .globl %s" % n)
        kept = text
        joiner = "\n"
    else:
        m = re.search(r"(?m)^    \.globl sa_f_", text)
        d = re.search(r"(?m)^[ \t]*\.section \.data[ \t]*$", text)
        if m is None or d is None or d.start() < m.start():
            die("%s: the backend's .s no longer has the shape this script "
                "strips (functions under .globl sa_f_, then .rodata, then "
                ".section .data). Read the new output before trusting a "
                "guess." % chunk["name"])
        head = [l for l in text[:m.start()].split("\n")
                if l.startswith("# generated") or ".intel_syntax" in l
                or l.strip() == ".text"]
        body = text[m.start():d.start()]
        if body.endswith("\n"):
            body = body[:-1]
        kept = "\n".join(head + [body]) if body else "\n".join(head)
        check_local_refs_text(chunk["name"], kept)
        joiner = "\n"
    # Bare-name aliases: the backend calls an extern as `ocaml_alloc`
    # and defines the function as `sa_f_ocaml_alloc`.
    glue.append("# bare names for the functions this object defines")
    glue.append("    .text")
    for it in chunk["funcs"]:
        name = it if isinstance(it, str) else it.name
        if name == "main":
            continue
        glue.append("    .globl %s" % name)
        glue.append("    .set %s, sa_f_%s" % (name, name))
    return kept + joiner + "\n".join(glue) + "\n", stubs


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


BATCH_LINE = re.compile(
    r"build-asm batch files=(\d+) jobs=(\d+) cache_hits=(\d+) "
    r"misses=(\d+) failures=(\d+) total=([0-9.]+)s")
FILE_LINE = re.compile(r"^\[timing\] build-asm load_parse=.* total=([0-9.]+)s")


def run_backend_batch(backend, paths, jobs, cache_dir, mode="object"):
    """Every stale chunk through one backend invocation.

    bear's batch mode (9449e68, in the pin since f8a20a0) forks
    its own pool over the file list and caches each unit's .s on a digest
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

    That backend cache was opt-in at the f4454a7 pin
    (OCAML_SA_BACKEND_CACHE=1), because there its
    cold key computation costs far more than the work it can
    save: on ococ 0.1.24's 321 chunks, none of which imports
    anything, dependency_manifest plus digest plus the env scan
    took about 109s of CPU against 33.6s for the backend's real
    work, and the end-to-end cold build fell from 123-160s to
    65.5s with it off. Our own stamps already cover the common
    cases before the backend runs at all -- a hot no-op never
    reaches the splitter, and an unchanged chunk keeps its .o
    on a digest of its content, the backend's identity, every
    SA_* switch and the mode -- so the backend cache changes
    no output, only who recomputes what. Bear's 5333edd
    single-file fast path priced the key like the chunks it
    keys (same 320 ococ 0.1.24 chunks: no cache 31.50s wall /
    33.70s CPU, cold cache 31.50s / 34.85s, hot cache 3.18s /
    1.26s with 320/320 hits), so at the 5333edd pin the cache
    is back on by default and OCAML_SA_NO_CACHE=1 is the off
    switch for comparison. A hit and a recompile are the same
    object by construction of the key plus the SA_* namespace
    below: bear's key at the e81e0c6 pin does not name
    SA_SLOT_SHARE/SA_IMM32_MOV, so the cache directory is split
    by the full SA_* digest before the backend sees it. The
    switch is deliberately not in any stamp:
    stamps name outputs, and this switch does not change one.

    --timing is on so the summary can say hits and misses instead
    of guessing, and the per-file totals sum to the backend work
    the batch wall hides. Profile and timing lines don't reach
    the terminal; everything else does, fn-size warnings above
    all, because those are the backend telling the user something
    true about their program.

    In direct mode (the default) the same invocation carries
    --emit-obj (bear 7fc4ec6): each chunk's .o is written by the
    backend's encoder, and a shape it does not know falls back
    whole-unit to as inside the backend, uncached there because
    the assembler's version is not in its cache key. The flag
    rides in bear's flags string, so his cache cannot serve a
    .s where a .o belongs or the reverse, and the mode in our
    stamp inputs keeps our own objects apart the same way.
    Fallback lines are counted into the manifest rather than
    only scrolling past: a fallback is correct and slower, and
    the count is how a new backend shape announces itself. The
    runtime prelude stays on as either way, because x87, lock,
    rep and syscall live there and nowhere else.
    """
    if not paths:
        return {"wall_s": 0.0, "work_s": 0.0, "hits": 0, "misses": 0,
                "files": 0, "fallbacks": []}
    cmd = [backend, "build-asm", "--timing", "--jobs", str(jobs)]
    if mode.startswith("object"):
        # The mode is in bear's cache key (the flags string), so a
        # cache shared with legacy builds cannot serve a
        # whole-program .s to an object build or the reverse
        # (measured: switching modes misses, switching back hits).
        cmd.append("--object")
        if mode == "object+direct-o":
            cmd.append("--emit-obj")
    if cache_dir and os.environ.get("OCAML_SA_NO_CACHE") in (None, "", "0"):
        # Namespace by every SA_* variable: bear's cache key at the
        # e81e0c6 pin names SA_NO_INLINE but not the density
        # switches SA_SLOT_SHARE/SA_IMM32_MOV (compile.sh turns all
        # three on by default), so without this a stamp change
        # could still be served the other setting's object. Each
        # setting keeps its own cache and switching back hits it.
        namespaced = os.path.join(cache_dir,
                                  "saenv-" + sa_env_digest()[:16])
        # The backend creates the cache directory with a plain
        # mkdir, so the namespace's parent has to exist first.
        os.makedirs(namespaced, exist_ok=True)
        cmd += ["--cache-dir", namespaced]
    cmd += paths
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True)
    wall = time.time() - t0
    hits = misses = 0
    work = 0.0
    seen_batch = False
    rest = []
    fallbacks = []
    # OCAML_SA_BACKEND_PROFILE_LOG keeps the [timing]/[profile] lines
    # this function otherwise swallows, so a SA_PROFILE=1 pin-raise
    # reading can aggregate the backend's refusal buckets from the
    # same cold build it timed instead of paying for a second pass
    # over the chunks. Unset, nothing changes.
    profile_log = os.environ.get("OCAML_SA_BACKEND_PROFILE_LOG")
    if profile_log:
        with open(profile_log, "a") as fh:
            fh.write(r.stderr)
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
        if line.startswith("[emit-obj] fallback to as for "):
            fallbacks.append(line[len("[emit-obj] fallback to as for "):])
        rest.append(line)
    if rest:
        sys.stderr.write("\n".join(rest) + "\n")
    if r.returncode != 0:
        sys.stderr.write(r.stdout)
        die("backend batch of %d chunks failed with %d; the "
            "diagnostics above name the units" % (len(paths), r.returncode))
    if not seen_batch:
        die("the backend printed no batch summary, so it predates "
            "bear's batch mode (9449e68). The pin is f4454a7; point "
            "OCAML_SCI at a backend at least that new, or at none.")
    return {"wall_s": wall, "work_s": work, "hits": hits,
            "misses": misses, "files": len(paths),
            "fallbacks": fallbacks}


def finish_chunk(job):
    # The backend already ran, in one batch; this is what remains
    # on the Python side -- a guard in object mode, the whole
    # strip and glue in legacy mode -- plus as.
    # The job is plain data so it can cross to a process worker.
    name, runtime, func_names, sa_path, extern_names, digest, mode = job
    chunk = {"name": name, "runtime": runtime, "funcs": func_names}
    s_path = sa_path[:-3] + ".s"
    o_path = sa_path[:-3] + ".o"
    stamp_path = sa_path[:-3] + ".stamp"
    t0 = time.time()
    if mode == "object+direct-o":
        # No text at all: the backend wrote the object, by its
        # encoder or by falling back to as whole-unit, and the
        # guard reads the ELF for the shapes the text guard read
        # the .s for. A stale .s from an object-mode build is
        # removed rather than left to be mistaken for this
        # build's output; asm_lines is None, not invented.
        data = open(o_path, "rb").read()
        check_object_elf(name, data, func_names, extern_names)
        finish_s = time.time() - t0
        stubs, asm_lines = [], None
        if os.path.exists(s_path):
            os.remove(s_path)
        t_as = 0.0
    elif mode == "object":
        # No surgery: the backend emitted this unit's functions,
        # its consts and its bare-name aliases, and left the rest
        # undefined for the linker. What remains is the forbidden-
        # shape check and the line count, both over bytes, and
        # then as. An undefined local label survives into the
        # object and the linker names it, which is the loud guard
        # the strip used to need Python for.
        data = open(s_path, "rb").read()
        check_object_asm(name, data)
        finish_s = time.time() - t0
        stubs, asm_lines = [], data.count(b"\n")
        t_as = run(["as", "-o", o_path, s_path])
    else:
        text = open(s_path).read()
        finished, stubs = finish_asm(chunk, text, extern_names)
        finish_s = time.time() - t0
        open(s_path, "w").write(finished)
        asm_lines = finished.count("\n")
        t_as = run(["as", "-o", o_path, s_path])
    open(stamp_path, "w").write(digest + "\n")
    return name, t_as, False, finish_s, stubs, asm_lines


def choose_linker():
    # ld.lld links the big target's 326 objects in about 0.15s
    # against GNU ld's 0.4s warm, for about a megabyte of binary.
    # OCAML_SA_LD overrides, including back to plain ld; the build
    # stamp carries the choice, and scripts/frontend_cache.py
    # spells the same choice for its hot cutoff -- keep them in
    # step, or the hot path misses and only the chunk cutoff saves
    # the build.
    return (os.environ.get("OCAML_SA_LD")
            or shutil.which("ld.lld") or "ld")


def linker_args(linker):
    # ld.lld defaults to every hardware thread, and on the big
    # target that is slower than two: same 371 objects, output on
    # the workspace disk, five interleaved rounds, default wall
    # median 0.279s against --threads=2 at 0.190s, --threads=4 at
    # 0.213s and --threads=1 at 0.612s (2026-12-24 ld accounting;
    # user time is only about 0.1s, the rest is reading 110MB of
    # objects and writing the 91.6MB output through the page
    # cache, so extra threads mostly contend). Two is the default
    # regardless of --jobs: jobs sizes the frontend/backend pools
    # that have already drained by link time. OCAML_SA_LD_THREADS
    # overrides the count, 0 restores lld's own default by passing
    # no flag, and anything else dies loudly rather than silently
    # linking some other way. GNU ld takes no such flag, so the
    # default simply does not apply to it; asking for threads
    # explicitly with a non-lld linker is a contradiction and
    # dies. Thread count does not change the output, so it stays
    # out of the build stamp.
    raw = os.environ.get("OCAML_SA_LD_THREADS")
    if "lld" not in os.path.basename(linker):
        if raw is not None:
            die("OCAML_SA_LD_THREADS=%s but the linker is %s, "
                "which takes no --threads flag" % (raw, linker))
        return []
    if raw is None:
        return ["--threads=2"]
    try:
        n = int(raw)
    except ValueError:
        die("OCAML_SA_LD_THREADS=%r is not a thread count" % raw)
    if n < 0:
        die("OCAML_SA_LD_THREADS=%d is not a thread count" % n)
    return ["--threads=%d" % n] if n else []


def backend_identity(path, st):
    # Device, inode, size and nanosecond mtime: a backend rebuilt
    # in place moves the mtime, one replaced by rename moves the
    # inode, and either must miss every stamp even when the size
    # and the second-granularity mtime the old stamp carried happen
    # to match. Deliberately forging all four is tampering, the
    # same trust the index already gets. Spelled the same in
    # scripts/frontend_cache.py's hot cutoff -- keep them in step.
    return "%s:%d:%d:%d:%d" % (path, st.st_dev, st.st_ino,
                               st.st_size, st.st_mtime_ns)


def sa_env_items():
    # Every SA_* variable, because they steer backend emission and
    # bear adds new ones per segment (SA_INLINE_FALLIBLE,
    # SA_INLINE_DEPTH2, the inline caps): enumerating the known
    # ones here would silently keep the other setting's objects
    # the day a new switch appears. SA_NO_CONSTPROP rides along,
    # which is what retires the constprop-off objects when
    # compile.sh drops it. Spelled the same in
    # scripts/frontend_cache.py -- keep them in step.
    return sorted((k, v) for k, v in os.environ.items()
                  if k.startswith("SA_"))


def sa_env_digest():
    return hashlib.sha256(
        json.dumps(sa_env_items()).encode()).hexdigest()


def build_runtime_prelude(a, directory, pieces, extern_names,
                          stamp_inputs):
    """The one --runtime object: builtins, state, heap, _start.

    Its .sa is nothing but the preamble and the extern heads the
    program declared, because --runtime suppresses user functions
    and consts by design and emits a builtin because it was
    declared. The hand-written runtime and main are an ordinary
    --object chunk beside it, which is the split the legacy path
    could not make: there the runtime chunk had to carry the
    prelude and the functions together, since the strip kept or
    dropped the prelude whole.

    The stamp is the heads under the same stamp inputs the chunks
    carry, so a program that starts calling a new builtin, a
    rebuilt backend or an emission switch all rebuild it, and an
    edit that touches none of those does not. The runtime chunk's
    own identity already includes these heads, so the build stamp
    needs no separate term for the prelude. The object stays on
    `as` permanently, direct .o or not: the prelude is where x87,
    lock, rep, syscall and the .equ heap sizing live, a few
    percent of the instructions and nearly all of the shapes.
    """
    sa_path = os.path.join(directory, "runtime-prelude.sa")
    s_path = os.path.join(directory, "runtime-prelude.s")
    o_path = os.path.join(directory, "runtime-prelude.o")
    stamp_file = os.path.join(directory, "runtime-prelude.stamp")
    h = hashlib.sha256()
    h.update(b"ocaml-sa-runtime-prelude-1\n")
    h.update(stamp_inputs)
    for piece in pieces:
        h.update(b"\n")
        h.update(piece)
    digest = h.hexdigest()
    info = {"name": "runtime-prelude", "cached": False,
            "backend_s": 0.0, "as_s": 0.0, "asm_lines": None}
    if (os.environ.get("OCAML_SA_NO_CACHE") in (None, "", "0")
            and os.path.exists(sa_path) and os.path.exists(o_path)
            and os.path.exists(stamp_file)
            and open(stamp_file).read().strip() == digest):
        info["cached"] = True
        return o_path, info
    with open(sa_path, "wb") as f:
        for piece in pieces:
            f.write(piece)
            f.write(b"\n")
    info["backend_s"] = round(run(
        [a.backend, "build-asm", "--runtime", sa_path, "-o", s_path]), 3)
    text = open(s_path).read()
    check_prelude_asm(text, extern_names)
    if not re.search(r"(?m)^_start:", text):
        die("the --runtime prelude defines no _start, so nothing "
            "would enter the program. The backend ignored the mode "
            "or regressed in it.")
    info["asm_lines"] = text.count("\n")
    info["as_s"] = round(run(["as", "-o", o_path, s_path]), 3)
    open(stamp_file, "w").write(digest + "\n")
    return o_path, info


def build_chunks(a, chunks, work, jobs, directory, build_stamp,
                 stamp_path, results, linker, mode="object",
                 prelude=None):
    # Longest first. Chunk order is unit order, and the biggest
    # chunks (Cli, Tui_app, Server_handlers) sit at the end of it,
    # so the old schedule saved its longest jobs for the tail. The
    # backend's fork pool takes its file list in order, so this
    # sort is its schedule too. One batch invocation emits every
    # stale chunk first, then processes rather than threads, because finish_asm is Python:
    # under the GIL the assembly guard ran serially inside the
    # parallel phase, which the cold readings showed as backend work
    # that would not divide by the job count.
    work.sort(key=lambda w: -w[0])
    prelude_info, prelude_o = None, None
    if mode.startswith("object"):
        # First, so a builtin the backend cannot define stops the
        # build before hundreds of chunks compile for a program
        # that will not link, and even when no chunk was stale:
        # the binary may be what went missing, and the prelude's
        # own stamp decides whether that costs a backend run or a
        # stat.
        prelude_o, prelude_info = prelude()
    backend_batch = run_backend_batch(
        a.backend, [w[1][3] for w in work], jobs,
        a.backend_cache_dir or os.path.join(directory, ".backend-cache"),
        mode)
    if work:
        if jobs > 1 and len(work) > 1:
            with concurrent.futures.ProcessPoolExecutor(
                    max_workers=jobs) as pool:
                done = pool.map(finish_chunk, [w[1] for w in work])
                results.update((r[0], r[1:]) for r in done)
        else:
            for _, job in work:
                r = finish_chunk(job)
                results[r[0]] = r[1:]
    objects = [ch["sa"][:-3] + ".o" for ch in chunks]
    if prelude_o:
        objects = [prelude_o] + objects
    # The version stamp (scripts/version_stamp.py) links in as a
    # .note.ocaml_sa object: frontend VERSION, backend pin and
    # heap tier, readable after strip. Its digest rides the build
    # stamp's tail, so a version bump relinks; the object itself
    # is rebuilt only when the stamp line moves.
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    stamp_asm = version_stamp.note_asm(
        version_stamp.stamp_string(here, a.backend))
    # The assembly is transient -- a stray .s in the units
    # directory reads as chunk text that direct-.o mode promised
    # not to write -- so the cache check keeps the stamp line in
    # a .txt beside the object instead.
    stamp_txt = os.path.join(directory, "version-stamp.txt")
    stamp_s = os.path.join(directory, "version-stamp.s")
    stamp_o = os.path.join(directory, "version-stamp.o")
    if not (os.path.exists(stamp_o) and os.path.exists(stamp_txt)
            and open(stamp_txt).read() == stamp_asm):
        with open(stamp_s, "w") as f:
            f.write(stamp_asm)
        run(["as", "-o", stamp_o, stamp_s])
        os.remove(stamp_s)
        with open(stamp_txt, "w") as f:
            f.write(stamp_asm)
    objects = objects + [stamp_o]
    t_ld = run([linker] + linker_args(linker) + ["-o", a.out] + objects)
    open(stamp_path, "w").write(build_stamp + "\n")
    return backend_batch, t_ld, prelude_info


def write_manifest(a, chunks, results, notes, source, jobs, t_split,
                   t_ld, backend_batch, directory, t0, linker,
                   mode="object", prelude_info=None):
    manifest = []
    for ch in chunks:
        ta, cached, finish_s, stubs, asm_lines = results[ch["name"]]
        # A partition record (index version 4) carries these counts
        # and name lists precomputed; an item chunk derives them
        # from its functions here. Same manifest either way.
        if "n_funcs" in ch:
            n_funcs, inits, segments = ch["n_funcs"], ch["inits"], ch["segments"]
            n_consts = ch["n_consts"]
        else:
            n_funcs = len(ch["funcs"])
            inits = [it.name.decode() for it in ch["funcs"]
                     if it.name.startswith(b"ocaml_init_")
                     and not (it.name.startswith(b"ocaml_init_segment_")
                              and it.name[19:].isdigit())]
            segments = [it.name.decode() for it in ch["funcs"]
                        if it.name.startswith(b"ocaml_init_segment_")
                        and it.name[19:].isdigit()]
            n_consts = len(ch["consts"])
        manifest.append({
            "name": ch["name"], "unit": ch["unit"], "runtime": ch["runtime"],
            "functions": n_funcs,
            "inits": inits,
            "segments": segments,
            "sa_lines": ch["sa_lines"], "asm_lines": asm_lines,
            "consts": n_consts,
            "foreign": [n.decode() for n in ch.get("foreign_names", ch["foreign"])],
            # No per-chunk backend time any more: one batch
            # invocation doesn't attribute its pool's wall to
            # files, and inventing a share would be worse than
            # saying so. The batch totals live at the top level.
            "backend_s": None, "as_s": round(ta, 3),
            "finish_s": round(finish_s, 3),
            "cached": cached, "stubs_removed": stubs,
        })
    doc = {"source": "<stream>" if a.sa == "-" else os.path.basename(a.sa), "items_from": source,
           "chunks_only": bool(getattr(a, "chunks_only", False)),
           "budget_lines": a.budget_lines, "budget_funcs": a.budget_funcs,
           "jobs": jobs, "linker": linker, "asm_mode": mode,
           "runtime_prelude": prelude_info,
           "notes": notes, "chunks": manifest,
           "split_s": round(t_split, 3), "ld_s": round(t_ld, 3),
           "backend_batch": {k: (round(v, 3) if isinstance(v, float) else v)
                             for k, v in backend_batch.items()},
           "total_s": round(time.time() - t0, 3)}
    json.dump(doc, open(os.path.join(directory, "manifest.json"), "w"),
              indent=1)
    for n in notes:
        sys.stderr.write("ocaml-sa: separate: %s\n" % n)
    if a.stats and getattr(a, "chunks_only", False):
        biggest = max(manifest, key=lambda m: m["sa_lines"])
        sys.stderr.write(
            "ocaml-sa: chunks-only: %d chunks (%d units), %d functions, "
            "biggest chunk %s at %d .sa lines / %d functions, split %.2fs, "
            "wall %.2fs, %d chunks cached, items from %s, in %s\n"
            % (len(manifest), len({m["unit"] for m in manifest if m["unit"]}),
               sum(m["functions"] for m in manifest), biggest["name"],
               biggest["sa_lines"], biggest["functions"], t_split,
               doc["total_s"],
               sum(1 for m in manifest if m["cached"]), source, directory))
    elif a.stats:
        biggest = max(manifest, key=lambda m: m["sa_lines"])
        sys.stderr.write(
            "ocaml-sa: separate: %d objects (%d units), %d functions, "
            "biggest chunk %s at %d .sa lines / %d functions, split %.2fs, "
            "backend batch %.2fs wall / %.2fs of work (%d files, "
            "%d cache hits, %d misses, %d direct-o fallbacks), "
            "finish %.2fs, as %.2fs, "
            "ld %.2fs (%s), wall %.2fs on %d jobs, %d chunks cached, "
            "items from %s\n"
            % (len(manifest), len({m["unit"] for m in manifest if m["unit"]}),
               sum(m["functions"] for m in manifest), biggest["name"],
               biggest["sa_lines"], biggest["functions"], t_split,
               backend_batch["wall_s"], backend_batch["work_s"],
               backend_batch["files"], backend_batch["hits"],
               backend_batch["misses"],
               len(backend_batch.get("fallbacks", [])),
               sum(m["finish_s"] for m in manifest),
               sum(m["as_s"] for m in manifest), t_ld,
               os.path.basename(linker), doc["total_s"], jobs,
               sum(1 for m in manifest if m["cached"]), source))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sa")
    ap.add_argument("--backend",
                    help="the asm backend; required unless "
                         "--chunks-only, where it is optional and "
                         "only lets linked-build chunk stamps hit")
    ap.add_argument("--chunks-only", action="store_true",
                    help="cut chunks and manifest.json only: no "
                         "backend, no link, no build stamp; chunks "
                         "land in <out>.chunks unless --dir says "
                         "otherwise (docs/SEPARATE-SUPPLY.md)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--dir")
    ap.add_argument("--backend-cache-dir",
                    help="bear's batch content cache, on by default "
                         "at the 5333edd pin (OCAML_SA_NO_CACHE=1 "
                         "turns it off); defaults to "
                         "<units>/.backend-cache")
    ap.add_argument("--jobs", type=int,
                    default=env_count("OCAML_SA_JOBS", 0) or None)
    ap.add_argument("--budget-lines", type=int,
                    default=env_count("OCAML_SA_UNIT_LINES", 60000))
    ap.add_argument("--budget-funcs", type=int,
                    default=env_count("OCAML_SA_UNIT_FUNCS", 800))
    ap.add_argument("--stats", action="store_true",
                    default=os.environ.get("OCAML_SA_SEPARATE_STATS")
                    not in (None, "", "0"))
    a = ap.parse_args()
    if not a.chunks_only and not a.backend:
        ap.error("--backend is required unless --chunks-only")
    if a.chunks_only and a.backend_cache_dir:
        ap.error("--backend-cache-dir has no meaning with "
                 "--chunks-only (no backend runs)")
    # Range, whichever spelling supplied the value (flag or env):
    # a zero or negative budget cuts every function into its own
    # chunk in partition() and still exits 0, and a negative job
    # count rode into the manifest (chunks-only) or the backend's
    # --jobs instead of dying where it was spelled. Jobs 0 stays
    # auto, matching the frontend.
    if a.jobs is not None and a.jobs < 0:
        ap.error("--jobs / OCAML_SA_JOBS must not be negative, "
                 "got %d" % a.jobs)
    if a.budget_lines < 1:
        ap.error("--budget-lines / OCAML_SA_UNIT_LINES must be "
                 "at least 1, got %d" % a.budget_lines)
    if a.budget_funcs < 1:
        ap.error("--budget-funcs / OCAML_SA_UNIT_FUNCS must be "
                 "at least 1, got %d" % a.budget_funcs)
    jobs = a.jobs or min(4, os.cpu_count() or 1)
    # A supply run gets its own directory by default: rewriting
    # the linked build's <out>.units chunk files and manifest
    # under different budgets would leave that build's stamps
    # describing files nobody compiled.
    directory = a.dir or (a.out + (".chunks" if a.chunks_only
                                   else ".units"))
    os.makedirs(directory, exist_ok=True)
    t0 = time.time()
    # The inputs every chunk identity carries beside the chunk's
    # own content: the backend's stat identity and every SA_*
    # variable (see backend_identity and sa_env_items). The price
    # of widening them is one rebuild of finish+as on upgrade, with
    # bear's batch cache serving the .s; the alternative is objects
    # quietly outliving the setting that built them.
    constprop = os.environ.get("SA_NO_CONSTPROP", "")
    mode = asm_mode()
    linker = None if a.chunks_only else choose_linker()
    # Chunks-only without a backend still needs a stamp identity
    # to compose chunk digests from; the placeholder never matches
    # a linked build's stamp, so such a run rewrites every chunk
    # file instead of trusting one it cannot name. Passing
    # --backend restores the linked build's identity and its hits.
    backend_id = (backend_identity(a.backend, os.stat(a.backend))
                  if a.backend else "chunks-only")
    stamp_inputs = json.dumps(
        [backend_id, sa_env_items(), mode]).encode()
    # The linker is in the build stamp's tail, not in chunk
    # identities: switching it must relink, not rebuild objects
    # that did not change, and not reuse the other linker's binary
    # under a stamp that cannot tell them apart. The tail is
    # spelled the same in scripts/frontend_cache.py's hot cutoff.
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    stamp_digest = hashlib.sha256(
        version_stamp.stamp_string(
            here, a.backend or "chunks-only").encode()
    ).hexdigest()[:16]
    stamp_tail = ("%s %d %d constprop=%s saenv=%s ld=%s mode=%s "
                  "stamp=%s") % (
        backend_id,
        a.budget_lines, a.budget_funcs, constprop, sa_env_digest(),
        linker, mode, stamp_digest)
    stamp_path = os.path.join(directory, ".build-stamp")
    streamed = a.sa == "-"
    drain = None
    if streamed:
        # The frontend streamed the index and the SA in one pipe
        # (--split-stream): no whole .sa was written, so there is
        # nothing to read back and no whole-program hash to check
        # the index against. The header's lengths are the framing;
        # anything else is a frontend that died mid-stream, and
        # that stops the build rather than chunking half a program.
        #
        # The index is read first and the SA drained by a thread
        # while this process parses and partitions: the index parse
        # alone was most of a second on the big target, serial after
        # a 150MB pipe transfer it does not depend on. The drain
        # copies into a preallocated buffer; the chunk phase joins
        # it and checks the promised length before trusting a byte.
        stream = sys.stdin.buffer
        header = stream.readline()
        head = header.split()
        if (len(head) not in (4, 5)
                or head[0] != b"ocaml-sa-split-stream"
                or head[1] not in (b"1", b"2")
                or (head[1] == b"1") != (len(head) == 4)):
            die("stdin is not an ocaml-sa split stream (header %r); "
                "the frontend writes it with --split-stream"
                % header[:80])
        index_len, sa_len = int(head[2]), int(head[3])
        manifest_len = int(head[4]) if head[1] == b"2" else 0

        def read_exact(n, what):
            buf = b""
            while len(buf) < n:
                part = stream.read(n - len(buf))
                if not part:
                    break
                buf += part
            if len(buf) != n:
                die("split stream truncated: header promises %d "
                    "index + %d SA bytes, stdin gave %d %s bytes"
                    % (index_len, sa_len, len(buf), what))
            return buf

        index_bytes = read_exact(index_len, "index")
        if manifest_len:
            # Version 2: manifest, then only the inline pieces.
            # The segment slices stay in their file; load_rope
            # mmaps them and validates the tiling.
            manifest = read_exact(manifest_len, "manifest")
            inline_len = 0
            try:
                n_pieces, = struct.unpack_from("<I", manifest, 0)
                mpos = 4
                for _ in range(n_pieces):
                    kind = manifest[mpos]
                    mpos += 1
                    _, plen = struct.unpack_from("<QQ", manifest, mpos)
                    mpos += 16
                    if kind == 0:
                        inline_len += plen
                    elif kind == 1:
                        _, path_len = struct.unpack_from(
                            "<QI", manifest, mpos)
                        mpos += 12 + path_len
                    else:
                        raise ValueError("piece kind %d" % kind)
            except (ValueError, IndexError, struct.error) as e:
                die("split stream version 2 manifest unreadable "
                    "(%s)" % e)
            inline = read_exact(inline_len, "inline")
            t0 = time.time()
            sa_bytes = load_rope(manifest, inline, sa_len)
            sa_digest = None
            build_stamp = None
            drain = None
            # fall through to the partition phase below
        else:
        # The clock starts when the index lands: reading stdin
        # before that waits on the frontend, and counting its wall
        # as split time would make the stats lie in exactly the
        # builds this path exists to speed up. What follows --
        # parse, partition, and whatever of the SA transfer they
        # did not cover -- is this process's wall to report.
            t0 = time.time()
            sa_buf = bytearray(sa_len)
            drained = [0]

            def drain_sa():
                view = memoryview(sa_buf)
                off = 0
                while off < sa_len:
                    n = stream.readinto(view[off:])
                    if not n:
                        break
                    off += n
                drained[0] = off

            drain = threading.Thread(target=drain_sa, daemon=True)
            drain.start()
            sa_bytes = None
            sa_digest = None
            build_stamp = None  # decided by the chunk digests below
    else:
        sa_bytes = open(a.sa, "rb").read()
        sa_len = len(sa_bytes)
        # md5 rather than sha256, because the split index carries the
        # digest DCE computed with OCaml's Digest and one hash of 150MB
        # is enough. It is a cache key here, not a security claim.
        sa_digest = hashlib.md5(sa_bytes).hexdigest()
        index_path = a.sa + ".idx"
        index_bytes = open(index_path, "rb").read() \
            if os.path.exists(index_path) else b""
        build_stamp = "%s %s" % (sa_digest, stamp_tail)
    # Early cutoff at the .sa, file input only: the same SA, the same
    # backend and the same budgets already produced this binary, so
    # re-splitting five million lines to discover every chunk is
    # cached is work with a known answer. A comment-only edit lands
    # here, because the frontend's output does not move. Streamed
    # input has no whole-program digest to cut off on -- that hash
    # is what streaming removed -- and cuts off one layer down,
    # where unchanged chunk digests skip ld.
    if (not a.chunks_only and not streamed and os.path.exists(a.out)
            and os.path.exists(stamp_path)
            and open(stamp_path).read().strip() == build_stamp
            and os.environ.get("OCAML_SA_NO_CACHE") in (None, "", "0")):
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
    # Phase timing inside the split, OCAML_SA_SPLIT_TIMING=1, the
    # splitter's counterpart to the frontend's OCAML_SA_DCE_TIMING:
    # the stats line says split as a lump, and on an edit build the
    # lump is index parse, partition, waiting for the SA to finish
    # crossing the pipe, and hashing chunks, in proportions a lump
    # cannot show. Wall, not CPU: the drain wait is the point.
    split_timing = os.environ.get("OCAML_SA_SPLIT_TIMING") not in (None, "", "0")
    marks = [("start", time.time())]

    def mark(label):
        if split_timing:
            marks.append((label, time.time()))

    # Streamed, the frontend's partition (index version 4) is the
    # usual shape now: chunk records read while the SA drains,
    # stamps compared, one chunk materialised. The item index and
    # the text remain for a kept .sa, a frontend that could not
    # spell a partition, budgets this run disagrees with, and
    # --no-dce, in that order of preference.
    partitioned = load_partition_index(
        index_bytes, sa_len, a.budget_lines, a.budget_funcs) \
        if streamed else None
    loaded = None
    if partitioned:
        mark("load_partition")
        source = "partition"
        chunks = partitioned["chunks"]
        notes = partitioned["notes"]
        preamble = partitioned["preamble_end"]
    else:
        if isinstance(sa_bytes, RopeView):
            sys.stderr.write(
                "ocaml-sa: separate: partition index refused on a "
                "splice stream; materialising the SA from its "
                "segment pieces and reading the text\n")
            sa_bytes = sa_bytes.materialise()
        loaded = load_index(index_bytes, sa_bytes, sa_digest, sa_len)
        mark("load_index")
        source = "index" if loaded else "text"
        if loaded:
            preamble, items = loaded
            chunks, funcs, consts, externs, vt, notes = partition(
                items, a.budget_lines, a.budget_funcs)
            mark("partition")
    if drain is not None:
        drain.join()
        mark("drain-wait")
        if drained[0] != sa_len:
            die("split stream truncated: header promises %d SA "
                "bytes, stdin gave %d" % (sa_len, drained[0]))
        sa_bytes = sa_buf
    if partitioned:
        preamble = sa_bytes[:preamble].split(b"\n")
        if preamble and preamble[-1] == b"":
            preamble.pop()
        if partitioned["preamble_end"] == 0:
            preamble = []
    elif not loaded:
        preamble, items = parse(sa_bytes)
        chunks, funcs, consts, externs, vt, notes = partition(
            items, a.budget_lines, a.budget_funcs)
    elif streamed:
        # The items were parsed against a promise; now the bytes
        # are here, so the preamble resolves and each item learns
        # where its text lives.
        preamble = sa_bytes[:preamble].split(b"\n")
        if preamble and preamble[-1] == b"":
            preamble.pop()
        for it in items:
            it._sa = sa_bytes
    orders = None if partitioned else {it.name: it.order for it in items}
    view = sa_bytes if isinstance(sa_bytes, RopeView) \
        else memoryview(sa_bytes)
    extern_names_all = None

    def all_extern_names():
        # finish_asm wants every extern the program declared. The
        # item path has the table; a partition record spells them
        # as the runtime chunk's extern heads, in program order,
        # and the names come off those heads only when a chunk is
        # actually stale.
        nonlocal extern_names_all
        if extern_names_all is None:
            if partitioned:
                runtime = next(ch for ch in chunks if ch["runtime"])
                spans = runtime["extern_spans"]
                names = []
                for i in range(0, len(spans), 2):
                    head = bytes(view[spans[i]:spans[i + 1]])
                    if not head.startswith(b"@extern "):
                        die("extern head I cannot place: %r" % head[:120])
                    names.append(
                        head[8:].split(b"(", 1)[0].decode())
                extern_names_all = names
            else:
                extern_names_all = [n.decode() for n in externs]
        return extern_names_all

    def prelude_pieces():
        # The --runtime .sa: a comment, the preamble, and every
        # extern head the program declared, in program order. A
        # partition record spells the heads as the runtime chunk's
        # extern spans -- foreign function declarations are their
        # own list there, which is exactly the distinction the
        # prelude needs, since an init chunk declared to --runtime
        # would be a builtin it cannot define.
        out = [b"// runtime prelude, the externs the program "
               b"declared, for build-asm --runtime"]
        out.extend(preamble)
        if partitioned:
            runtime = next(ch for ch in chunks if ch["runtime"])
            spans = runtime["extern_spans"]
            for i in range(0, len(spans), 2):
                out.append(view[spans[i]:spans[i + 1]])
        else:
            for name in sorted(externs, key=orders.__getitem__):
                out.append(externs[name].head_piece(view))
        return out
    manifest, work, results = [], [], {}
    chunk_digests = []
    for ch in chunks:
        path = os.path.join(directory, ch["name"] + ".sa")
        # Identity first, pieces only for a stale chunk. With a
        # version 3 index the identity is composed from kept
        # digests and header lines; without one it is the old hash
        # over the chunk text, pieces built to hash. Either way a
        # chunk whose digest matches its stamp keeps its object
        # and its .sa is not touched -- and the .sa must exist to
        # hit, because a deleted chunk file beside a live stamp
        # would otherwise leave the manifest describing a file
        # nobody can hand to the backend or to bear.
        pieces = None
        if partitioned:
            # The frontend composed the content digest from the
            # identity lines; the stamp inputs wrap it exactly as
            # chunk_identity wraps its own, so the stamp is the
            # same name either path would give this chunk.
            digest = hashlib.sha256(
                CHUNK_IDENTITY + b"\n" + stamp_inputs + b"\n"
                + ch["content_digest"].encode()).hexdigest()
            ch.update(sa=path)
        else:
            ident = chunk_identity(ch, preamble, funcs, consts, externs,
                                   vt, orders, view, stamp_inputs)
            if ident is not None:
                digest, foreign, cs, sa_lines = ident
            else:
                pieces, foreign, cs, sa_lines = chunk_pieces(
                    ch, preamble, funcs, consts, externs, vt, orders, view)
                h = hashlib.sha256()
                h.update(CHUNK_IDENTITY)
                h.update(b"\n")
                h.update(stamp_inputs)
                h.update(b"\n")
                for piece in pieces:
                    h.update(piece)
                    h.update(b"\n")
                digest = h.hexdigest()
            ch.update(sa=path, foreign=foreign, consts=cs,
                      sa_lines=sa_lines)
        chunk_digests.append((ch["name"], digest))
        stamp_file = path[:-3] + ".stamp"
        # Chunks-only does not need the object to trust the chunk
        # file: the stamp beside it was written by a linked build
        # that compiled exactly this digest. It still needs the
        # .sa itself -- a deleted chunk file is rewritten, never
        # described by the manifest as if it were there.
        if (os.environ.get("OCAML_SA_NO_CACHE") in (None, "", "0")
                and os.path.exists(path)
                and (a.chunks_only
                     or os.path.exists(path[:-3] + ".o"))
                and os.path.exists(stamp_file)
                and open(stamp_file).read().strip() == digest):
            results[ch["name"]] = (0.0, True, 0.0, [], None)
            continue
        if partitioned:
            pieces = partition_chunk_pieces(ch, preamble, view)
            func_names = [
                partition_name(partitioned, ch["funcs"][i]).decode()
                for i in range(0, len(ch["funcs"]), 3)]
        else:
            if pieces is None:
                pieces, foreign, cs, sa_lines = chunk_pieces(
                    ch, preamble, funcs, consts, externs, vt, orders, view)
                ch.update(foreign=foreign, consts=cs, sa_lines=sa_lines)
            func_names = [it.name.decode() for it in ch["funcs"]]
        with open(path, "wb") as f:
            for piece in pieces:
                f.write(piece)
                f.write(b"\n")
        if a.chunks_only:
            # The chunk file is the product; no backend work, and
            # no stamp either -- a stamp is a linked build's claim
            # that an object exists for this digest, and writing
            # one here would make that claim false.
            results[ch["name"]] = (0.0, False, 0.0, [], None)
        else:
            work.append((ch["sa_lines"],
                         (ch["name"], ch["runtime"], func_names, path,
                          all_extern_names(), digest, mode)))
    mark("chunks")
    if split_timing:
        for (l0, t_a), (l1, t_b) in zip(marks, marks[1:]):
            sys.stderr.write("ocaml-sa: split-phase: %-12s %8.3fs wall\n"
                             % (l1, t_b - t_a))
    t_split = time.time() - t0
    if streamed:
        # The build's identity without a whole-program hash: the
        # chunk digests in link order. A comment-only edit streams
        # the same chunks, every stamp hits, and this digest is
        # what lets ld -- two to three seconds on the big target --
        # be skipped with the same confidence the .sa digest gave
        # the file path. A chunk that moved changes its digest and
        # the manifest with it, so the skip cannot link a program
        # nobody compiled.
        mh = hashlib.sha256()
        for name, digest in chunk_digests:
            mh.update(("%s %s\n" % (name, digest)).encode())
        build_stamp = "%s %s" % (mh.hexdigest(), stamp_tail)
    if a.chunks_only:
        backend_batch = {"wall_s": 0.0, "work_s": 0.0, "hits": 0,
                         "misses": 0, "files": 0, "fallbacks": []}
        t_ld, prelude_info = 0.0, None
    elif (not work and os.path.exists(a.out)
            and os.path.exists(stamp_path)
            and open(stamp_path).read().strip() == build_stamp
            and os.environ.get("OCAML_SA_NO_CACHE") in (None, "", "0")):
        backend_batch = {"wall_s": 0.0, "work_s": 0.0, "hits": 0,
                         "misses": 0, "files": 0, "fallbacks": []}
        t_ld, prelude_info = 0.0, None
        if a.stats:
            sys.stderr.write(
                "ocaml-sa: separate: chunks unchanged; %s is already "
                "this build, ld skipped\n" % a.out)
    else:
        backend_batch, t_ld, prelude_info = build_chunks(
            a, chunks, work, jobs, directory, build_stamp, stamp_path,
            results, linker, mode,
            prelude=lambda: build_runtime_prelude(
                a, directory, prelude_pieces(), all_extern_names(),
                stamp_inputs))
    if a.chunks_only:
        # A chunk the previous supply run wrote and this one does
        # not is stale supply: a consumer globbing the directory
        # would feed emit_c a unit the program no longer has.
        # Only files the previous manifest claimed are removed,
        # and only their .sa -- objects and stamps belong to
        # linked builds and are not this run's to delete.
        prev_path = os.path.join(directory, "manifest.json")
        if os.path.exists(prev_path):
            # A previous manifest that cannot be read names no
            # stale set, so treating it as empty would leave the
            # last run's part chunks beside this run's whole ones
            # for a globbing consumer to feed emit_c twice over
            # (red probe 2026-12-31: corrupt manifest, re-cut at
            # the default budget, part1/part2 survived, exit 0).
            # Die before write_manifest overwrites the evidence;
            # deleting the manifest by hand is the operator saying
            # the directory holds no supply worth keeping.
            try:
                with open(prev_path) as f:
                    prev = json.load(f)
            except (ValueError, OSError) as e:
                die("previous manifest %s is unreadable (%s); "
                    "cannot tell which chunks are stale supply"
                    % (prev_path, e))
            if not isinstance(prev, dict) or not isinstance(
                    prev.get("chunks", []), list):
                die("previous manifest %s does not claim a chunk "
                    "list; cannot tell which chunks are stale "
                    "supply" % prev_path)
            current = {ch["name"] for ch in chunks}
            # Every claimed name is validated before any file is
            # removed: the name goes straight into a path this
            # run deletes, so a torn or crossed manifest claiming
            # ../victim or an absolute path would delete a .sa
            # outside the supply directory (red probe 2026-12-31:
            # both spellings deleted, then a non-string name
            # tracebacked after the damage). A chunk name this
            # splitter writes is a bare unit name, optionally
            # .partN -- never a path.
            stale_names = []
            for old in prev.get("chunks", []):
                if not isinstance(old, dict):
                    die("previous manifest %s claims a non-object "
                        "chunk entry; cannot tell which chunks "
                        "are stale supply" % prev_path)
                name = old.get("name")
                if (not isinstance(name, str) or not name
                        or name in (".", "..")
                        or "/" in name or "\\" in name
                        or "\0" in name):
                    die("previous manifest %s claims chunk name "
                        "%r, which is not a bare chunk name; "
                        "refusing to delete by it"
                        % (prev_path, name))
                if name not in current:
                    stale_names.append(name)
            for name in stale_names:
                stale = os.path.join(directory, name + ".sa")
                if os.path.exists(stale):
                    os.remove(stale)
    write_manifest(a, chunks, results, notes, source, jobs, t_split,
                   t_ld, backend_batch, directory, t0, linker, mode,
                   prelude_info)


if __name__ == "__main__":
    main()
