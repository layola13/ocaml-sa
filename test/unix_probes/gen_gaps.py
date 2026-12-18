#!/usr/bin/env python3
# Probes for the Unix gaps line (2026-12-18, backend 32c649e).
#
# gen.py said grep found no exec-in-place exit. That grep was wrong:
# sa_std_process_exec_command_ext is a real execve in the ASM emitter
# (the interpreter fakes it as spawn+wait, which may be why it did not
# register), and sa_pty_* plus the process-group signal exits were
# never probed at all. These probes settle what the frontend can
# build on today, so the note to bear asks only for what is truly
# missing.
#
#   exec1  exec_command_ext success: PATH search, arg0, environment
#          (original environ or set_var's table?), SIGPIPE disposition
#          after exec, setsid flag. One process, one exec, so each
#          case is its own program and the execed sh reports.
#   exec2  setsid=1: sid/pgid of the execed program.
#   exec3  failure: missing program, non-executable, directory,
#          script without #! (ENOEXEC or sh fallback?), bad
#          interpreter. Prints the return and sa_last_errno.
#   pty    sa_pty_spawn: is the handle the master fd (does sa_fd_read
#          work on it, does epoll take it), pid, winsize/resize,
#          controlling tty and session in the child, environment,
#          exit status, cloexec on the master.
#   pgrp   spawn with process_group=0, then
#          send_process_group_signal: does the whole group die?
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import Prog

FD = [
 "@extern sa_fd_read(fd: i32, &buf: ptr, cap: i64) -> i64",
 "@extern sa_fd_write(fd: i32, &buf: ptr, len: i64) -> i64",
 "@extern sa_fd_close(fd: i32) -> i64",
 "@extern sa_last_errno() -> i64",
 "@extern sa_std_fd_dup_raw(fd: i32, &out_handle: ptr) -> i64",
]
EXEC = "@extern sa_std_process_exec_command_ext(&argv: ptr, argv_len: u64, &cwd: ptr, cwd_len: u64, has_cwd: u32, &arg0: ptr, arg0_len: u64, has_arg0: u32, process_group: i32, has_process_group: u32, setsid: u32, uid: u32, has_uid: u32, gid: u32, has_gid: u32, &groups: ptr, groups_len: u64, has_groups: u32, &chroot: ptr, chroot_len: u64, has_chroot: u32) -> i64"
PROC = [
 "@extern sa_std_process_spawn_command_ext(&argv: ptr, argv_len: u64, &cwd: ptr, cwd_len: u64, has_cwd: u32, &arg0: ptr, arg0_len: u64, has_arg0: u32, process_group: i32, has_process_group: u32, setsid: u32, &out_handle: ptr) -> i64",
 "@extern sa_std_process_wait_raw(handle: u64, &out_raw: ptr) -> i64",
 "@extern sa_std_process_child_id(handle: u64, &out_pid: ptr) -> i64",
 "@extern sa_std_process_send_process_group_signal(handle: u64, signal: i32) -> i64",
 "@extern sa_std_process_send_signal(handle: u64, signal: i32) -> i64",
 "@extern sa_std_process_id() -> i64",
 "@extern sa_time_sleep_ms(ms: u64) -> i64",
 "@extern sa_env_set_var(&name: ptr, nlen: u64, &val: ptr, vlen: u64) -> i64",
]
PTY = [
 "@extern sa_pty_spawn(&file: ptr, file_len: u64, &argv: ptr, argv_len: u64, cols: u16, rows: u16, &out_handle: ptr) -> i64",
 "@extern sa_pty_read(handle: u64, &buf: ptr, cap: u64, &out_read: ptr) -> i64",
 "@extern sa_pty_write(handle: u64, &buf: ptr, len: u64, &out_written: ptr) -> i64",
 "@extern sa_pty_poll(handle: u64, timeout_ms: i32, &out_events: ptr) -> i64",
 "@extern sa_pty_resize(handle: u64, cols: u16, rows: u16) -> i64",
 "@extern sa_pty_winsize(handle: u64, &out_cols: ptr, &out_rows: ptr) -> i64",
 "@extern sa_pty_pid(handle: u64, &out_pid: ptr) -> i64",
 "@extern sa_pty_kill(handle: u64, sig: u32) -> i64",
 "@extern sa_pty_try_wait(handle: u64, &out_done: ptr, &out_status: ptr) -> i64",
 "@extern sa_pty_close(handle: u64) -> i64",
 "@extern sa_std_fs_open_options(&path: ptr, path_len: u64, flags: u32, create_mode: u32, custom_flags: u32, &out_handle: ptr) -> i64",
 "@extern sa_term_epoll_create(flags: u32, &out_handle: ptr) -> i64",
 "@extern sa_term_epoll_ctl(epoll: u64, op: u32, target: u64, events: u32, data: u64) -> i64",
 "@extern sa_term_epoll_wait(epoll: u64, &events: ptr, max_events: u64, timeout_ms: i32, &out_count: ptr) -> i64",
]

