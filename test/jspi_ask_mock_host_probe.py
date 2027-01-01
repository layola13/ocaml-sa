#!/usr/bin/env python3
"""Mock-host probes A2-A5 for the ask externs (muse 113098).

Models, in plain Python, the host contract and wrapper algorithm
pinned in docs/JSPI-ASK-EXTERN-EMIT-DESIGN.md, so the protocol
can be exercised before the frontend emits the two names and
before xiaohuoche's glue binds them:

  host call shape mirrors the SA extern
    (kind, req, ans, ans_cap, mode, out16) -> i64 status
  out+0 = answer_len (status 0) or needed (status 1),
  out+8 = detail (status 2/3); both slots i64 little-endian.
  mode 0 = ask (parks), mode 1 = collect a retained oversize
  answer without re-asking. Status: 0 answered, 1 too big and
  retained, 2 host error, 3 cancelled (reserved, unused here).

  wrapper ask() mirrors the SA wrapper: initial cap 65536,
  on status 1 grow to needed and collect once, ceiling
  67108864 answered as status 2 detail 90 without collecting,
  answer_len over the offered cap on status 0 reported as
  status 2 (clamp protects memory, status tells the truth),
  detail surfaced only on status 2/3, answer empty unless 0.

Probes (design doc, acceptance section):
  A2 small answer: status 0, exact bytes, host asked once.
  A3 oversize answer: collect returns exact bytes, ask count
     stays 1, no truncation, no re-ask.
  A4 host error: status 2, detail verbatim, answer empty,
     no fabricated verdict.
  A5 loud shapes: collect with nothing retained, second
     pending ask of the same kind, empty request: all
     status 2, pending state unchanged.

This proves the mock-host protocol shape only. It does not
prove frontend emission (A1), park/re-entrancy behaviour
(A6/A7, probes R4/R5/R8), glue binding, serve+REST, or a
real LLM turn; none of those is claimed.
"""
import hashlib
import struct
import sys
import threading

INITIAL_CAP = 65536
CEILING = 67108864
KINDS = ("ocaml_sa_permission_ask", "ocaml_sa_question_ask")
# Mock host detail codes (errno-shaped; the design leaves the
# concrete host codes to the host, only preservation is pinned).
EINVAL = 22
EBUSY = 16
EMSGSIZE = 90

fails = []
count = 0


def check(name, ok, detail=""):
    global count
    count += 1
    if not ok:
        fails.append("%s %s" % (name, detail))
    return ok


def pack_out(out, slot0, slot8):
    struct.pack_into("<qq", out, 0, slot0, slot8)


def unpack_out(out):
    return struct.unpack_from("<qq", out, 0)


class MockHost:
    """Scripted host honouring the design's host contract.

    script: queue of responders for mode-0 asks, each either
    ("answer", bytes), ("error", detail), or a callable taking
    the copied request bytes and returning one of those tuples
    (a callable may block, to hold an ask pending).
    """

    def __init__(self, script):
        self.script = list(script)
        self.ask_count = 0          # mode-0 asks presented
        self.collect_count = 0      # mode-1 calls
        self.pending = {}           # kind -> copied request
        self.retained = {}          # kind -> oversize answer
        self.seen_requests = []     # copies, in ask order
        self._lock = threading.Lock()

    def call(self, kind, req, ans, ans_cap, mode, out):
        assert kind in KINDS, kind
        assert len(out) == 16
        if mode == 1:
            return self._collect(kind, ans, ans_cap, out)
        assert mode == 0, mode
        # Empty request is a caller bug: loud, never parks,
        # never presented to the user (ask_count untouched).
        if len(req) == 0:
            pack_out(out, 0, EINVAL)
            return 2
        # Copy the request before any await/park: the caller's
        # block may move while parked, so only the copy is read.
        req_copy = bytes(req)
        with self._lock:
            if kind in self.pending:
                # Second pending ask of the same kind: caller
                # bug, loud status 2, pending ask untouched.
                pack_out(out, 0, EBUSY)
                return 2
            self.pending[kind] = req_copy
            self.ask_count += 1
            self.seen_requests.append(req_copy)
            responder = self.script.pop(0)
        try:
            result = responder(req_copy) if callable(responder) \
                else responder
        finally:
            with self._lock:
                self.pending.pop(kind, None)
        tag, payload = result
        if tag == "error":
            pack_out(out, 0, payload)
            return 2
        assert tag == "answer", tag
        if len(payload) > ans_cap:
            # Too big: retain the settled answer, never truncate,
            # never re-ask; wrapper collects with a grown buffer.
            with self._lock:
                self.retained[kind] = payload
            pack_out(out, len(payload), 0)
            return 1
        ans[:len(payload)] = payload
        pack_out(out, len(payload), 0)
        return 0

    def _collect(self, kind, ans, ans_cap, out):
        with self._lock:
            self.collect_count += 1
            payload = self.retained.get(kind)
            if payload is None:
                pack_out(out, 0, EINVAL)
                return 2
            if len(payload) > ans_cap:
                # Still too small: keep retaining, report needed.
                pack_out(out, len(payload), 0)
                return 1
            del self.retained[kind]
        ans[:len(payload)] = payload
        pack_out(out, len(payload), 0)
        return 0


