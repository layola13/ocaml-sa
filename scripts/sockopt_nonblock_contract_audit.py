#!/usr/bin/env python3
"""Audit: the sockopt / nonblocking contract.

Four exits carry it. This audit pins the frontend half so a
host implementing them (sunny's JS host, xiaohuoche's WASM
host) knows the exact shapes:

- four exits, all declared exactly once in the runtime text
  and never stripped (only sigmask/itimer declarations are
  ever removed), so every host must supply all four imports
  even if no program touches a socket option:
  sa_std_net_socket_getsockopt_int(handle, level i32,
  optname u32, &out_value) -> i64,
  sa_std_net_socket_setsockopt_int(handle, level, optname,
  value i32) -> i64,
  sa_std_net_socket_setsockopt(handle, level, optname,
  &value, value_len u64) -> i64 and
  sa_std_net_tcp_stream_set_nonblocking(stream, enabled
  i32) -> i64. None of the four has a capability name, so
  there is no exits-mask bit a host can leave off to refuse
  them by name. Handles are fd+1000000, added in the
  wrappers; the host never sees a bare fd here;
- status is the compressed family, not errno: 0 success,
  and unix.ml's net_fail maps 2 to EBADF 9, 3 to ENOENT 2,
  4 to EACCES 13, 1 to EINVAL 22, anything else to the
  caller's likely (92 ENOPROTOOPT for sockopts). The host
  must compress its errors into that small set; answering
  a raw errno like 92 reads as the likely anyway, but
  answering 9 reads as EINVAL, not EBADF;
- option numbers are Linux numbers, passed through
  untouched: level 1 SOL_SOCKET, 6 IPPROTO_TCP, 41
  IPPROTO_IPV6, and optnames SO_DEBUG 1, SO_REUSEADDR 2,
  SO_TYPE 3, SO_ERROR 4, SO_DONTROUTE 5, SO_BROADCAST 6,
  SO_SNDBUF 7, SO_RCVBUF 8, SO_KEEPALIVE 9, SO_OOBINLINE
  10, SO_REUSEPORT 15, SO_RCVLOWAT 18, SO_SNDLOWAT 19,
  SO_ACCEPTCONN 30, TCP_NODELAY 1, IPV6_ONLY 26. A host
  on another numbering must translate; the frontend will
  not. Bool options travel as int 1/0 through the int
  exits, getsockopt answers value <> 0;
- getsockopt_int's out slot is preset 0 and read back as
  i32. On failure unix.ml raises from the status before
  reading the value, so a failing host need not write the
  slot; on success it must write the full i32 (SO_ERROR
  is read this way and clears on the kernel side -- the
  host must reproduce the clear, or getsockopt_error
  keeps answering a stale error). setsockopt_int's value
  crosses as i32, wider values truncate at the boundary;
- there is no generic getsockopt exit in use: the backend
  one is broken (capacity passed where the kernel wants a
  length pointer), so float options (SO_RCVTIMEO 20,
  SO_SNDTIMEO 21) are write-only at the host. They go
  through the generic setsockopt with level hardcoded 1,
  a 16-byte timeval of two i64s (sec, usec) and
  value_len 16. getsockopt_float never asks the host: it
  answers what this layer set, or 0.0 -- a host-side
  default timeout is invisible to the program. SO_LINGER
  refuses by name in unix.ml and never reaches an exit;
- options set on a not-yet-materialized socket never
  reach the host at set time: unix.ml remembers them and
  replays on materialize (apply_pending), ignoring every
  replay status. So a host that rejects an option at
  replay time (say SO_REUSEPORT unsupported) fails
  silently -- the program was told success when it set
  the option on the placeholder. Reading back before
  materialize answers the remembered value, SO_TYPE
  answers 1 (SOCK_STREAM shape), everything else 0;
- set_nonblocking is misnamed for hosts: despite the
  tcp_stream name it is the generic O_NONBLOCK toggle and
  unix.ml calls it on pipes and regular files too, with
  enabled exactly 1 or 0. Any nonzero status collapses
  to EBADF 9 in set_nonblock/clear_nonblock -- a host
  that cannot make a pipe nonblocking reports EBADF to
  the program, not ENOSYS. The flag is also remembered
  frontend-side (nonblock_fds) and replayed on
  materialize with status ignored, same silent corner
  as the options;
- no wrapper in the group releases the GIL, so all four
  must be cheap and non-blocking in the host. They mutate
  the descriptor other exits see: a host that fakes
  success without applying O_NONBLOCK or SO_REUSEADDR
  breaks accept/read behaviour and bind downstream with
  no error anywhere.

Pinned, 2026-12-29:
- the four extern declarations, each exactly once;
- no capability name for any of the four; only sigmask
  and itimer declarations are ever stripped;
- handle is fd+1000000 in all three wrappers;
- compressed status mapping, likely 92 for sockopts,
  EBADF collapse for nonblock;
- Linux level/optname tables for bool and int options;
- getsockopt out preset 0, i32 read; float options
  write-only via 16-byte timeval at level 1, read back
  from frontend memory; SO_LINGER refused by name;
- placeholder options and nonblock remembered and
  replayed on materialize with status ignored;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/sockopt_nonblock_contract_audit.py
"""

import os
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

