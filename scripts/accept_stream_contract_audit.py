#!/usr/bin/env python3
"""Audit: the accept/stream contract behind serve.

After select reports the listener readable
(select_epoll audit), the REST loop accepts, reads
the request, writes the response and shuts the
connection down. This audit pins that frontend
half so a host implementing the exits (sunny's
JS host, xiaohuoche's WASM host) knows the exact
shapes, and so the known silent corners stay
named rather than rediscovered:

- ocaml_u_accept(kind, fd) addresses the listener
  as fd + 1000000, kind 1 taking
  sa_std_net_unix_accept and everything else
  sa_std_net_tcp_accept_addr, GIL released across
  the blocking call. It answers (int array,
  string): r.(0) the accepted descriptor's first
  word (the fd number itself), r.(1) the raw
  compressed status, and the peer formatted by
  sa_std_net_addr_format into a 128-byte buffer.
  Failure answers cfd -1 with an empty peer; a
  zero addr handle also answers an empty peer.
  The addr_format status itself is not checked:
  a format failure yields a short or empty peer,
  which unix.ml parses to ADDR_INET (any, 0) --
  a known silent corner, pinned here, not fixed
  by guessing a close protocol the exits do not
  specify;
- unix.ml accept refuses a non-socket fd with
  ENOTSOCK (88) and a non-listening socket with
  EINVAL (22) before any exit is called, maps
  r.(1) through net_fail with likely EAGAIN (11),
  so every folded status (EAGAIN, EINTR,
  ECONNABORTED, a host with no net at all) reads
  as EAGAIN and a serve loop retries rather than
  dying -- the compressed-status price, same as
  listen/connect. The accepted socket is fresh
  state marked real, inherits the listener's
  bound address, remembers the parsed peer, and
  applies cloexec when asked;
- net_fail's table: status 2 EBADF (9), 3 ENOENT
  (2), 4 EACCES (13), 1 EINVAL (22), anything
  else the caller's likely errno;
- recv: MSG_OOB/MSG_DONTROUTE refuse by name
  (no_exit), MSG_PEEK is a real
  sa_std_net_tcp_stream_peek through scratch
  with the GIL released, answering -(1000+status)
  on failure which unix.ml decodes back through
  net_fail likely EAGAIN; plain recv is read,
  len 0 answers 0 without an exit;
- send/send_substring: any message flag refuses
  by name, otherwise one write answering the
  partial count (single_write);
- shutdown: how 0/1/2 for receive/send/all, the
  exit is sa_net_tcp_stream_shutdown (sa_net_,
  not sa_std_ -- the one asymmetry in this set,
  pinned so a host does not implement the wrong
  name), no sock_of check on the fd, failure
  through net_fail likely ENOTCONN (107). A
  PF_UNIX socket shutdown takes the same exit,
  so the host must dispatch by handle.

Pinned, 2026-12-29:
- the five extern declarations verbatim in
  bin/main.ml, each exactly once;
- ocaml_u_accept / ocaml_u_peek /
  ocaml_u_shutdown body shapes above;
- primitive arities and the unix.ml externals;
- unix.ml accept/recv/send/shutdown/net_fail
  shapes above;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/accept_stream_contract_audit.py
"""

import os
import re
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


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


main_ml = read_text("bin/main.ml")
unix_ml = read_text("stdlib/unix.ml")
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

for decl in (
        "@extern sa_std_net_tcp_accept_addr(listener: u64, "
        "&out_stream: ptr, &out_addr: ptr) -> i64",
        "@extern sa_std_net_unix_accept(listener: u64, "
        "&out_handle: ptr) -> i64",
        "@extern sa_std_net_addr_format(addr: u64, &out: ptr, "
        "out_cap: u64, &out_len: ptr) -> i64",
        "@extern sa_std_net_tcp_stream_peek(stream: u64, "
        "&buf: ptr, cap: u64, &out_read: ptr) -> i64",
        "@extern sa_net_tcp_stream_shutdown(stream: u64, "
        "how: u32) -> i64"):
    check("extern declared once: " + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))


def body_of(name):
    m = re.search(r"@%s\(.*?(?=\n@|\Z)" % name, main_ml, re.S)
    return m.group(0) if m else ""


acc = body_of("ocaml_u_accept")
check("ocaml_u_accept body found", bool(acc))
check("listener addressed fd + 1000000, kind 1 is unix",
      "v = add fd, 1000000" in acc
      and "isu = eq kind, 1" in acc
      and "st = call @sa_std_net_tcp_accept_addr(v, &out, &o2)" in acc
      and "st = call @sa_std_net_unix_accept(v, &out)" in acc)
check("GIL released across the blocking accept",
      acc.find("thr_tok = call @ocaml_thr_release()")
      < acc.find("@sa_std_net_tcp_accept_addr")
      and "call @ocaml_thr_acquire(thr_tok)" in acc)