def argv(p, args, base="av"):
    for i, a in enumerate(args):
        nm, n = p.C(a)
        p.w(f"q = add {base}, {i*16}", f"store q+0, &{nm} as i64", f"store q+8, {n} as i64")
    return len(args)

def exec_call(p, k, arg0=None, setsid=0, pgid=None):
    if arg0:
        nm, n = p.C(arg0); a = f"&{nm}, {n}, 1"
    else:
        a = "&av, 0, 0"
    g = f"{pgid}, 1" if pgid is not None else "0, 0"
    return (f"@sa_std_process_exec_command_ext(&av, {k}, &av, 0, 0, {a}, {g}, {setsid},"
            " 0, 0, 0, 0, &av, 0, 0, &av, 0, 0)")

# exec1: set_var first, then exec a PATH-searched sh that reports
# everything. SIGPIPE: kill -PIPE self; ignored disposition survives
# exec and prints alive, SIG_DFL kills the shell.
p = Prog("exec1", FD + [EXEC] + PROC)
p.w("av = stack_alloc 4096", "buf = stack_alloc 4096")
nm, n = p.C("KOMODO_SETVAR"); vm, vn = p.C("via-set-var")
p.w(f"r = call @sa_env_set_var(&{nm}, {n}, &{vm}, {vn})")
p.w("me = call @sa_std_process_id()"); p.kvn("pid before exec", "me")
script = ("echo execed pid=$$ arg0=$0 inh=$KOMODO_INH setvar=$KOMODO_SETVAR; "
          "kill -PIPE $$; echo sigpipe-ignored-alive; exit 7")
k = argv(p, ["sh", "-c", script])
p.w(f"r = call {exec_call(p, k, arg0='my-arg0')}")
p.kv("exec returned (failure)", "r"); p.errno(); p.nl()
p.render(os.path.join(os.path.dirname(os.path.abspath(__file__)), "exec1.sa"))

p = Prog("exec2", FD + [EXEC] + PROC)
p.w("av = stack_alloc 4096")
p.w("me = call @sa_std_process_id()"); p.kvn("pid before exec", "me")
script = "echo sid=$(ps -o sid= -p $$) pgid=$(ps -o pgid= -p $$) pid=$$ tty=$(tty)"
k = argv(p, ["/bin/sh", "-c", script])
p.w(f"r = call {exec_call(p, k, setsid=1)}")
p.kv("exec setsid returned", "r"); p.errno(); p.nl()
p.render(os.path.join(os.path.dirname(os.path.abspath(__file__)), "exec2.sa"))

p = Prog("exec3", FD + [EXEC] + PROC)
p.w("av = stack_alloc 4096")
for label, prog in [("missing abs", "/nosuch/x"), ("missing PATH", "nosuch-prog-xyz"),
                    ("non-exec file", "./plain"), ("directory", "./adir"),
                    ("script no shebang", "./s.sh"), ("bad interpreter", "./bad.sh")]:
    k = argv(p, [prog])
    p.w(f"r = call {exec_call(p, k)}")
    p.pr(label + " "); p.kv("ret", "r"); p.errno(); p.nl()
p.render(os.path.join(os.path.dirname(os.path.abspath(__file__)), "exec3.sa"))

# pty: spawn sh that reports its tty/session/env and echoes stdin.
p = Prog("pty", FD + PROC + PTY)
p.w("av = stack_alloc 4096", "buf = stack_alloc 8192",
    "o1 = stack_alloc 64", "o2 = stack_alloc 64", "o3 = stack_alloc 64")
nm, n = p.C("KOMODO_SETVAR"); vm, vn = p.C("via-set-var")
p.w(f"r = call @sa_env_set_var(&{nm}, {n}, &{vm}, {vn})")
om, on = p.C("plain")
p.w(f"r = call @sa_std_fs_open_options(&{om}, {on}, 1, 0, 0, &o2)", "c = load o2+0 as i64")
p.kv("open plain before pty", "r"); p.kvn("fd", "c")
script = ("echo pty pid=$$ sid=$(ps -o sid= -p $$) pgid=$(ps -o pgid= -p $$) "
          "tty=$(tty) inh=$KOMODO_INH setvar=$KOMODO_SETVAR; "
          "stty size; ls /proc/$$/fd | tr '\\n' ' '; echo; "
          "read line; echo got:$line; exit 5")
