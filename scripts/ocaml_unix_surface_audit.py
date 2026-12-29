#!/usr/bin/env python3
"""Audit: the frontend's own Unix remainder stays known.

ocaml_process pins fork/wait/kill/pipe/rename,
ocaml_file pins openfile/close/read/write/lseek/stat/
mkdir and ocaml_net_time pins gettimeofday/sleepf/
select/setitimer/getpid, but the rest of the frontend's
Unix surface was unpinned (found 2026-12-29): the bare
Unix spelling itself (259 across the three bin .ml
files), the wait-status constructors WEXITED 14 /
WSIGNALED 2 / WSTOPPED 2 / WNOHANG 3, Unix.Unix_error
12 with EINTR 3 / ECHILD 3 / EEXIST 2, the open flags
O_RDONLY 7 and O_WRONLY/O_CREAT/O_APPEND/O_CLOEXEC 1
each (spawn_plan log file), SEEK_SET 7, the stat fields
st_size 6 / st_mtime 2 / st_ino 2 / st_dev 2, the
itimer shape ITIMER_PROF/it_interval/it_value 4 each,
and singletons nice, environment (comment only),
write_substring, file_descr, process_status and cmi
(comment only).  The emitted runtime names are the
exact seam the WASM/JS/C backends must each supply or
refuse loudly: 11 sa_unix names (22 spellings, the
bare sa_unix once in a comment), sa_fd_read 5 /
sa_fd_close 3 / sa_fd_write 2 / sa_fd_of_chan 1,
sa_stat 3 / sa_fstat 3 and 16 sa_fs_* names.  One new
constructor, flag or sa_unix/sa_fs name slipped into
bin would quietly widen that contract, surfacing only
at backend integration.  Terminal control, uid/gid
mutation, umask, chroot/fchdir, address-info and
socketpair/msg spellings are all zero: the compiler
never touches a tty, credentials or the network.

Pinned, 2026-12-29 (counts include this audit itself):
- tracked census at least 750, bin .ml set exactly the
  known three;
- bare Unix, wait-status/errno/open-flag/stat-field/
  itimer spellings and every sa_unix/sa_fd/sa_stat/
  sa_fstat/sa_fs_* count exactly as censused, per file;
- terminal, credential, umask/chroot and address-info
  spellings appear nowhere in bin;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_unix_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BIN_ML = ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"]

EXACT = {
    r'\bUnix\b': {'bin/dce.ml': 74, 'bin/main.ml': 174, 'bin/spawn_plan.ml': 11},
    r'Unix\.WEXITED\b': {'bin/dce.ml': 1, 'bin/main.ml': 13},
    r'Unix\.WSIGNALED\b': {'bin/main.ml': 2},
    r'Unix\.WSTOPPED\b': {'bin/main.ml': 2},
    r'Unix\.WNOHANG\b': {'bin/main.ml': 3},
    r'Unix\.Unix_error\b': {'bin/dce.ml': 3, 'bin/main.ml': 9},
    r'Unix\.EINTR\b': {'bin/dce.ml': 3},
    r'Unix\.ECHILD\b': {'bin/main.ml': 3},
    r'Unix\.EEXIST\b': {'bin/main.ml': 2},
    r'Unix\.O_RDONLY\b': {'bin/dce.ml': 7},
    r'Unix\.O_WRONLY\b': {'bin/spawn_plan.ml': 1},
    r'Unix\.O_CREAT\b': {'bin/spawn_plan.ml': 1},
    r'Unix\.O_APPEND\b': {'bin/spawn_plan.ml': 1},
    r'Unix\.O_CLOEXEC\b': {'bin/spawn_plan.ml': 1},
    r'Unix\.SEEK_SET\b': {'bin/dce.ml': 7},
    r'Unix\.st_size\b': {'bin/dce.ml': 3, 'bin/main.ml': 3},
    r'Unix\.st_mtime\b': {'bin/main.ml': 2},
    r'Unix\.st_ino\b': {'bin/main.ml': 2},
    r'Unix\.st_dev\b': {'bin/main.ml': 2},
    r'Unix\.ITIMER_PROF\b': {'bin/dce.ml': 2, 'bin/main.ml': 2},
    r'Unix\.it_interval\b': {'bin/dce.ml': 2, 'bin/main.ml': 2},
    r'Unix\.it_value\b': {'bin/dce.ml': 2, 'bin/main.ml': 2},
    r'Unix\.nice\b': {'bin/main.ml': 1},
    r'Unix\.environment\b': {'bin/spawn_plan.ml': 1},
    r'Unix\.write_substring\b': {'bin/spawn_plan.ml': 1},
    r'Unix\.file_descr\b': {'bin/main.ml': 1},
    r'Unix\.process_status\b': {'bin/main.ml': 1},
    r'Unix\.cmi\b': {'bin/main.ml': 1},
    r'sa_fd_close\b': {'bin/main.ml': 3},
    r'sa_fd_of_chan\b': {'bin/main.ml': 1},
    r'sa_fd_read\b': {'bin/main.ml': 5},
    r'sa_fd_write\b': {'bin/main.ml': 2},
    r'sa_fs_chown\b': {'bin/main.ml': 2},
    r'sa_fs_chroot\b': {'bin/main.ml': 2},
    r'sa_fs_create_dir_mode\b': {'bin/main.ml': 2},
    r'sa_fs_dir_entries_entry\b': {'bin/main.ml': 2},
    r'sa_fs_dir_entries_len\b': {'bin/main.ml': 2},
    r'sa_fs_fchown\b': {'bin/main.ml': 2},
    r'sa_fs_file_open\b': {'bin/main.ml': 1},
    r'sa_fs_file_read\b': {'bin/main.ml': 1},
    r'sa_fs_file_sync\b': {'bin/main.ml': 2},
    r'sa_fs_file_truncate\b': {'bin/main.ml': 2},
    r'sa_fs_hard_link\b': {'bin/main.ml': 2},
    r'sa_fs_mkfifo\b': {'bin/main.ml': 3},
    r'sa_fs_remove_dir\b': {'bin/main.ml': 2},
    r'sa_fs_rename\b': {'bin/main.ml': 2},
    r'sa_fs_set_times_ms\b': {'bin/main.ml': 2},
    r'sa_fs_symlink\b': {'bin/main.ml': 2},
    r'sa_fstat\b': {'bin/main.ml': 3},
    r'sa_stat\b': {'bin/main.ml': 3},
    r'sa_unix\b': {'bin/main.ml': 1},
    r'sa_unix_execve\b': {'bin/main.ml': 3},
    r'sa_unix_fork\b': {'bin/main.ml': 3},
    r'sa_unix_getpgid\b': {'bin/main.ml': 2},
    r'sa_unix_getsid\b': {'bin/main.ml': 2},
    r'sa_unix_kill\b': {'bin/main.ml': 2},
    r'sa_unix_lockf\b': {'bin/main.ml': 2},
    r'sa_unix_setpgid\b': {'bin/main.ml': 2},
    r'sa_unix_setsid\b': {'bin/main.ml': 2},
    r'sa_unix_spawn\b': {'bin/spawn_plan.ml': 1},
    r'sa_unix_waitpid\b': {'bin/main.ml': 2},
}
ZERO = [
    r"Unix\.tcgetattr\b",
    r"Unix\.tcsetattr\b",
    r"Unix\.tcdrain\b",
    r"Unix\.tcflush\b",
    r"Unix\.tcsendbreak\b",
    r"Unix\.getgroups\b",
    r"Unix\.setuid\b",
    r"Unix\.setgid\b",
    r"Unix\.seteuid\b",
    r"Unix\.setegid\b",
    r"Unix\.umask\b",
    r"Unix\.chroot\b",
    r"Unix\.fchdir\b",
    r"Unix\.getaddrinfo\b",
    r"Unix\.getnameinfo\b",
    r"Unix\.socketpair\b",
    r"Unix\.sendmsg\b",
    r"Unix\.recvmsg\b",
    r"Unix\.getprotobyname\b",
    r"Unix\.getservbyname\b",
    r"Unix\.inet_addr_of_string\b",
    r"Unix\.string_of_inet_addr\b",
    r"Unix\.set_nonblock\b",
    r"Unix\.clear_nonblock\b",
    r"Unix\.set_close_on_exec\b",
    r"Unix\.clear_close_on_exec\b",
    r"Unix\.fdatasync\b",
]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
texts = {p: read_text(p) for p in bin_ml}
for pattern, expected in EXACT.items():
    hits = {p: len(re.findall(pattern, texts[p])) for p in bin_ml}
    hits = {p: n for p, n in hits.items() if n}
    check("%s counts exactly as censused" % pattern,
          hits == expected, str(hits))
zero_hits = collections.Counter()
for pattern in ZERO:
    for p in bin_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + pattern] += n
check("no terminal/credential/address-info spellings in bin",
      not zero_hits, str(dict(zero_hits)))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_unix_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_unix_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
