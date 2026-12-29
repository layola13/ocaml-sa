#!/usr/bin/env python3
"""Audit: the handle-shape census.

One descriptor number crosses the backend boundary in three
different shapes, and a host implementing the exits (sunny's
JS host, xiaohuoche's WASM host) that mixes them up is off by
exactly 1000000 or dereferences a number as a pointer. The
frontend half is pinned here so the shapes cannot drift
silently:

- handle word out: sa_std_fs_open_options and
  sa_std_fd_dup_raw answer through their out slot a single
  word, fd + 1000000. Three call sites subtract the offset
  (ocaml_raw_open, ocaml_uname_field, ocaml_u_dup) and no
  other site in the template does. Note the asymmetry inside
  dup: the input fd goes in bare, the answer comes back as a
  handle word;
- descriptor pointer out: the net family answers a pointer
  to a handle block whose first word is the bare fd, no
  offset. Six exits, seven descriptors: unix_pair (two),
  tcp_listen, tcp_connect, unix_listen, unix_connect and
  accept (tcp_accept_addr / unix_accept share the wrapper).
  None of these wrappers subtracts anything from the loaded
  word;
- handle in: ten call sites add 1000000 to a bare fd before
  calling -- is_terminal, set_nonblocking, shutdown,
  term_raw_enter, term_winsize, epoll_ctl, accept (the
  listener), peek, and both sockopt shapes. Every other
  fd-taking exit (fd_read/write/close, dup_raw in, seek,
  ioctl) takes the bare number, so the offset is a property
  of the individual exit, not of the descriptor;
- the same literal 1000000 also appears once as the
  read_dir_entries entry cap, which is not a handle at all;
  a host must not read it as one.

Pinned, 2026-12-30:
- exactly ten "v = add fd, 1000000" sites, in the ten
  wrappers named above, each feeding the named exit;
- exactly three "sub h, 1000000" sites, in raw_open,
  uname_field and u_dup, each after its named exit;
- the seven descriptor loads (b1/b2 for pair, b for the
  four listen/connect wrappers, cfd for accept) with no
  subtraction in those bodies except accept's listener add;
- the bare-fd contrast sites keep no offset arithmetic;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/handle_shape_contract_audit.py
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
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")


def body_of(name):
    m = re.search(r"@%s\(.*?(?=\n@[a-z0-9_]+\(|\Z)" % name,
                  main_ml, re.S)
    return m.group(0) if m else ""


# --- handle in: ten add sites, each feeding its exit --------
HANDLE_IN = (
    ("ocaml_u_isatty", "sa_std_fd_is_terminal(v, &out)"),
    ("ocaml_u_nonblock",
     "sa_std_net_tcp_stream_set_nonblocking(v, on)"),
    ("ocaml_u_shutdown", "sa_net_tcp_stream_shutdown(v, how)"),
    ("ocaml_u_raw_enter", "sa_term_raw_enter(v, &out)"),
    ("ocaml_notty_winsize", "sa_term_winsize(v, &out)"),
    ("ocaml_u_epoll", "sa_term_epoll_ctl(ep, 1, v, want, i)"),
    ("ocaml_u_accept", "sa_std_net_unix_accept(v, &out)"),
    ("ocaml_u_peek", "sa_std_net_tcp_stream_peek(v, &p, n, &out)"),
    ("ocaml_u_sockopt_int",
     "sa_std_net_socket_setsockopt_int(v, level, opt, val)"),
    ("ocaml_u_sockopt_time",
     "sa_std_net_socket_setsockopt(v, 1, opt, &tv, 16)"),
)
check("exactly ten handle-in add sites in the template",
      main_ml.count("v = add fd, 1000000") == 10,
      "count %d" % main_ml.count("v = add fd, 1000000"))
for wrapper, call in HANDLE_IN:
    body = body_of(wrapper)
    check(wrapper + " adds the offset once and feeds " + call,
          body.count("v = add fd, 1000000") == 1
          and ("call @" + call) in body
          and body.index("v = add fd, 1000000")
          < body.index("call @" + call))

# --- handle word out: three subtract sites ------------------
HANDLE_OUT = (
    ("ocaml_raw_open", "sa_std_fs_open_options", "fd"),
    ("ocaml_uname_field", "sa_std_fs_open_options", "fd"),
    ("ocaml_u_dup", "sa_std_fd_dup_raw", "d"),
)
check("exactly three handle-out subtract sites in the template",
      main_ml.count("sub h, 1000000") == 3,
      "count %d" % main_ml.count("sub h, 1000000"))
for wrapper, exit_name, var in HANDLE_OUT:
    body = body_of(wrapper)
    check(wrapper + " subtracts the offset from the "
          + exit_name + " answer",
          ("h = load out+0" in body)
          and ("%s = sub h, 1000000" % var) in body
          and body.index("call @" + exit_name)
          < body.index("sub h, 1000000"))

# dup asymmetry: bare fd in, handle word out, in one wrapper.
dup = body_of("ocaml_u_dup")
check("dup takes a bare fd in and answers a handle word out",
      "call @sa_std_fd_dup_raw(fd, &out)" in dup
      and "add fd, 1000000" not in dup)

# --- descriptor pointer out: bare fd at block+0 --------------
DESCRIPTOR_OUT = (
    ("ocaml_u_pair", ("b1 = load out+0", "r = load b1+0",
                      "b2 = load out+8", "q = load b2+0")),
    ("ocaml_u_tcp_listen", ("b = load out+0", "fd = load b+0")),
    ("ocaml_u_tcp_connect", ("b = load out+0", "fd = load b+0")),
    ("ocaml_u_unix_listen", ("b = load out+0", "fd = load b+0")),
    ("ocaml_u_unix_connect", ("b = load out+0", "fd = load b+0")),
    ("ocaml_u_accept", ("b = load out+0", "cfd = load b+0")),
)
for wrapper, loads in DESCRIPTOR_OUT:
    body = body_of(wrapper)
    # accept alone also carries the listener handle-in add;
    # every other descriptor wrapper has no offset at all.
    check(wrapper + " loads the bare fd from descriptor+0, "
          "no subtraction",
          all(s in body for s in loads)
          and "sub h, 1000000" not in body
          and (wrapper == "ocaml_u_accept"
               or "1000000" not in body))
check("the template comment names the descriptor shape",
      "handle blocks whose first" in main_ml
      and "word is a bare fd" in main_ml)

# --- bare-fd contrast: no offset arithmetic ------------------
for wrapper, call in (
        ("ocaml_raw_close", "call @sa_fd_close(fd)"),
        ("ocaml_raw_seek",
         "call @sa_std_fs_file_seek(fd, whence, off, &out)"),
        ("ocaml_ioctl", "call @sa_ioctl(fd, req, arg)")):
    body = body_of(wrapper)
    check(wrapper + " passes the bare fd, no offset",
          call in body and "1000000" not in body)

# --- the literal that is not a handle ------------------------
check("read_dir_entries cap 1000000 is a count, not a handle",
      "call @sa_std_fs_read_dir_entries(&p, n, 1000000, &out)"
      in body_of("ocaml_raw_readdir"))

# --- registration --------------------------------------------
check("README scripts index lists this audit",
      "scripts/handle_shape_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/handle_shape_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
