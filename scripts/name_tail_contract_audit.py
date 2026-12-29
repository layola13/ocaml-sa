#!/usr/bin/env python3
"""Audit: the extern name-tail census.

A host implementer registering the 150 @extern exits
(sunny's JS host, xiaohuoche's WASM host) is tempted to
group or dispatch by the last name segment -- the verb:
every *_close, every *_wait, every *_read. The census
says the tail is neither unique nor semantic:

- 150 exits use 123 distinct last segments; 104 tails
  occur exactly once, so most tails identify nothing
  beyond their single exit.
- 19 tails are shared by 46 exits: id x5 (all
  std_process identity getters), ns x4 (the time
  family), close/dir/wait x3 each, and 14 tails x2
  (get, verify, u64, read, write, raw, var, link, int,
  connect, listen, winsize, kill, create).
- The shared tails split two ways. Some stay inside
  one family (id, ns, verify, u64, var, int, connect,
  listen) and grouping them is harmless. Others cross
  families with non-equivalent semantics: close is
  fd/pty/term-epoll, wait is pty-try-wait /
  term-epoll-wait / thr-cond-wait, dir is fs-remove
  against env current-dir, read/write split fd vs
  pty, kill splits pty vs unix, create splits
  term-epoll vs thr. A tail-keyed dispatch table
  collides on exactly these.
- 10 tails carry digits (md5, x25519, dup2, log10,
  log2, expm1, log1p, atan2, u64 x2): the digit is
  part of the verb, not a version suffix to strip.
- Tail lengths run 2 to 12 characters; the commonest
  length is 4 (34 exits), and only 11 exits have a
  2-character tail (id x5, ns x4, plus two singletons).

The full name is the only registration key; the tail
is documentation. This audit pins the tail
distribution and the exact shared-tail member sets so
a new exit reusing a tail across families is a visible
decision, not a silent dispatch collision.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 123 distinct
  tails, 104 singleton tails;
- 19 shared tails covering 46 exits, head id:5 ns:4
  close:3 dir:3 wait:3, 14 tails at exactly 2;
- the 19 shared-tail member sets exactly as pinned
  below;
- 10 digit-bearing tails pinned exact;
- tail length distribution 2:11 3:27 4:34 5:27 6:25
  7:15 8:3 9:3 10:2 11:2 12:1;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/name_tail_contract_audit.py
"""

import collections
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

decls = re.findall(
    r"^@extern (sa_[a-z0-9_]+)\(([^)]*)\)\s*->\s*([a-z0-9]+)",
    main_ml, re.M)
check("150 extern declarations", len(decls) == 150, str(len(decls)))

names = [n for n, p, r in decls]
tails = collections.Counter(n.split("_")[-1] for n in names)

check("123 distinct tails, 104 singleton",
      len(tails) == 123
      and sum(1 for v in tails.values() if v == 1) == 104,
      "%d distinct" % len(tails))

shared = {k: v for k, v in tails.items() if v > 1}
check("19 shared tails covering 46 exits",
      len(shared) == 19 and sum(shared.values()) == 46,
      str(sorted(shared.items())))
check("tail head id:5 ns:4 close:3 dir:3 wait:3",
      tails["id"] == 5 and tails["ns"] == 4
      and tails["close"] == 3 and tails["dir"] == 3
      and tails["wait"] == 3
      and sum(1 for v in tails.values() if v == 2) == 14,
      str(tails.most_common(6)))

expected_members = {
    "id": ["sa_std_process_child_id", "sa_std_process_group_id",
           "sa_std_process_id", "sa_std_process_parent_id",
           "sa_std_process_user_id"],
    "ns": ["sa_time_cpu_ns", "sa_time_instant_ns",
           "sa_time_sleep_ns", "sa_time_unix_ns"],
    "close": ["sa_fd_close", "sa_pty_close",
              "sa_term_epoll_close"],
    "dir": ["sa_env_current_dir", "sa_env_set_current_dir",
            "sa_fs_remove_dir"],
    "wait": ["sa_pty_try_wait", "sa_term_epoll_wait",
             "sa_thr_cond_wait"],
    "get": ["sa_env_get", "sa_thr_tls_get"],
    "verify": ["sa_ecdsa_p256_verify", "sa_ecdsa_p384_verify"],
    "u64": ["sa_modstate_get_u64", "sa_modstate_set_u64"],
    "read": ["sa_fd_read", "sa_pty_read"],
    "write": ["sa_fd_write", "sa_pty_write"],
    "raw": ["sa_std_fd_dup_raw", "sa_std_process_wait_raw"],
    "var": ["sa_env_remove_var", "sa_env_set_var"],
    "link": ["sa_fs_hard_link", "sa_std_fs_read_link"],
    "int": ["sa_std_net_socket_getsockopt_int",
            "sa_std_net_socket_setsockopt_int"],
    "connect": ["sa_std_net_tcp_connect",
                "sa_std_net_unix_connect"],
    "listen": ["sa_std_net_tcp_listen",
               "sa_std_net_unix_listen"],
    "winsize": ["sa_pty_winsize", "sa_term_winsize"],
    "kill": ["sa_pty_kill", "sa_unix_kill"],
    "create": ["sa_term_epoll_create", "sa_thr_create"],
}
actual_members = {
    t: sorted(n for n in names if n.split("_")[-1] == t)
    for t in shared}
check("19 shared-tail member sets pinned exact",
      actual_members == expected_members,
      str({k: v for k, v in actual_members.items()
           if expected_members.get(k) != v}))

digit_tails = sorted(n for n in names
                     if any(c.isdigit()
                            for c in n.split("_")[-1]))
check("10 digit-bearing tails pinned exact",
      digit_tails == ["sa_dup2", "sa_math_atan2",
                      "sa_math_expm1", "sa_math_log10",
                      "sa_math_log1p", "sa_math_log2",
                      "sa_md5", "sa_modstate_get_u64",
                      "sa_modstate_set_u64", "sa_x25519"],
      str(digit_tails))

lengths = collections.Counter(len(n.split("_")[-1])
                              for n in names)
check("tail length distribution pinned",
      dict(lengths) == {2: 11, 3: 27, 4: 34, 5: 27, 6: 25,
                        7: 15, 8: 3, 9: 3, 10: 2, 11: 2,
                        12: 1},
      str(sorted(lengths.items())))

check("README index lists name tail audit",
      "scripts/name_tail_contract_audit.py" in readme)
check("ci.yml runs name tail audit",
      "python3 scripts/name_tail_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
