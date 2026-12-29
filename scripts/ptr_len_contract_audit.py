#!/usr/bin/env python3
"""Audit: the ptr+len pairing census.

Every pointer that crosses the backend boundary is one of two
shapes, and a host implementing the exits (sunny's JS host,
xiaohuoche's WASM host) must not confuse them:

- length-paired: the ptr is immediately followed by a len/cap
  word. The frontend bounce (ocaml_io_bounce_out) copies
  exactly n bytes into scratch and writes no NUL terminator,
  so the host must read/write by the length word alone --
  scanning for a C string terminator reads past the buffer
  into whatever scratch holds next, and assuming a terminator
  exists truncates paths that contain no NUL only by luck.
  64 such ptrs: 57 len-shaped (host reads exactly len bytes:
  path/host/name/argv/envp/val/seq/key/data...) and 7
  cap-shaped (host writes at most cap: aes-gcm out x2,
  addr_format out, tcp peek buf, pty_read buf, fd_read buf,
  epoll_wait events with max_events). 62 length words are
  u64; the two i64 exceptions are fd_read cap and fd_write
  len, the oldest exits.
- unpaired: 77 ptrs with no length word in the signature.
  Their size is contract, not data: out/old slots the host
  writes one word (or the pinned struct) into, the stat
  family's 144-byte out x3, fixed-size crypto inputs (aes
  nonce x2, ecdsa pk/sig x2 each, x25519 scalar/u, md5 out
  16 bytes), sigset/itimer blocks, mutex/cond objects x5,
  and thr_create's entry function pointer. A new unpaired
  ptr appearing without being added to the pinned set below
  means a host would have to guess a size -- that is the
  drift this audit makes loud.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 141 ptr params, 64 paired
  (57 len + 7 cap) and 77 unpaired, the unpaired set exactly
  the pinned list;
- length words 62 u64 + 2 i64 (fd_read/fd_write only);
- ocaml_io_bounce_out copies exactly n via one memmove and
  stores nothing after it (no NUL), raw_open passes the
  str_len word as the length;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/ptr_len_contract_audit.py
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

exts = re.findall(r"^@extern (sa_[a-z0-9_]+)\(([^)]*)\) -> (\w+)",
                  main_ml, re.M)
check("150 extern declarations", len(exts) == 150, str(len(exts)))

paired = []
unpaired = []
for name, params, _ret in exts:
    ps = [p.strip() for p in params.split(",") if p.strip()]
    for i, p in enumerate(ps):
        if ": ptr" not in p:
            continue
        pname = p.split(":")[0].strip().lstrip("&*")
        nxt = ps[i + 1] if i + 1 < len(ps) else ""
        m = re.match(r"(\w*(?:len|cap)|max_events): (u64|i64)$", nxt)
        if m:
            paired.append((name, pname, m.group(1), m.group(2)))
        else:
            unpaired.append((name, pname))

check("141 ptr params", len(paired) + len(unpaired) == 141,
      str(len(paired) + len(unpaired)))
check("64 length-paired ptrs", len(paired) == 64, str(len(paired)))
check("77 unpaired ptrs", len(unpaired) == 77, str(len(unpaired)))

cap = [p for p in paired if p[2].endswith("cap")
       or p[2] == "max_events"]
check("7 cap-shaped (host writes at most cap)", len(cap) == 7,
      str(cap))
check("57 len-shaped (host reads exactly len)",
      len(paired) - len(cap) == 57)
i64 = [(n, p) for n, p, _l, ty in paired if ty == "i64"]
check("length words 62 u64, i64 only fd_read/fd_write",
      len(paired) - len(i64) == 62
      and sorted(i64) == [("sa_fd_read", "buf"),
                          ("sa_fd_write", "buf")],
      str(i64))

PINNED_UNPAIRED = [
    ('sa_aes_gcm_decrypt', 'nonce'), ('sa_aes_gcm_decrypt', 'out_len'),
    ('sa_aes_gcm_encrypt', 'nonce'), ('sa_aes_gcm_encrypt', 'out_len'),
    ('sa_ecdsa_p256_verify', 'out_valid'),
    ('sa_ecdsa_p256_verify', 'pk'), ('sa_ecdsa_p256_verify', 'sig'),
    ('sa_ecdsa_p384_verify', 'out_valid'),
    ('sa_ecdsa_p384_verify', 'pk'), ('sa_ecdsa_p384_verify', 'sig'),
    ('sa_fs_dir_entries_entry', 'out_kind'),
    ('sa_fs_dir_entries_entry', 'out_name_len'),
    ('sa_fs_dir_entries_entry', 'out_name_ptr'), ('sa_fstat', 'out'),
    ('sa_getitimer', 'interval'), ('sa_getitimer', 'value'),
    ('sa_lstat', 'out'), ('sa_md5', 'out'), ('sa_pipe', 'out'),
    ('sa_pty_master_fd', 'out_fd'), ('sa_pty_pid', 'out_pid'),
    ('sa_pty_poll', 'out_events'), ('sa_pty_read', 'out_read'),
    ('sa_pty_spawn_cwd', 'out_handle'),
    ('sa_pty_try_wait', 'out_done'), ('sa_pty_try_wait', 'out_status'),
    ('sa_pty_winsize', 'out_cols'), ('sa_pty_winsize', 'out_rows'),
    ('sa_pty_write', 'out_written'),
    ('sa_setitimer', 'old_interval'), ('sa_setitimer', 'old_value'),
    ('sa_sigpending', 'out'), ('sa_sigprocmask', 'old'),
    ('sa_stat', 'out'), ('sa_std_fd_dup_raw', 'out_handle'),
    ('sa_std_fd_is_terminal', 'out_flag'),
    ('sa_std_fs_canonicalize', 'out_handle'),
    ('sa_std_fs_file_seek', 'out_pos'),
    ('sa_std_fs_open_options', 'out_handle'),
    ('sa_std_fs_read_dir_entries', 'out_handle'),
    ('sa_std_fs_read_link', 'out_handle'),
    ('sa_std_net_addr_format', 'out_len'),
    ('sa_std_net_addr_list_next', 'out_addr'),
    ('sa_std_net_addr_list_next', 'out_ok'),
    ('sa_std_net_socket_getsockopt_int', 'out_value'),
    ('sa_std_net_tcp_accept_addr', 'out_addr'),
    ('sa_std_net_tcp_accept_addr', 'out_stream'),
    ('sa_std_net_tcp_connect', 'out_handle'),
    ('sa_std_net_tcp_listen', 'out_bound_port'),
    ('sa_std_net_tcp_listen', 'out_handle'),
    ('sa_std_net_tcp_stream_peek', 'out_read'),
    ('sa_std_net_to_socket_addr_list', 'out_handle'),
    ('sa_std_net_unix_accept', 'out_handle'),
    ('sa_std_net_unix_connect', 'out_handle'),
    ('sa_std_net_unix_listen', 'out_handle'),
    ('sa_std_net_unix_pair', 'out_left'),
    ('sa_std_net_unix_pair', 'out_right'),
    ('sa_std_process_child_id', 'out_pid'),
    ('sa_std_process_spawn', 'out_handle'),
    ('sa_std_process_spawn_command_ext', 'out_handle'),
    ('sa_std_process_wait_raw', 'out_raw'),
    ('sa_term_epoll_create', 'out_handle'),
    ('sa_term_epoll_wait', 'out_count'),
    ('sa_term_raw_enter', 'out_session'),
    ('sa_term_winsize', 'out_size'), ('sa_thr_cond_broadcast', 'c'),
    ('sa_thr_cond_wait', 'c'), ('sa_thr_cond_wait', 'm'),
    ('sa_thr_create', 'entry'), ('sa_thr_create', 'out'),
    ('sa_thr_join', 'out'), ('sa_thr_mutex_lock', 'm'),
    ('sa_thr_mutex_unlock', 'm'), ('sa_unix_waitpid', 'out'),
    ('sa_x25519', 'out'), ('sa_x25519', 'scalar'),
    ('sa_x25519', 'u'),
]
check("unpaired set exactly the pinned 77",
      sorted(unpaired) == sorted(PINNED_UNPAIRED),
      str(sorted(set(unpaired) ^ set(PINNED_UNPAIRED))))

m = re.search(r"@ocaml_io_bounce_out\(.*?(?=\n@ocaml_)",
              main_ml, re.S)
bounce = m.group(0) if m else ""
check("bounce_out copies exactly n, one memmove, no NUL store",
      bounce.count("call @memmove(&p, &src, n)") == 1
      and "store" not in bounce)
check("raw_open passes str_len word as open_options length",
      "n = call @ocaml_str_len(path)" in main_ml
      and "call @sa_std_fs_open_options(&p, n, flags, perm, custom, &out)"
      in main_ml)

check("README index lists ptr_len audit",
      "scripts/ptr_len_contract_audit.py" in readme)
check("ci.yml runs ptr_len audit",
      "python3 scripts/ptr_len_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
