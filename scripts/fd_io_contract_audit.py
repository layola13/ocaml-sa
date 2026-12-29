#!/usr/bin/env python3
"""Audit: the fd read/write/close contract behind serve.

After accept (accept_stream audit) the REST loop
reads the request and writes the response on the
accepted descriptor, and every pipe, file and
channel in the program goes through the same three
exits. This audit pins that frontend half so a
host implementing the exits (sunny's JS host,
xiaohuoche's WASM host) knows the exact shapes:

- sa_fd_read / sa_fd_write / sa_fd_close take the
  BARE fd (i32), not the fd + 1000000 handle the
  net and fs families use. A host that offsets
  these three reads and closes the wrong
  descriptor. The one handle-shaped neighbour is
  dup: sa_std_fd_dup_raw takes the bare fd and
  answers a handle, and the wrapper subtracts
  1000000 back off;
- read/write bounce through per-thread scratch
  (the external call never sees a heap address),
  release the GIL across the blocking call, and
  capture sa_last_errno immediately after the
  exit returns, before reacquiring, so another
  thread cannot overwrite it. Failure answers
  -errno, success the byte count, partial counts
  included -- write is one write(2), never a
  loop. bounce_in clamps an over-reported count
  to what was asked and copies nothing on error
  or EOF, so a lying backend cannot overwrite
  the heap through a read;
- close does NOT release the GIL. It answers 0
  or -errno, and unix.ml raises Unix_error on a
  negative, so a host close that returns an
  error is loud -- but a host close that hangs
  (sunny's JS __fd_close after the sqlite fork
  ENOSYS, 106637) hangs the whole VM with the
  GIL held and no other thread can progress.
  Hosts must make close non-blocking and total:
  every fd the frontend can name answers, even
  if the answer is an error;
- seek is sa_std_fs_file_seek on the bare fd,
  status plus sa_last_errno, answering the pair
  (-1, errno) or (pos, 0), also without dropping
  the GIL;
- unix.ml read/write: range checked first, len 0
  answers 0 without an exit, signal_poll before
  the blocking call, EINTR (-4) polls again so
  the handler runs, then raises EINTR; any other
  negative raises that errno. close clears the
  cloexec record, closes a pty master's session
  handle as well as the dup, then raises on a
  negative raw_close;
- dup's stale-errno guard: the backend dup can
  leave an old errno behind, so unix.ml keeps
  only success and -24 (EMFILE) from u_dup_raw
  and reads every other failure as -9 (EBADF);
  dup with cloexec goes through fcntl 1030
  (F_DUPFD_CLOEXEC) so copy and flag are one act.

Pinned, 2026-12-29:
- the six extern declarations verbatim in
  bin/main.ml, each exactly once;
- ocaml_raw_read / ocaml_raw_write /
  ocaml_raw_close / ocaml_raw_seek / ocaml_u_dup
  body shapes above, bare fd throughout;
- ocaml_io_bounce_in clamp and empty-copy guard;
- primitive arities and the unix.ml externals;
- unix.ml read/write/close/lseek/dup shapes;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/fd_io_contract_audit.py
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
        "@extern sa_fd_read(fd: i32, &buf: ptr, cap: i64) -> i64",
        "@extern sa_fd_write(fd: i32, &buf: ptr, len: i64) -> i64",
        "@extern sa_fd_close(fd: i32) -> i64",
        "@extern sa_last_errno() -> i64",
        "@extern sa_std_fs_file_seek(file: u64, whence: u32, "
        "offset: i64, &out_pos: ptr) -> i64",
        "@extern sa_std_fd_dup_raw(fd: i32, &out_handle: ptr) -> i64"):
    check("extern declared once: " + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))


def body_of(name):
    m = re.search(r"@%s\(.*?(?=\n@|\Z)" % name, main_ml, re.S)
    return m.group(0) if m else ""


rd = body_of("ocaml_raw_read")
check("ocaml_raw_read body found", bool(rd))
check("read: bare fd, scratch, GIL released, errno before reacquire",
      "1000000" not in rd
      and "p = call @ocaml_io_scratch(n)" in rd
      and rd.find("thr_tok = call @ocaml_thr_release()")
      < rd.find("r = call @sa_fd_read(fd, &p, n)")
      < rd.find("thr_e = call @sa_last_errno()")
      < rd.find("call @ocaml_thr_acquire(thr_tok)"))
check("read: bounce_in home, failure answers -errno",
      "call @ocaml_io_bounce_in(d, p, r, n)" in rd
      and "r2 = sub 0, e" in rd)

wr = body_of("ocaml_raw_write")
check("ocaml_raw_write body found", bool(wr))
check("write: bare fd, bounce_out before GIL drop, errno captured",
      "1000000" not in wr
      and wr.find("p = call @ocaml_io_bounce_out(d, n)")
      < wr.find("thr_tok = call @ocaml_thr_release()")
      < wr.find("r = call @sa_fd_write(fd, &p, n)")
      < wr.find("thr_e = call @sa_last_errno()")
      < wr.find("call @ocaml_thr_acquire(thr_tok)"))
check("write: one exit call, partial count, failure -errno",
      wr.count("@sa_fd_write") == 1
      and "call @ocaml_io_scratch_done()" in wr
      and "r2 = sub 0, e" in wr)

cl = body_of("ocaml_raw_close")
check("ocaml_raw_close body found", bool(cl))
check("close: bare fd, GIL NOT released (host hang hangs the VM)",
      "1000000" not in cl
      and "r = call @sa_fd_close(fd)" in cl
      and "ocaml_thr_release" not in cl)
check("close: answers 0 or -errno",
      "e = call @sa_last_errno()" in cl
      and "r2 = sub 0, e" in cl
      and "return 0" in cl)

sk = body_of("ocaml_raw_seek")
check("ocaml_raw_seek body found", bool(sk))
check("seek: bare fd, no GIL drop, pair (-1, errno) or (pos, 0)",
      "1000000" not in sk
      and "ocaml_thr_release" not in sk
      and "st = call @sa_std_fs_file_seek(fd, whence, off, &out)"
      in sk
      and "t = call @ocaml_raw_tag(-1)" in sk
      and "pos = load out+0" in sk)

dp = body_of("ocaml_u_dup")
check("ocaml_u_dup body found", bool(dp))
check("dup: bare fd in, handle minus 1000000 out, errno 0 reads 9",
      "st = call @sa_std_fd_dup_raw(fd, &out)" in dp
      and "d = sub h, 1000000" in dp
      and "e = 9" in dp)

bi = body_of("ocaml_io_bounce_in")
check("bounce_in clamps over-report, copies nothing on error/EOF",
      "over = sgt c, n" in bi
      and "c = add n, 0" in bi
      and "z = sle c, 0" in bi)

for prim, arity in (("ocaml_sa_raw_read", 4),
                    ("ocaml_sa_raw_write", 4),
                    ("ocaml_sa_raw_seek", 3),
                    ("ocaml_sa_u_dup", 1)):
    check("primitive %s arity %d" % (prim, arity),
          '("%s", ary %d' % (prim, arity) in main_ml)
check("primitive ocaml_sa_raw_close is one-arg",
      '("ocaml_sa_raw_close", one' in main_ml)
for ext in ('external raw_read : int -> bytes -> int -> int -> int '
            '= "ocaml_sa_raw_read"',
            'external raw_write : int -> bytes -> int -> int -> int '
            '= "ocaml_sa_raw_write"',
            'external raw_close : int -> int = "ocaml_sa_raw_close"',
            'external raw_seek : int -> int -> int -> int * int '
            '= "ocaml_sa_raw_seek"',
            'external u_dup_raw : int -> int = "ocaml_sa_u_dup"'):
    check("unix.ml declares external once: " + ext.split("=")[0].strip(),
          unix_ml.count(ext) == 1)

check("u_dup keeps success and EMFILE, other failures read EBADF",
      "if d >= 0 || d = -24 then d else -9" in unix_ml)
check("read: len 0 no exit, poll before, EINTR polls then raises",
      'check_range "read" (Bytes.length buf) ofs len;' in unix_ml
      and 'if r = -4 then begin ignore (signal_poll ()); '
      'fail 4 "read" "" end' in unix_ml)
check("write: len 0 no exit, EINTR polls then raises, else errno",
      'check_range "write" (Bytes.length buf) ofs len;' in unix_ml
      and 'if r = -4 then begin ignore (signal_poll ()); '
      'fail 4 "write" "" end' in unix_ml
      and 'else if r < 0 then fail (-r) "write" "" else r' in unix_ml)
check("close: cloexec cleared, pty session closed, negative raises",
      "cloexec_set fd false;" in unix_ml
      and "ignore (pty_op 5 h 0 0)" in unix_ml
      and 'if r < 0 then fail (-r) "close" ""' in unix_ml)
check("lseek whence 0/1/2, errno raises",
      "SEEK_SET -> 0 | SEEK_CUR -> 1 | SEEK_END -> 2" in unix_ml
      and 'if errno <> 0 then fail errno "lseek" "";' in unix_ml)
check("dup cloexec via fcntl 1030, failure raises",
      "Some true -> u_fcntl fd 1030 0" in unix_ml
      and 'if d < 0 then fail (-d) "dup" "";' in unix_ml)

check("README scripts index lists this audit",
      "- scripts/fd_io_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/fd_io_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
