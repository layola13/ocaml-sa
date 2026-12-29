#!/usr/bin/env python3
"""Audit: the extern signature byte-width census.

A host implementing the 150 @extern exits (sunny's JS
host, xiaohuoche's WASM host) marshals parameters into
slots whose total width is not the parameter count:
ptr/u64/i64/f64 are 8 bytes, i32/u32 are 4, u16 is 2.
Summed per declaration the widths are:

- 0 to 80 bytes, 2,640 bytes in total, mean 17.6.
  121 exits fit in 24 bytes and 138 in 32; the bulk
  marshals through a small fixed frame.
- Every width is a multiple of 4: 120 exits are a
  multiple of 8 and 30 are 4 mod 8, none is odd or
  2 mod 4. The only sub-4-byte surface, the four u16
  pty cols/rows, occurs in pairs inside two
  declarations, so no signature ever needs a 2-byte
  tail slot. A host may round every frame to 4 bytes
  and lose nothing; rounding to 8 wastes 4 bytes on
  exactly the 30 pinned below.
- Width is not arity: the widest exits are
  sa_aes_gcm_encrypt/decrypt at 80 bytes (10 params,
  all 8-byte), wider than sa_std_process_spawn_command_ext at 76 despite its 12 params, because
  spawn carries narrow flags. sa_pty_spawn_cwd is
  60 (9 params) and sa_unix_execve 48 (6 params);
  no other exit exceeds 40. A frame sized from the
  parameter count alone (12 x 8 = 96) overshoots,
  and one sized from a 6-param cap undershoots
  execve.
- The narrow end is four 4-byte exits (sa_fd_close,
  sa_unix_getpgid, sa_unix_getsid, sa_umask: a lone
  i32/u32) beside the 14 zero-parameter readings.
  Same arity, different width is normal: 2-param
  exits span 8/12/16 bytes, 3-param 12..24, 6-param
  32/36/48.

This audit pins the width distribution, the 4-mod-8
set and the wide tail so a new exit wider than 80
bytes, or the first odd-width signature, is a visible
decision for every host's frame sizing.

Pinned, 2026-12-30:
- exactly 150 extern declarations, parameter widths
  0..80 bytes, total 2,640, distribution 0:14 4:4
  8:40 12:9 16:26 20:9 24:19 28:3 32:14 36:3 40:4
  48:1 60:1 76:1 80:2;
- 120 widths a multiple of 8, 30 at 4 mod 8 (exact
  set below), none odd or 2 mod 4; u16 only inside
  sa_pty_spawn_cwd and sa_pty_resize, in pairs;
- widest sa_aes_gcm_encrypt/decrypt 80, then
  spawn_command_ext 76, pty_spawn_cwd 60, execve 48,
  nothing else above 40;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/signature_width_contract_audit.py
"""

import collections
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]

WIDTH = {"ptr": 8, "u64": 8, "i64": 8, "f64": 8,
         "i32": 4, "u32": 4, "u16": 2}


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

rows = []
for name, params, _ret in decls:
    types = [p.rsplit(":", 1)[-1].strip()
             for p in params.split(",") if p.strip()]
    rows.append((name, types, sum(WIDTH[t] for t in types)))

widths = [w for _n, _t, w in rows]
check("widths 0..80, total 2640 bytes",
      min(widths) == 0 and max(widths) == 80
      and sum(widths) == 2640,
      "%d..%d total %d" % (min(widths), max(widths), sum(widths)))
check("121 exits <=24 bytes, 138 <=32",
      sum(1 for w in widths if w <= 24) == 121
      and sum(1 for w in widths if w <= 32) == 138,
      str(sorted(collections.Counter(widths).items())))

dist = collections.Counter(widths)
check("width distribution pinned",
      dict(dist) == {0: 14, 4: 4, 8: 40, 12: 9, 16: 26,
                     20: 9, 24: 19, 28: 3, 32: 14, 36: 3,
                     40: 4, 48: 1, 60: 1, 76: 1, 80: 2},
      str(sorted(dist.items())))
check("all widths multiple of 4, 120 of 8, 30 at 4 mod 8",
      all(w % 4 == 0 for w in widths)
      and sum(1 for w in widths if w % 8 == 0) == 120
      and sum(1 for w in widths if w % 8 == 4) == 30,
      str(sorted(collections.Counter(w % 8 for w in widths).items())))

mod4 = {n for n, _t, w in rows if w % 8 == 4}
check("4-mod-8 set pinned exact",
      mod4 == {"sa_fd_read", "sa_fd_write", "sa_fd_close",
               "sa_std_fs_open_options", "sa_std_fs_file_seek",
               "sa_fs_create_dir_mode",
               "sa_net_tcp_stream_shutdown", "sa_std_fd_dup_raw",
               "sa_std_net_socket_setsockopt_int",
               "sa_std_net_tcp_connect", "sa_std_net_tcp_listen",
               "sa_std_net_tcp_stream_set_nonblocking",
               "sa_std_net_to_socket_addr_list",
               "sa_std_process_spawn_command_ext",
               "sa_pty_spawn_cwd", "sa_pty_poll", "sa_pty_resize",
               "sa_pty_kill", "sa_term_epoll_create",
               "sa_term_epoll_wait", "sa_sigprocmask",
               "sa_unix_getpgid", "sa_unix_getsid", "sa_pipe",
               "sa_dup2", "sa_umask", "sa_fstat", "sa_access",
               "sa_chmod", "sa_fs_mkfifo"},
      str(sorted(mod4)))

check("u16 only in pty pair declarations, in pairs",
      {n: t.count("u16") for n, t, _w in rows if "u16" in t}
      == {"sa_pty_spawn_cwd": 2, "sa_pty_resize": 2},
      str([(n, t) for n, t, _w in rows if "u16" in t]))

wide = {n: w for n, _t, w in rows if w > 40}
check("wide tail >40 pinned: aes 80 x2, spawn 76, pty 60, execve 48",
      wide == {"sa_aes_gcm_encrypt": 80, "sa_aes_gcm_decrypt": 80,
               "sa_std_process_spawn_command_ext": 76,
               "sa_pty_spawn_cwd": 60, "sa_unix_execve": 48},
      str(wide))
check("four 4-byte exits pinned",
      {n for n, _t, w in rows if w == 4}
      == {"sa_fd_close", "sa_unix_getpgid", "sa_unix_getsid",
          "sa_umask"},
      str([n for n, _t, w in rows if w == 4]))

by_arity = collections.defaultdict(set)
for _n, types, w in rows:
    by_arity[len(types)].add(w)
check("same arity spans widths (2:8/12/16, 6:32/36/48)",
      by_arity[2] == {8, 12, 16} and by_arity[3] == {12, 16, 20, 24}
      and by_arity[6] == {32, 36, 48},
      str({k: sorted(v) for k, v in sorted(by_arity.items())}))

check("README index lists signature width audit",
      "scripts/signature_width_contract_audit.py" in readme)
check("ci.yml runs signature width audit",
      "python3 scripts/signature_width_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