k = argv(p, ["/bin/sh", "-c", script])
fm, fn = p.C("/bin/sh")
p.w(f"r = call @sa_pty_spawn(&{fm}, {fn}, &av, {k}, 111, 33, &o1)", "h = load o1+0 as i64")
p.kv("pty_spawn", "r"); p.kvn("handle", "h")
p.w("r = call @sa_pty_pid(h, &o2)", "c = load o2+0 as i64")
p.kv("pty_pid ret", "r"); p.kvn("pid", "c")
p.w("r = call @sa_pty_winsize(h, &o2, &o3)", "c = load o2+0 as i64", "d = load o3+0 as i64")
p.kv("winsize ret", "r"); p.kv("cols", "c"); p.kvn("rows", "d")
# is the handle a real fd? epoll ctl on it, and a dup of it
p.w("r = call @sa_term_epoll_create(0, &o2)", "ep = load o2+0 as i64")
p.w("r = call @sa_term_epoll_ctl(ep, 1, h, 1, 42)")
p.kv("epoll_ctl(handle) (0=real fd)", "r"); p.errno(); p.nl()
p.w("r = call @sa_std_fd_dup_raw(h, &o2)", "c = load o2+0 as i64")
p.kv("dup_raw(handle)", "r"); p.kvn("dup fd", "c")
p.w("r = call @sa_time_sleep_ms(300)")
p.w("r = call @sa_fd_read(h, &buf, 4000)")
p.kv("sa_fd_read(handle) (EBADF=handle not fd)", "r"); p.errno(); p.nl()
p.w("r = call @sa_pty_poll(h, 1000, &o2)", "c = load o2+0 as i64")
p.kv("pty_poll", "r"); p.kvn("events", "c")
p.w("r = call @sa_pty_read(h, &buf, 4000, &o2)", "n = load o2+0 as i64")
p.kv("pty_read", "r"); p.kvn("nread", "n")
p.pr("--- pty output via fd_read:\n")
p.w("ok = sgt n, 0")
p.w("br ok -> L_PO, L_PN")
p.w("L_PO:")
p.w("call @sa_print_bytes(&buf, n)")
p.w("L_PN:")
p.pr("\n--- end\n")
p.w("r = call @sa_pty_resize(h, 90, 20)"); p.kvn("resize", "r")
p.w("r = call @sa_pty_winsize(h, &o2, &o3)", "c = load o2+0 as u16", "d = load o3+0 as u16")
p.kv("winsize after(u16)", "r"); p.kv("cols", "c"); p.kvn("rows", "d")
wm, wn = p.C("hello-pty\n")
p.w(f"r = call @sa_pty_write(h, &{wm}, {wn}, &o2)", "c = load o2+0 as i64"); p.kv("pty_write", "r"); p.kvn("written", "c")
p.w("r = call @sa_time_sleep_ms(300)")
p.w("r = call @sa_pty_read(h, &buf, 4000, &o2)", "n = load o2+0 as i64")
p.kv("pty_read 2", "r"); p.kvn("nread", "n")
p.w("ok = sgt n, 0", "br ok -> L_QO, L_QN")
p.w("L_QO:")
p.w("call @sa_print_bytes(&buf, n)")
p.w("L_QN:")
p.w("r = call @sa_time_sleep_ms(200)")
p.w("r = call @sa_pty_try_wait(h, &o2, &o3)", "c = load o2+0 as i64", "d = load o3+0 as i64")
p.kv("try_wait", "r"); p.kv("done", "c"); p.kvn("status", "d")
p.w("r = call @sa_pty_read(h, &buf, 4000, &o2)", "n = load o2+0 as i64")
p.kv("pty_read after exit (EIO folded to 0?)", "r"); p.kvn("nread", "n")
p.render(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pty.sa"))

# pgrp: child in its own group spawns a sleeper grandchild; group
# TERM should take both. The grandchild writes its pid to a file.
p = Prog("pgrp", FD + PROC)
p.w("av = stack_alloc 4096", "o1 = stack_alloc 64", "o2 = stack_alloc 64", "o3 = stack_alloc 64")
script = "sleep 30 & echo $! > gc.pid; echo child=$$ pgid=$(ps -o pgid= -p $$); wait"
k = argv(p, ["/bin/sh", "-c", script])
p.w(f"r = call @sa_std_process_spawn_command_ext(&av, {k}, &av, 0, 0, &av, 0, 0, 0, 1, 0, &o1)",
    "h = load o1+0 as i64")
p.kv("spawn pgid=0(has)", "r"); p.errno(); p.nl()
p.w("r = call @sa_time_sleep_ms(300)")
p.w("r = call @sa_std_process_send_process_group_signal(h, 15)")
p.kv("group TERM", "r"); p.errno(); p.nl()
p.w("r = call @sa_std_process_wait_raw(h, &o3)", "raw = load o3+0 as i32")
p.kv("wait_raw", "r"); p.kvn("raw", "raw")
p.render(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pgrp.sa"))
