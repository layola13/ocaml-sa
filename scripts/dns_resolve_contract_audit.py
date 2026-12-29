#!/usr/bin/env python3
"""Audit: the DNS resolve contract behind getaddrinfo.

serve answers REST locally, but the reply path
resolves the model endpoint first, and every
outgoing connection in the program goes through
the same resolver exits. This audit pins that
frontend half so a host implementing the exits
(sunny's JS host, xiaohuoche's WASM host) knows
the exact shapes and the two silent edges:

- three exits, status-i64 family, no errno
  anywhere: sa_std_net_to_socket_addr_list
  (&host, host_len, port u32, &out_handle),
  sa_std_net_addr_list_next (list, &out_ok,
  &out_addr), sa_std_net_addr_format (addr,
  &out, out_cap, &out_len). The host string is
  bounced out (the exit never sees a heap
  address) and is NOT NUL-terminated by the
  frontend -- host_len is the length;
- the GIL is released across the resolver call
  only. next/format run with the GIL held, so a
  host next/format must be cheap and total;
- failure is silent by design at this layer:
  a nonzero status answers (array, 0), which
  unix.ml turns into getaddrinfo [] and
  gethostbyname Not_found, matching stock for
  an unknown host. There is no errno to tell
  NXDOMAIN from a dead nameserver;
- at most 64 addresses are read, into a fixed
  64-slot array answered as (array, cnt). Each
  address is formatted by the host into a
  128-byte buffer as "a.b.c.d:port" or
  "[v6]:port" and parsed back by unix.ml
  parse_peer; anything unparseable is dropped
  silently (filter_map), so a host that formats
  differently loses addresses without a trace;
- next/format statuses are ignored: a failing
  next reads as end-of-list (out_ok stays 0),
  a failing format leaves out_len 0, the empty
  string parses to None and drops. Truncation
  is silent on both;
- KNOWN GAP: no addr-list free exit is declared
  anywhere in the frontend, so the list handle
  from to_socket_addr_list is never released.
  One handle leaks per resolve unless the host
  reclaims it itself; a long-running serve
  resolving per request grows host state. The
  fix needs a backend free exit (or a host-side
  arena reset), not a frontend change alone;
- unix.ml above it: service names read
  /etc/services (tcp lines only), unknown
  service answers [] without resolving, empty
  host is any/loopback by AI_PASSIVE,
  AI_NUMERICHOST never touches the resolver,
  ai_protocol is 17 for SOCK_DGRAM else 6,
  canonname is the query string itself.
  getnameinfo is numeric only and refuses
  NI_NAMEREQD loudly (no_exit) rather than
  dressing a number as a name. gethostname
  reads /proc/sys/kernel/hostname because the
  backend hostname exit segfaults (utsname).

Pinned, 2026-12-29:
- the three extern declarations verbatim in
  bin/main.ml, each exactly once, and no
  addr-list free exit declared;
- ocaml_u_resolve body shapes above: bounce,
  GIL window, 64 cap, 128 format buffer,
  ignored next/format statuses, (array, cnt);
- primitive arity and the unix.ml external;
- unix.ml resolve/getaddrinfo/gethostbyname/
  getnameinfo/service_port shapes;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/dns_resolve_contract_audit.py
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
        "@extern sa_std_net_to_socket_addr_list(&host: ptr, "
        "host_len: u64, port: u32, &out_handle: ptr) -> i64",
        "@extern sa_std_net_addr_list_next(list: u64, "
        "&out_ok: ptr, &out_addr: ptr) -> i64",
        "@extern sa_std_net_addr_format(addr: u64, &out: ptr, "
        "out_cap: u64, &out_len: ptr) -> i64"):
    check("extern declared once: " + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("known gap: no addr-list free exit declared anywhere",
      "addr_list_free" not in main_ml
      and "addr_list_drop" not in main_ml
      and "addr_list_release" not in main_ml)


def body_of(name):
    m = re.search(r"@%s\(.*?(?=\n@|\Z)" % name, main_ml, re.S)
    return m.group(0) if m else ""


rs = body_of("ocaml_u_resolve")
check("ocaml_u_resolve body found", bool(rs))
check("resolve: host bounced out, length passed, no heap address",
      "p = call @ocaml_io_bounce_out(host, n)" in rs
      and "st = call @sa_std_net_to_socket_addr_list(&p, n, port, &out)"
      in rs)
check("resolve: GIL released across resolver only, no errno capture",
      rs.find("thr_tok = call @ocaml_thr_release()")
      < rs.find("@sa_std_net_to_socket_addr_list")
      < rs.find("call @ocaml_thr_acquire(thr_tok)")
      < rs.find("@sa_std_net_addr_list_next")
      and "sa_last_errno" not in rs)
check("resolve: nonzero status answers empty (array, 0)",
      "bad = ne st, 0" in rs
      and "br bad -> L_DONE, L_GO" in rs
      and "cnt = 0" in rs)
check("resolve: 64-address cap into fixed 64-slot array",
      "a = call @ocaml_alloc(64, 0)" in rs
      and "more = slt cnt, 64" in rs
      and "pr = call @ocaml_raw_pair(a, cnt)" in rs)
check("resolve: next status ignored, out_ok 0 ends the list",
      "st2 = call @sa_std_net_addr_list_next(lst, &o2, &o3)" in rs
      and "ok = load out+8" in rs
      and "st2" not in rs.split("addr_list_next")[1].split("\n")[1])
check("resolve: format into 128 buffer, status ignored, len trusted",
      "buf = stack_alloc 128" in rs
      and "st3 = call @sa_std_net_addr_format(ad, &buf, 128, &o4)"
      in rs
      and "ln = load out+24" in rs
      and "s = call @ocaml_bytes_alloc(ln)" in rs)
check("resolve: list handle never freed in body (known gap)",
      rs.count("call @sa_std_net_") == 3)

check("primitive ocaml_sa_u_resolve arity 2",
      '("ocaml_sa_u_resolve", ary 2' in main_ml)
check("unix.ml declares external once",
      unix_ml.count(
          'external u_resolve : string -> int -> string array * int '
          '= "ocaml_sa_u_resolve"') == 1)

check("resolve parses formatted addrs, unparseable dropped",
      "List.filter_map (fun i -> parse_peer a.(i))" in unix_ml)
check("parse_peer shapes: [v6]:port and a.b.c.d:port, failure None",
      "let parse_peer s =" in unix_ml
      and "with _ -> None" in unix_ml)
check("service_port: numeric, /etc/services tcp only, else None",
      'read_whole_opt "/etc/services"' in unix_ml
      and '| [ _; "tcp" ] -> true' in unix_ml)
check("getaddrinfo: unknown service [], empty host any/loopback",
      "match service_port service with\n  | None -> []" in unix_ml
      and "if passive then inet_addr_any else inet_addr_loopback"
      in unix_ml)
check("getaddrinfo: AI_NUMERICHOST skips resolver, protocol 17/6",
      "else if List.mem AI_NUMERICHOST opts then" in unix_ml
      and "ai_protocol = (if socktype = SOCK_DGRAM then 17 else 6)"
      in unix_ml)
check("gethostbyname: empty resolve raises Not_found",
      "match resolve name 0 with\n  | [] -> raise Not_found"
      in unix_ml)
check("getnameinfo numeric only, NI_NAMEREQD refuses loudly",
      'no_exit "getnameinfo with NI_NAMEREQD (no reverse resolver)"'
      in unix_ml)
check("gethostname reads /proc, backend exit segfaults",
      'read_whole_opt "/proc/sys/kernel/hostname"' in unix_ml)

check("README scripts index lists this audit",
      "- scripts/dns_resolve_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/dns_resolve_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