def wrapper_ask(host, kind, req):
    """The SA wrapper algorithm from the design doc, in Python.

    Returns (status, detail, answer_bytes); answer is empty
    unless status is 0, detail is 0 unless status is 2/3.
    """
    cap = INITIAL_CAP
    ans = bytearray(cap)
    out = bytearray(16)
    st = host.call(kind, bytearray(req), ans, cap, 0, out)
    if st == 1:
        needed, _ = unpack_out(out)
        if needed > CEILING:
            return (2, EMSGSIZE, b"")
        cap = needed
        ans = bytearray(cap)
        out = bytearray(16)
        # Collect: req_len 0, host must not read the request,
        # must not ask again and must not park on the user.
        st = host.call(kind, bytearray(), ans, cap, 1, out)
    slot0, slot8 = unpack_out(out)
    if st == 0:
        if slot0 > cap:
            # Host over-reported: clamp would protect memory,
            # but a truncated answer must not pass as whole.
            return (2, slot8, b"")
        return (0, 0, bytes(ans[:slot0]))
    return (st, slot8, b"")


PERM, QUES = KINDS

# --- A2 small answer, both kinds, exact bytes, asked once ---
for kind, answer in [(PERM, b'{"id":"p1","verdict":"allow"}'),
                     (QUES, b'{"id":"q1","text":"yes"}')]:
    host = MockHost([("answer", answer)])
    st, detail, got = wrapper_ask(host, kind, b'{"id":"x"}')
    check("A2 %s status 0" % kind, st == 0, str(st))
    check("A2 %s exact bytes" % kind, got == answer, repr(got))
    check("A2 %s detail 0" % kind, detail == 0, str(detail))
    check("A2 %s asked once, no collect" % kind,
          host.ask_count == 1 and host.collect_count == 0,
          "%d/%d" % (host.ask_count, host.collect_count))
    check("A2 %s nothing pending/retained" % kind,
          not host.pending and not host.retained)

# A2 boundary: answer exactly at the initial cap fits, no collect.
exact_cap = bytes((i * 7) % 251 for i in range(INITIAL_CAP))
host = MockHost([("answer", exact_cap)])
st, detail, got = wrapper_ask(host, PERM, b"req")
check("A2 cap-exact status 0 exact bytes",
      st == 0 and got == exact_cap
      and hashlib.sha256(got).digest()
      == hashlib.sha256(exact_cap).digest())
check("A2 cap-exact no collect", host.collect_count == 0)

# A2 request copy rule: mutating the caller's buffer while the
# host holds the ask must not change what the host saw.
req_buf = bytearray(b'{"id":"copy1"}')
seen = []
host = MockHost([lambda copied: (seen.append(copied),
                                 ("answer", b"ok"))[1]])
out = bytearray(16)
st = host.call(PERM, req_buf, bytearray(64), 64, 0, out)
req_buf[:] = b"X" * len(req_buf)
check("A2 host saw pre-mutation copy",
      st == 0 and seen == [b'{"id":"copy1"}'], repr(seen))

# --- A3 oversize answer: collect exact, ask count stays 1 ---
for size in (INITIAL_CAP + 1, 200000):
    big = bytes((i * 31 + 5) % 253 for i in range(size))
    host = MockHost([("answer", big)])
    st, detail, got = wrapper_ask(host, QUES, b'{"id":"big"}')
    check("A3 %d status 0" % size, st == 0, str(st))
    check("A3 %d exact bytes no truncation" % size,
          got == big and len(got) == size
          and hashlib.sha256(got).digest()
          == hashlib.sha256(big).digest())
    check("A3 %d asked once, collected once" % size,
          host.ask_count == 1 and host.collect_count == 1,
          "%d/%d" % (host.ask_count, host.collect_count))
    check("A3 %d retained dropped after collect" % size,
          not host.retained and not host.pending)
    # A second collect now has nothing retained: loud (also A5).
    out = bytearray(16)
    st2 = host.call(QUES, bytearray(), bytearray(8), 8, 1, out)
    check("A3 %d second collect status 2" % size,
          st2 == 2 and unpack_out(out) == (0, EINVAL),
          "%d %r" % (st2, unpack_out(out)))

