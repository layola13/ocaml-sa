#!/usr/bin/env python3
"""Audit: the socket materialize contract behind serve.

Sunny's SA-JS serve+REST gate (relay 106637/106656,
2026-12-29) is stuck before listen on the sqlite3
subprocess fork; once a host answers fork (or spawn),
the next gate is the listener itself. The frontend
half of that gate is a state machine forced by the
combined backend exits, and this audit pins it so a
host that cannot do sockets fails loudly in context
instead of silently half-listening:

- the only socket exits are the combined ones:
  sa_std_net_tcp_listen / tcp_connect / unix_listen /
  unix_connect / unix_pair plus tcp/unix accept.
  There is no raw socket/bind/listen exit, so
  Unix.socket hands back one end of a socketpair as a
  placeholder descriptor and bind/connect materialize
  the real socket onto that same number (dup_to);
- listen already happened inside bind: Unix.listen
  is a no-op on a bound socket, EINVAL (22) on an
  unbound one and ENOTSOCK (88) on a non-socket --
  the backlog asked for is never the backlog in force;
- errors arrive as compressed statuses with no errno
  (EADDRINUSE and ECONNREFUSED both fold to 6), and
  net_fail names the likely errno in context: bind
  98, connect 111, accept 11, with 2/3/4/1 mapped to
  9/2/13/22. A host refusing sockets must surface
  through that path, never as a fake success;
- every runtime entry answers fd -1 plus the raw
  status on failure (tcp_listen also bound_port 0,
  accept an empty peer string), so unix.ml's status
  check is the only thing between a refused host and
  a phantom listener;
- connect and accept release the GIL around the
  blocking exit (thr_release/acquire); listen and
  pair do not, because they do not block;
- accept and the stream ops address the host handle
  as fd + 1000000, the shared handle offset.

Pinned, 2026-12-29:
- the seven extern declarations verbatim in
  bin/main.ml, each exactly once;
- ocaml_u_pair / tcp_listen / tcp_connect /
  unix_listen / unix_connect / accept bodies keep
  the failure shapes and GIL discipline above;
- the primitive table arities for the five
  ocaml_sa_u_* socket entries;
- stdlib/unix.ml socket/socketpair kind refusal,
  net_fail mapping, bind/connect materialize,
  listen no-op/EINVAL/ENOTSOCK and accept shapes;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/socket_materialize_contract_audit.py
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

for decl in (
        "@extern sa_std_net_tcp_listen(&host: ptr, host_len: u64, "
        "port: u32, &out_handle: ptr, &out_bound_port: ptr) -> i64",
        "@extern sa_std_net_tcp_connect(&host: ptr, host_len: u64, "
        "port: u32, &out_handle: ptr) -> i64",
        "@extern sa_std_net_unix_listen(&path: ptr, path_len: u64, "
        "&out_handle: ptr) -> i64",
        "@extern sa_std_net_unix_connect(&path: ptr, path_len: u64, "
        "&out_handle: ptr) -> i64",
        "@extern sa_std_net_unix_pair(&out_left: ptr, "
        "&out_right: ptr) -> i64",
        "@extern sa_std_net_unix_accept(listener: u64, "
        "&out_handle: ptr) -> i64",
        "@extern sa_std_net_tcp_accept_addr(listener: u64, "
        "&out_stream: ptr, &out_addr: ptr) -> i64"):
    check("extern declared once: " + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))


def body_of(name):
    m = re.search(r"@%s\(.*?(?=\n@|\Z)" % name, main_ml, re.S)
    return m.group(0) if m else ""


# name, host exit, tuple arity, releases the GIL
ENTRIES = (
    ("ocaml_u_pair", "sa_std_net_unix_pair", 3, False),
    ("ocaml_u_tcp_listen", "sa_std_net_tcp_listen", 3, False),
    ("ocaml_u_tcp_connect", "sa_std_net_tcp_connect", 2, True),
    ("ocaml_u_unix_listen", "sa_std_net_unix_listen", 2, False),
    ("ocaml_u_unix_connect", "sa_std_net_unix_connect", 2, True),
)
for name, exit_name, arity, gil in ENTRIES:
    body = body_of(name)
    check(name + " calls " + exit_name + " once",
          body.count("call @" + exit_name) == 1)
    check(name + " answers fd -1 on failure",
          re.search(r"L_ERR:\s+(?:fd|r) = -1", body) is not None)
    check(name + " returns %d-tuple with raw status last" % arity,
          ("a = call @ocaml_alloc(%d, 0)" % arity) in body
          and "t%d = call @ocaml_raw_tag(st)" % (arity - 1) in body)
    check(name + (" releases GIL around blocking exit" if gil
                  else " does not release GIL (non-blocking)"),
          ("call @ocaml_thr_release()" in body) == gil
          and ("call @ocaml_thr_acquire(thr_tok)" in body) == gil)

check("ocaml_u_tcp_listen zeroes bound_port on failure",
      re.search(r"L_ERR:\s+fd = -1\s+bp = 0", body_of("ocaml_u_tcp_listen"))
      is not None)

accept = body_of("ocaml_u_accept")
check("ocaml_u_accept offsets host handle by 1000000",
      "v = add fd, 1000000" in accept)
check("ocaml_u_accept dispatches unix vs tcp on kind",
      "isu = eq kind, 1" in accept
      and "call @sa_std_net_unix_accept(v, &out)" in accept
      and "call @sa_std_net_tcp_accept_addr(v, &out, &o2)" in accept)
check("ocaml_u_accept releases GIL around blocking exit",
      "call @ocaml_thr_release()" in accept
      and "call @ocaml_thr_acquire(thr_tok)" in accept)
check("ocaml_u_accept answers cfd -1 and empty peer on failure",
      re.search(r"L_ERR:\s+cfd = -1\s+peer = call @ocaml_bytes_alloc\(0\)",
                accept) is not None)

for prim, arity in (("ocaml_sa_u_tcp_listen", 2),
                    ("ocaml_sa_u_tcp_connect", 2),
                    ("ocaml_sa_u_unix_listen", 1),
                    ("ocaml_sa_u_unix_connect", 1),
                    ("ocaml_sa_u_accept", 2)):
    check("primitive %s arity %d" % (prim, arity),
          ('("%s", ary %d' % (prim, arity)) in main_ml)

for decl in (
        'external u_tcp_listen : string -> int -> int array '
        '= "ocaml_sa_u_tcp_listen"',
        'external u_tcp_connect : string -> int -> int array '
        '= "ocaml_sa_u_tcp_connect"',
        'external u_unix_listen : string -> int array '
        '= "ocaml_sa_u_unix_listen"',
        'external u_unix_connect : string -> int array '
        '= "ocaml_sa_u_unix_connect"',
        'external u_accept : int -> int -> int array * string '
        '= "ocaml_sa_u_accept"',
        'external u_pair : unit -> int array = "ocaml_sa_u_pair"'):
    check("unix.ml declares once: " + decl.split(" :")[0],
          unix_ml.count(decl) == 1,
          "count %d" % unix_ml.count(decl))

check("Unix.socket refuses non-stream kinds loudly",
      'no_exit "socket with a kind other than SOCK_STREAM"' in unix_ml)
check("Unix.socket placeholder is a socketpair end, peer closed",
      re.search(r"let socket \?cloexec.*?let r = u_pair \(\) in\s+"
                r"if r\.\(2\) <> 0 then fail 24 \"socket\" \"\";\s+"
                r"ignore \(raw_close r\.\(1\)\);",
                unix_ml, re.S) is not None)
check("net_fail maps compressed statuses in context",
      re.search(r"let net_fail fn arg status likely =\s+match status with\s+"
                r"\| 2 -> fail 9 fn arg\s+\| 3 -> fail 2 fn arg\s+"
                r"\| 4 -> fail 13 fn arg\s+\| 1 -> fail 22 fn arg\s+"
                r"\| _ -> fail likely fn arg",
                unix_ml) is not None)
check("bind unix materializes listener, likely EADDRINUSE",
      'if r.(1) <> 0 then net_fail "bind" path r.(1) 98;' in unix_ml
      and 'materialize "bind" fd st r.(0)' in unix_ml)
check("bind tcp keeps bound port, likely EADDRINUSE",
      'if r.(2) <> 0 then net_fail "bind" "" r.(2) 98;' in unix_ml
      and "st.sk_bound <- Some (ADDR_INET (a, r.(1)));" in unix_ml)
check("bind refuses already-real socket and non-socket",
      'if st.sk_real then fail 22 "bind" "";' in unix_ml
      and '| None -> fail 88 "bind" ""' in unix_ml)
check("listen is no-op once bound, EINVAL unbound, ENOTSOCK non-socket",
      re.search(r"let listen fd _backlog =\s+match sock_of fd with\s+"
                r"\| Some st when st\.sk_listening -> \(\)\s+"
                r"\| Some _ -> fail 22 \"listen\" \"\"\s+"
                r"\| None -> fail 88 \"listen\" \"\"",
                unix_ml) is not None)
check("connect materializes, likely ECONNREFUSED, EISCONN if real",
      'if st.sk_real then fail 106 "connect" "";' in unix_ml
      and 'net_fail "connect" path r.(1) 111;' in unix_ml
      and 'net_fail "connect" "" r.(1) 111;' in unix_ml
      and 'materialize "connect" fd st r.(0)' in unix_ml)
check("accept requires listening, likely EAGAIN on failure",
      'if not st.sk_listening then fail 22 "accept" "";' in unix_ml
      and 'if r.(1) <> 0 then net_fail "accept" "" r.(1) 11;' in unix_ml)
check("materialize dups real fd onto placeholder number",
      re.search(r"let materialize fn fd st real_fd =.*?dup_to fn real_fd fd;",
                unix_ml, re.S) is not None)

readme = read_text("README.md")
check("README scripts index lists this audit",
      "- scripts/socket_materialize_contract_audit.py" in readme)

ci = read_text(".github/workflows/ci.yml")
check("ci.yml runs this audit",
      "python3 scripts/socket_materialize_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