DECLS = [
    "@extern sa_std_net_socket_getsockopt_int(handle: u64, level: i32, optname: u32, &out_value: ptr) -> i64",
    "@extern sa_std_net_socket_setsockopt(handle: u64, level: i32, optname: u32, &value: ptr, value_len: u64) -> i64",
    "@extern sa_std_net_socket_setsockopt_int(handle: u64, level: i32, optname: u32, value: i32) -> i64",
    "@extern sa_std_net_tcp_stream_set_nonblocking(stream: u64, enabled: i32) -> i64",
]
for decl in DECLS:
    check("extern declared once, never stripped: " + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("no capability name for any of the four",
      '[ ("signals", 1); ("sigmask", 2); ("itimer", 4); ("ioctl", 8);'
          in main_ml
      and '("pty_fd", 16); ("term_restore", 32) ]' in main_ml
      and '("sockopt"' not in main_ml
      and '("nonblock"' not in main_ml)
check("only sigmask/itimer declarations are ever stripped",
      'sub "@extern sa_sigprocmask' in main_ml
      and 'sub "@extern sa_setitimer' in main_ml
      and 'sub "@extern sa_std_net_socket' not in main_ml
      and 'sub "@extern sa_std_net_tcp_stream_set_nonblocking'
          not in main_ml)

check("each exit called exactly once, handle fd+1000000",
      main_ml.count("call @sa_std_net_socket_getsockopt_int(") == 1
      and main_ml.count("call @sa_std_net_socket_setsockopt_int(") == 1
      and main_ml.count("call @sa_std_net_socket_setsockopt(") == 1
      and main_ml.count(
          "call @sa_std_net_tcp_stream_set_nonblocking(") == 1
      and "@ocaml_u_nonblock(fd: i64, on: i64) -> i64:\nL_ENTRY:\n"
          "    v = add fd, 1000000\n"
          "    st = call @sa_std_net_tcp_stream_set_nonblocking(v, on)"
          in main_ml)

check("compressed status mapping in net_fail",
      "let net_fail fn arg status likely =\n"
      "  match status with\n"
      "  | 2 -> fail 9 fn arg\n"
      "  | 3 -> fail 2 fn arg\n"
      "  | 4 -> fail 13 fn arg\n"
      "  | 1 -> fail 22 fn arg\n"
      "  | _ -> fail likely fn arg" in unix_ml
      and 'net_fail fn "" r.(0) 92' in unix_ml)

check("Linux level/optname tables",
      "| SO_DEBUG -> (1, 1) | SO_BROADCAST -> (1, 6) | SO_REUSEADDR -> (1, 2)"
          in unix_ml
      and "| SO_KEEPALIVE -> (1, 9) | SO_DONTROUTE -> (1, 5) | SO_OOBINLINE -> (1, 10)"
          in unix_ml
      and "| SO_ACCEPTCONN -> (1, 30) | TCP_NODELAY -> (6, 1) | IPV6_ONLY -> (41, 26)"
          in unix_ml
      and "| SO_SNDBUF -> (1, 7) | SO_RCVBUF -> (1, 8) | SO_ERROR -> (1, 4)"
          in unix_ml
      and "| SO_TYPE -> (1, 3) | SO_RCVLOWAT -> (1, 18) | SO_SNDLOWAT -> (1, 19)"
          in unix_ml)

check("getsockopt out preset 0, read as i32",
      "    out = stack_alloc 8\n    store out+0, 0\n"
      "    v = add fd, 1000000" in main_ml
      and "got = load out+0 as i32" in main_ml
      and "let e = get_opt \"getsockopt_error\" fd (1, 4) in" in unix_ml)

check("float options write-only, 16-byte timeval at level 1",
      "let float_opt = function SO_RCVTIMEO -> 20 | SO_SNDTIMEO -> 21"
          in unix_ml
      and "    tv = stack_alloc 16\n    store tv+0, sec\n"
      "    store tv+8, usec\n    v = add fd, 1000000\n"
      "    st = call @sa_std_net_socket_setsockopt(v, 1, opt, &tv, 16)"
          in main_ml
      and "let getsockopt_float fd o =\n  match sock_of fd with"
          in unix_ml
      and "u_sockopt_time" not in unix_ml.split(
          "let getsockopt_float")[1].split("let ")[0])

check("SO_LINGER refused by name, never reaches an exit",
      'let setsockopt_optint _ _ _ = no_exit "setsockopt_optint (SO_LINGER)"'
          in unix_ml
      and 'let getsockopt_optint _ _ = no_exit "getsockopt_optint (SO_LINGER)"'
          in unix_ml)

check("placeholder options remembered, replayed ignoring status",
      "  List.iter\n"
      "    (fun (level, opt, v) -> ignore (u_sockopt_int 1 fd level opt v))\n"
      "    st.sk_opts;" in unix_ml
      and "      ignore (u_sockopt_time fd opt sec usec))" in unix_ml
      and "if st.sk_nonblock || List.mem fd !nonblock_fds then "
          "ignore (u_nonblock fd 1)" in unix_ml
      and "| None -> if opt = 3 then 1 else 0)" in unix_ml)

check("nonblock any nonzero status collapses to EBADF 9",
      '  if u_nonblock fd 1 <> 0 then fail 9 "set_nonblock" "";'
          in unix_ml
      and '  if u_nonblock fd 0 <> 0 then fail 9 "clear_nonblock" "";'
          in unix_ml)

check("README scripts index lists this audit",
      "- scripts/sockopt_nonblock_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/sockopt_nonblock_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
