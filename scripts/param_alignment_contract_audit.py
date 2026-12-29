#!/usr/bin/env python3
"""Audit: the extern parameter alignment-padding census.

A host implementing the 150 @extern exits (sunny's JS
host, xiaohuoche's WASM host) may lay parameters out in
declaration order at natural alignment (ptr/u64/i64/f64
8 bytes, i32/u32 4, u16 2) instead of packing them.
That layout is nearly free on this surface:

- 133 of 150 declarations need zero internal padding,
  16 need exactly 4 bytes, and one needs 8:
  sa_term_epoll_ctl alternates u64/u32 twice
  (u64, u32, u64, u32, u64), so it pays the 4-byte
  gap twice. Total internal padding is 72 bytes
  across the whole surface.
- The 17 padded declarations are pinned below; every
  one is a narrow parameter (i32/u32, or the paired
  u16s in sa_pty_spawn_cwd) followed by an 8-byte
  parameter. Narrow parameters that end a declaration
  or pair up (u32,u32) cost nothing internally.
- Tail padding to an 8-byte frame boundary is a
  different set: 16 declarations end 4 mod 8 and need
  4 tail bytes, 134 need none. Only sa_unix_waitpid
  pays both internal and tail padding; 118 pay
  neither. Aligned frame sizes total 2,776 bytes
  against 2,640 packed, a 136-byte (5.2%) tax.
- Alignment changes the widest frame: packed,
  sa_aes_gcm_encrypt/decrypt at 80 bytes beat
  sa_std_process_spawn_command_ext at 76; aligned,
  spawn grows by its 4 padding bytes to 80 and ties.
  No aligned frame exceeds 80 bytes, so one 80-byte
  frame buffer serves every exit either way.

This audit pins the padding distribution and both
sets so a new declaration that interleaves narrow and
wide parameters (a second epoll_ctl shape), or pushes
an aligned frame past 80 bytes, is a visible decision
for every host's frame layout.

Pinned, 2026-12-30:
- exactly 150 extern declarations; internal padding
  0 x133, 4 x16, 8 x1 (sa_term_epoll_ctl), total 72;
- tail padding 0 x134, 4 x16; only sa_unix_waitpid
  pays both, 118 pay neither;
- aligned sizes total 2,776 vs 2,640 packed, max 80
  (aes pair and spawn_command_ext tied);
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/param_alignment_contract_audit.py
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
    off = pad = 0
    for t in types:
        align = WIDTH[t]
        if off % align:
            pad += align - off % align
            off += align - off % align
        off += align
    tail = (8 - off % 8) % 8 if types else 0
    rows.append((name, types, sum(WIDTH[t] for t in types),
                 pad, off, tail))

pads = collections.Counter(r[3] for r in rows)
check("internal padding 0x133 4x16 8x1, total 72",
      dict(pads) == {0: 133, 4: 16, 8: 1}
      and sum(r[3] for r in rows) == 72,
      str(sorted(pads.items())))
check("only sa_term_epoll_ctl pads 8 (u64/u32 twice)",
      {r[0] for r in rows if r[3] == 8} == {"sa_term_epoll_ctl"},
      str([r[0] for r in rows if r[3] == 8]))

padded = {r[0] for r in rows if r[3]}
check("padded set pinned exact (17)",
      padded == {"sa_fd_read", "sa_fd_write",
                 "sa_std_fs_open_options",
                 "sa_std_fs_file_seek", "sa_std_fd_dup_raw",
                 "sa_std_net_tcp_connect",
                 "sa_std_net_tcp_listen",
                 "sa_std_net_to_socket_addr_list",
                 "sa_std_process_spawn_command_ext",
                 "sa_pty_spawn_cwd", "sa_pty_poll",
                 "sa_term_epoll_create", "sa_term_epoll_ctl",
                 "sa_term_epoll_wait", "sa_sigprocmask",
                 "sa_unix_waitpid", "sa_fstat"},
      str(sorted(padded)))

tails = collections.Counter(r[5] for r in rows)
check("tail padding 0x134 4x16",
      dict(tails) == {0: 134, 4: 16}, str(sorted(tails.items())))
check("tail set pinned exact (16)",
      {r[0] for r in rows if r[5]}
      == {"sa_access", "sa_chmod", "sa_dup2", "sa_fd_close",
          "sa_fs_create_dir_mode", "sa_fs_mkfifo",
          "sa_net_tcp_stream_shutdown", "sa_pipe",
          "sa_pty_kill", "sa_pty_resize",
          "sa_std_net_socket_setsockopt_int",
          "sa_std_net_tcp_stream_set_nonblocking",
          "sa_umask", "sa_unix_getpgid", "sa_unix_getsid",
          "sa_unix_waitpid"},
      str(sorted(r[0] for r in rows if r[5])))
check("only waitpid pays both, 118 pay neither",
      {r[0] for r in rows if r[3] and r[5]}
      == {"sa_unix_waitpid"}
      and sum(1 for r in rows if not r[3] and not r[5]) == 118,
      str([r[0] for r in rows if r[3] and r[5]]))

aligned = {r[0]: r[4] + r[5] for r in rows}
check("aligned total 2776 vs packed 2640, max 80",
      sum(aligned.values()) == 2776
      and sum(r[2] for r in rows) == 2640
      and max(aligned.values()) == 80,
      "%d vs %d max %d" % (sum(aligned.values()),
                           sum(r[2] for r in rows),
                           max(aligned.values())))
check("aligned widest ties aes pair and spawn at 80",
      {n for n, s in aligned.items() if s == 80}
      == {"sa_aes_gcm_encrypt", "sa_aes_gcm_decrypt",
          "sa_std_process_spawn_command_ext"},
      str([n for n, s in aligned.items() if s == 80]))

check("README index lists param alignment audit",
      "scripts/param_alignment_contract_audit.py" in readme)
check("ci.yml runs param alignment audit",
      "python3 scripts/param_alignment_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