check("failure answers cfd -1 and empty peer, status in r.(1)",
      "cfd = -1" in acc
      and acc.count("peer = call @ocaml_bytes_alloc(0)") == 2
      and "t1 = call @ocaml_raw_tag(st)" in acc
      and "store a+8, t1" in acc)
check("peer formatted into 128-byte buffer, format status unchecked",
      "buf = stack_alloc 128" in acc
      and "st2 = call @sa_std_net_addr_format(ad, &buf, 128, &sl)"
      in acc
      and "st2" not in acc.split("addr_format", 1)[1].split("\n", 1)[1]
      if "addr_format" in acc else False)
check("accepted fd is descriptor first word",
      "b = load out+0" in acc and "cfd = load b+0" in acc)

peek = body_of("ocaml_u_peek")
check("ocaml_u_peek body found", bool(peek))
check("peek via scratch, GIL released, bytes bounced in",
      "p = call @ocaml_io_scratch(n)" in peek
      and "st = call @sa_std_net_tcp_stream_peek(v, &p, n, &out)"
      in peek
      and "call @ocaml_io_bounce_in(d, p, got, n)" in peek)
check("peek failure answers -(1000 + status)",
      "r = add 1000, st" in peek and "r2 = sub 0, r" in peek)

shut = body_of("ocaml_u_shutdown")
check("shutdown takes the sa_net_ exit at fd + 1000000",
      "v = add fd, 1000000" in shut
      and "st = call @sa_net_tcp_stream_shutdown(v, how)" in shut)

for prim, arity in (("ocaml_sa_u_accept", 2), ("ocaml_sa_u_peek", 4),
                    ("ocaml_sa_u_shutdown", 2)):
    check("primitive %s arity %d" % (prim, arity),
          '("%s", ary %d' % (prim, arity) in main_ml)
for ext in ('external u_accept : int -> int -> int array * string '
            '= "ocaml_sa_u_accept"',
            'external u_peek : int -> bytes -> int -> int -> int '
            '= "ocaml_sa_u_peek"',
            'external u_shutdown : int -> int -> int '
            '= "ocaml_sa_u_shutdown"'):
    check("unix.ml declares external once: " + ext.split("=")[0].strip(),
          unix_ml.count(ext) == 1)

check("accept refuses non-socket ENOTSOCK, non-listening EINVAL",
      '| None -> fail 88 "accept" ""' in unix_ml
      and 'if not st.sk_listening then fail 22 "accept" "";'
      in unix_ml)
check("accept kind by domain, status net_fail likely EAGAIN",
      "let kind = if st.sk_domain = PF_UNIX then 1 else 0 in"
      in unix_ml
      and 'if r.(1) <> 0 then net_fail "accept" "" r.(1) 11;'
      in unix_ml)
check("accepted state real, bound inherited, peer remembered",
      "cst.sk_real <- true;" in unix_ml
      and "cst.sk_bound <- st.sk_bound;" in unix_ml
      and "remember_sock r.(0) cst;" in unix_ml)
check("unparseable peer falls back to ADDR_INET any,0 (pinned corner)",
      "| None -> ADDR_INET (inet_addr_any, 0))" in unix_ml)
check("net_fail table 2/3/4/1 then likely",
      re.search(r"let net_fail fn arg status likely =\n"
                r"  match status with\n"
                r"  \| 2 -> fail 9 fn arg\n"
                r"  \| 3 -> fail 2 fn arg\n"
                r"  \| 4 -> fail 13 fn arg\n"
                r"  \| 1 -> fail 22 fn arg\n"
                r"  \| _ -> fail likely fn arg", unix_ml) is not None)
check("recv refuses MSG_OOB/MSG_DONTROUTE by name",
      'no_exit "recv with MSG_OOB or MSG_DONTROUTE";' in unix_ml)
check("recv MSG_PEEK decodes -(1000+status), plain recv is read",
      'if r < 0 then net_fail "recv" "" (-r - 1000) 11 else r'
      in unix_ml
      and "end else read fd buf ofs len" in unix_ml)
check("send refuses message flags, one partial write",
      'if flags <> [] then no_exit "send with message flags";'
      in unix_ml
      and "single_write fd buf ofs len" in unix_ml)
check("shutdown how 0/1/2, failure likely ENOTCONN, no sock check",
      "SHUTDOWN_RECEIVE -> 0 | SHUTDOWN_SEND -> 1" in unix_ml
      and '| SHUTDOWN_ALL -> 2 in' in unix_ml
      and 'if st <> 0 then net_fail "shutdown" "" st 107' in unix_ml)

check("README scripts index lists this audit",
      "- scripts/accept_stream_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/accept_stream_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