# --- A4 host error: detail verbatim, empty, no verdict ---
for kind in KINDS:
    host = MockHost([("error", 111), ("answer", b"after")])
    st, detail, got = wrapper_ask(host, kind, b'{"id":"e"}')
    check("A4 %s status 2" % kind, st == 2, str(st))
    check("A4 %s detail 111 verbatim" % kind, detail == 111,
          str(detail))
    check("A4 %s answer empty, no fabricated verdict" % kind,
          got == b"")
    check("A4 %s no collect, nothing retained/pending" % kind,
          host.collect_count == 0 and not host.retained
          and not host.pending)
    st, detail, got = wrapper_ask(host, kind, b'{"id":"e2"}')
    check("A4 %s host usable after error" % kind,
          st == 0 and got == b"after")

# --- A5 loud shapes ---
# Collect with nothing retained, both kinds.
for kind in KINDS:
    host = MockHost([])
    out = bytearray(16)
    st = host.call(kind, bytearray(), bytearray(8), 8, 1, out)
    check("A5 %s collect-nothing status 2" % kind,
          st == 2 and unpack_out(out) == (0, EINVAL),
          "%d %r" % (st, unpack_out(out)))
    check("A5 %s collect-nothing asked nobody" % kind,
          host.ask_count == 0 and not host.pending
          and not host.retained)

# Empty request, both kinds: status 2, never presented.
for kind in KINDS:
    host = MockHost([("answer", b"unreached")])
    st, detail, got = wrapper_ask(host, kind, b"")
    check("A5 %s empty request status 2 detail EINVAL" % kind,
          st == 2 and detail == EINVAL and got == b"",
          "%d/%d" % (st, detail))
    check("A5 %s empty request not presented, script intact"
          % kind, host.ask_count == 0 and len(host.script) == 1
          and not host.pending)

# Second pending ask of the same kind: status 2, pending ask
# unchanged and still settles with its own answer; the other
# kind is a separate extern and may proceed meanwhile.
entered = threading.Event()
release = threading.Event()


def parked(copied):
    entered.set()
    release.wait(10)
    return ("answer", b'{"verdict":"allow-once"}')


host = MockHost([parked, ("answer", b'{"text":"meanwhile"}')])
first = {}
t = threading.Thread(
    target=lambda: first.update(
        r=wrapper_ask(host, PERM, b'{"id":"p-pending"}')))
t.start()
check("A5 first ask entered park", entered.wait(10))
pending_before = dict(host.pending)
out = bytearray(16)
st = host.call(PERM, bytearray(b'{"id":"p-second"}'),
               bytearray(64), 64, 0, out)
check("A5 second pending same kind status 2 detail EBUSY",
      st == 2 and unpack_out(out) == (0, EBUSY),
      "%d %r" % (st, unpack_out(out)))
check("A5 pending state unchanged by second ask",
      host.pending == pending_before
      and host.pending.get(PERM) == b'{"id":"p-pending"}',
      repr(host.pending))
check("A5 second ask not presented", host.ask_count == 1,
      str(host.ask_count))
st, detail, got = wrapper_ask(host, QUES, b'{"id":"q-free"}')
check("A5 other kind proceeds while permission parked",
      st == 0 and got == b'{"text":"meanwhile"}', repr(got))
release.set()
t.join(10)
check("A5 parked ask settles with its own answer",
      first.get("r") == (0, 0, b'{"verdict":"allow-once"}'),
      repr(first.get("r")))
check("A5 nothing pending/retained at end",
      not host.pending and not host.retained)

# --- wrapper guards beside A2-A5 (design algorithm steps 3-4) ---
class StubHost:
    def __init__(self, first):
        self.first = first
        self.calls = []

    def call(self, kind, req, ans, ans_cap, mode, out):
        self.calls.append(mode)
        st, slot0, slot8 = self.first
        pack_out(out, slot0, slot8)
        return st


stub = StubHost((1, CEILING + 1, 0))
st, detail, got = wrapper_ask(stub, PERM, b"req")
check("guard needed over ceiling status 2 detail 90 no collect",
      (st, detail, got) == (2, EMSGSIZE, b"")
      and stub.calls == [0], "%r %r" % ((st, detail), stub.calls))
stub = StubHost((0, INITIAL_CAP + 1, 0))
st, detail, got = wrapper_ask(stub, PERM, b"req")
check("guard over-reported answer_len status 2 not truncated",
      st == 2 and got == b"", "%d %r" % (st, got[:8]))

if not fails:
    print("A2 PASS small answer exact, asked once, cap-exact fits")
    print("A3 PASS oversize 65537/200000 collect exact, ask count 1")
    print("A4 PASS host error status 2 detail 111 verbatim, empty")
    print("A5 PASS collect-nothing/second-pending/empty all status 2")
print("%d checks, %d failures" % (count, len(fails)))
for f in fails:
    print("FAIL", f)
sys.exit(1 if fails else 0)
