#!/usr/bin/env python3
"""The spawn transform in its disabled state, held to both halves.

One half is the recognizer: rule v2 in bin/spawn_plan.ml has to hit
the checklist's whitelist shapes with the right plan behind them --
stdio encodings, flags with bits 16 and 2 always set, the close
table in order, guards where static proof cannot go -- and it has
to refuse every shape the rulings refuse, by the name the census
reports. A recognizer that hit nothing would pass a refusal-only
test, and one that hit everything would pass a hit-only test, so
the cases come in pairs wherever a rule has two sides: the empty
environment that hits beside the empty argv that does not, the
chdir after stderr lands beside the one before it, the close a
guard can cover beside the dup2 no cfg can express.

The other half is that disabled means disabled. The SA with the
census on has to be the SA with it off, byte for byte, no
sa_unix_spawn extern may appear in it, and a program built from the
shapes above has to run exactly as stock runs it -- the hit-shaped
exec, the silent 127 that stays silent, the child that keeps
running OCaml. F01-F12's transformed side waits for bear's pin
(G4); what can be proven before the backend exit exists is that
the original behavior is untouched, and that is what this proves.
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work_spawn")
passed, failed = 0, []
# 2 census + 35 CASES + 9 plan + cfg-size + sa-identical +
# no-spawn-extern + runtime build/match: a dropped check must
# fail the total, not silently shrink the disabled claim.
EXPECTED_TOTAL = 51


def check(name, ok, detail=""):
    global passed
    if ok:
        passed += 1
        print("ok   %s %s" % (name, detail))
    else:
        failed.append(name)
        print("FAIL %s %s" % (name, detail))


def run(cmd, env=None, cwd=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(cmd, capture_output=True, text=True, env=e, cwd=cwd)


# Each case is a function holding one fork site (two for the double
# fork, where the outer site is the one under test). The expected
# reasons are exact, not "contains": a recognizer that started
# adding a spurious reason to a shape would change the census
# distribution muse reads, and the test should say so.
CASES = [
    ("pure_execv", """
let f prog =
  match Unix.fork () with
  | 0 -> (try Unix.execv prog [| prog |] with _ -> prerr_endline "no"); Unix._exit 127
  | pid -> pid
""", []),
    ("dup2_close_chdir_execve", """
let f r w prog args env cwd =
  match Unix.fork () with
  | 0 ->
      (try
         Unix.dup2 r Unix.stdin;
         Unix.dup2 w Unix.stdout;
         Unix.dup2 w Unix.stderr;
         List.iter Unix.close [ r; w ];
         Unix.chdir cwd;
         Unix.execve prog (Array.of_list (prog :: args)) env
       with _ -> prerr_endline "cannot execute");
      Unix._exit 127
  | pid -> pid
""", []),
    ("devnull_and_closed", """
let f prog =
  match Unix.fork () with
  | 0 ->
      (try
         let d = Unix.openfile "/dev/null" [ Unix.O_CLOEXEC; Unix.O_RDONLY ] 0 in
         Unix.dup2 d Unix.stdin;
         Unix.close Unix.stdout;
         Unix.close d;
         Unix.execv prog [| prog |]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", []),
    ("setsid", """
let f prog =
  match Unix.fork () with
  | 0 ->
      (try ignore (Unix.setsid ()); Unix.execv prog [| prog |]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", []),
    ("empty_env_argv0_alias", """
let f prog =
  match Unix.fork () with
  | 0 ->
      (try Unix.execve prog [| "alias"; "-c"; "true" |] [||]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", []),
    ("empty_cwd", """
let f prog =
  match Unix.fork () with
  | 0 ->
      (try Unix.chdir ""; Unix.execv prog [| prog |]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", []),
    ("swap_stdio", """
let f prog =
  match Unix.fork () with
  | 0 ->
      (try
         Unix.dup2 Unix.stderr Unix.stdout;
         Unix.dup2 Unix.stdout Unix.stderr;
         Unix.execv prog [| prog |]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", []),
    ("fork_exception_case", """
let f prog =
  match Unix.fork () with
  | 0 -> (try Unix.execv prog [| prog |] with _ -> prerr_endline "no"); Unix._exit 127
  | pid -> pid
  | exception _ -> -1
""", []),
    ("exit_in_handler", """
let f prog =
  match Unix.fork () with
  | 0 ->
      (try Unix.execv prog [| prog |]
       with _ -> prerr_endline "no"; Unix._exit 127)
  | pid -> pid
""", []),
    ("silent_127", """
let f w prog =
  match Unix.fork () with
  | 0 -> (try Unix.dup2 w Unix.stdout; Unix.execv prog [| prog |] with _ -> ()); Unix._exit 127
  | pid -> pid
""", ["silent-127"]),
    ("r1_p_form", """
let f prog =
  match Unix.fork () with
  | 0 -> (try Unix.execvp prog [| prog |] with _ -> prerr_endline "no"); Unix._exit 127
  | pid -> pid
""", ["r1-sh-fallback"]),
    ("r1_literal_p_form", """
let f () =
  match Unix.fork () with
  | 0 -> (try Unix.execvp "bash" [| "bash" |] with _ -> prerr_endline "no"); Unix._exit 127
  | pid -> pid
""", ["r1-sh-fallback"]),
    ("chdir_first", """
let f w prog cwd =
  match Unix.fork () with
  | 0 ->
      (try Unix.chdir cwd; Unix.dup2 w Unix.stderr; Unix.execv prog [| prog |]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["chdir-first"]),
    ("stdlib_exit", """
let f prog =
  match Unix.fork () with
  | 0 -> (try Unix.execv prog [| prog |] with _ -> prerr_endline "no"); exit 127
  | pid -> pid
""", ["exit-form"]),
    ("prerr_formatted", """
let f prog =
  match Unix.fork () with
  | 0 ->
      (try Unix.execv prog [| prog |]
       with _ -> prerr_endline (Printf.sprintf "cannot execute %s" prog));
      Unix._exit 127
  | pid -> pid
""", ["exit-form"]),
    ("child_write_handshake", """
let f w prog =
  match Unix.fork () with
  | 0 ->
      (try Unix.execv prog [| prog |]
       with _ -> ignore (Unix.write w (Bytes.of_string "e") 0 1));
      Unix._exit 127
  | pid -> pid
""", ["child-write"]),
    ("dup2_nonstd", """
let f src dst prog =
  match Unix.fork () with
  | 0 ->
      (try Unix.dup2 src dst; Unix.execv prog [| prog |]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["dup2-nonstd"]),
    ("dup2_cloexec", """
let f w prog =
  match Unix.fork () with
  | 0 ->
      (try Unix.dup2 ~cloexec:true w Unix.stdout; Unix.execv prog [| prog |]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["dup2-cloexec"]),
    ("close_before_dup2", """
let f w prog =
  match Unix.fork () with
  | 0 ->
      (try Unix.close w; Unix.dup2 w Unix.stdout; Unix.execv prog [| prog |]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["close-before-dup2"]),
    ("devnull_not_closed", """
let f prog =
  match Unix.fork () with
  | 0 ->
      (try
         let d = Unix.openfile "/dev/null" [ Unix.O_CLOEXEC; Unix.O_RDONLY ] 0 in
         Unix.dup2 d Unix.stdin;
         Unix.execv prog [| prog |]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["devnull-not-closed"]),
    ("chdir_ignored", """
let f prog cwd =
  match Unix.fork () with
  | 0 ->
      (try Unix.chdir cwd with _ -> ());
      (try Unix.execv prog [| prog |] with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["chdir-ignored"]),
    ("setsid_ignored", """
let f prog =
  match Unix.fork () with
  | 0 ->
      (try ignore (Unix.setsid ()) with _ -> ());
      (try Unix.execv prog [| prog |] with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["setsid-ignored"]),
    ("failure_unprotected", """
let f w prog =
  match Unix.fork () with
  | 0 ->
      Unix.dup2 w Unix.stdout;
      (try Unix.execv prog [| prog |] with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["failure-unprotected"]),
    ("handler_narrow", """
let f prog =
  match Unix.fork () with
  | 0 ->
      (try Unix.execv prog [| prog |]
       with Unix.Unix_error _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["handler-narrow"]),
    ("shared_state_environment", """
let f prog =
  match Unix.fork () with
  | 0 ->
      (try Unix.execve prog [| prog |] (Unix.environment ())
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["shared-state"]),
    ("shared_state_raising", """
let f argv =
  match Unix.fork () with
  | 0 ->
      (try Unix.execv (List.hd argv) (Array.of_list argv)
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["shared-state"]),
    ("putenv", """
let f prog v =
  match Unix.fork () with
  | 0 ->
      (try Unix.putenv "X" v; Unix.execv prog [| prog |]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["putenv"]),
    ("signal_statement", """
let f prog =
  match Unix.fork () with
  | 0 ->
      (try
         ignore (Unix.sigprocmask Unix.SIG_BLOCK [ Sys.sigusr1 ]);
         Unix.execv prog [| prog |]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["signal-statement"]),
    ("conditional", """
let f w prog flag =
  match Unix.fork () with
  | 0 ->
      (try
         if flag then Unix.dup2 w Unix.stdout;
         Unix.execv prog [| prog |]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["conditional-statement"]),
    ("empty_argv", """
let f prog =
  match Unix.fork () with
  | 0 -> (try Unix.execv prog [||] with _ -> prerr_endline "no"); Unix._exit 127
  | pid -> pid
""", ["nul-or-empty-literal"]),
    ("continues_ocaml", """
let f () =
  match Unix.fork () with
  | 0 -> print_endline "still here"; Unix._exit 0
  | pid -> pid
""", ["continues-ocaml"]),
    ("double_fork", """
let f () =
  match Unix.fork () with
  | 0 ->
      (match Unix.fork () with
       | 0 -> Unix._exit 0
       | _ -> ());
      Unix._exit 0
  | pid -> pid
""", ["continues-ocaml", "double-fork"]),
    ("fork_shape", """
let f () = let p = Unix.fork () in if p = 0 then Unix._exit 0 else p
""", ["fork-shape"]),
    ("duplicate_stdio", """
let f a b prog =
  match Unix.fork () with
  | 0 ->
      (try
         Unix.dup2 a Unix.stdout;
         Unix.dup2 b Unix.stdout;
         Unix.execv prog [| prog |]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["duplicate-stdio"]),
    ("child_openfile", """
let f prog path =
  match Unix.fork () with
  | 0 ->
      (try
         ignore (Unix.openfile path [ Unix.O_RDONLY ] 0);
         Unix.execv prog [| prog |]
       with _ -> prerr_endline "no");
      Unix._exit 127
  | pid -> pid
""", ["child-openfile"]),
]

RUNTIME = r'''
(* The disabled transform has to leave every one of these exactly as
   stock runs it, including the silence. *)
let wait pid =
  match Unix.waitpid [] pid with
  | _, Unix.WEXITED n -> n
  | _, Unix.WSIGNALED n -> 1000 + n
  | _, Unix.WSTOPPED n -> 2000 + n

let () =
  let r, w = Unix.pipe ~cloexec:true () in
  let pid =
    match Unix.fork () with
    | 0 ->
        (try
           Unix.dup2 w Unix.stdout;
           Unix.dup2 w Unix.stderr;
           List.iter Unix.close [ r; w ];
           Unix.execve "/bin/sh" [| "/bin/sh"; "-c"; "echo hit; echo err >&2" |]
             [| "PATH=/usr/bin:/bin" |]
         with _ -> prerr_endline "cannot execute");
        Unix._exit 127
    | pid -> pid
  in
  Unix.close w;
  let buf = Buffer.create 256 in
  let chunk = Bytes.create 256 in
  let rec drain () =
    match Unix.read r chunk 0 256 with
    | 0 -> ()
    | n -> Buffer.add_subbytes buf chunk 0 n; drain ()
  in
  drain ();
  Unix.close r;
  Printf.printf "captured=%S code=%d\n" (Buffer.contents buf) (wait pid);
  (* A silent 127 stays silent: bit 16 would add 27 bytes here, and
     nothing in this tree may add them yet. *)
  let pid =
    match Unix.fork () with
    | 0 ->
        (try Unix.execv "/nosuch/program" [| "/nosuch/program" |]
         with _ -> ());
        Unix._exit 127
    | pid -> pid
  in
  Printf.printf "silent=%d\n" (wait pid);
  let pid =
    match Unix.fork () with
    | 0 ->
        (try Unix.execv "/nosuch/program" [| "/nosuch/program" |]
         with _ -> prerr_endline "cannot execute");
        Unix._exit 127
    | pid -> pid
  in
  Printf.printf "prerr=%d\n" (wait pid);
  flush stdout;
  let pid =
    match Unix.fork () with
    | 0 -> print_endline "child still runs OCaml"; Unix._exit 3
    | pid -> pid
  in
  Printf.printf "continues=%d\n" (wait pid);
  let pid =
    match Unix.fork () with
    | 0 ->
        (try Unix.chdir "/nosuch/dir" with _ -> ());
        (try Unix.execv "/bin/sh" [| "/bin/sh"; "-c"; "exit 7" |]
         with _ -> prerr_endline "no");
        Unix._exit 127
    | pid -> pid
  in
  Printf.printf "chdir-ignored=%d\n" (wait pid)
'''


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    # One file, with each case in its own module so the functions do
    # not shadow one another, and the line each case starts on kept
    # beside it. A case's site is the first fork at or after its
    # start, which is what makes the double fork's outer site the
    # one under test.
    lines, starts = [], {}
    for name, code, _ in CASES:
        starts[name] = len(lines) + 1
        lines.append("module Case_%s = struct" % name)
        lines.extend(code.strip("\n").split("\n"))
        lines.append("end")
    src = os.path.join(WORK, "cases.ml")
    with open(src, "w") as f:
        f.write("\n".join(lines) + "\n")
    census = os.path.join(WORK, "census.jsonl")
    main_exe = os.path.join(HERE, "_build/default/bin/main.exe")
    r = run([main_exe, src, "-o", os.path.join(WORK, "cases.sa")],
            env={"OCAML_SA_SPAWN_CENSUS": census})
    check("cases-compile", r.returncode == 0, r.stderr[-400:])
    sites = [json.loads(l) for l in open(census)]
    sites = [s for s in sites if s["file"] == src]
    sites.sort(key=lambda s: s["line"])
    check("census-disabled", all(s["enabled"] is False for s in sites)
          and all(s["rule"] == 2 for s in sites),
          "%d sites" % len(sites))
    by_case = {}
    for name, _, _ in CASES:
        later = [s for s in sites if s["line"] >= starts[name]]
        by_case[name] = later[0] if later else None
    for name, _, want in CASES:
        s = by_case[name]
        check(name, s is not None and s["reasons"] == want
              and s["hit"] is (want == []),
              "reasons=%s" % (s["reasons"] if s else None))
    # The plans behind the hits, since a hit with the wrong cfg is
    # worse than a fallback: it would emit.
    p = by_case["dup2_close_chdir_execve"]["plan"]
    check("plan-stdio", p["stdio"] == ["from:r", "from:w", "from:w"], str(p["stdio"]))
    check("plan-close-order", p["close"] == ["r", "w"], str(p["close"]))
    check("plan-flags", p["flags"] == 16 | 2, str(p["flags"]))
    check("plan-guards", p["guards"].count("fd>=3") == 2
          and "cwd-no-nul" in p["guards"] and "env-no-nul" in p["guards"],
          str(p["guards"]))
    check("plan-cwd", p["cwd"] == "cwd" and p["pgid"] == 0)
    p = by_case["devnull_and_closed"]["plan"]
    check("plan-devnull-closed", p["stdio_codes"] == [-2, -3, -1]
          and p["close"] == [], str(p["stdio_codes"]))
    p = by_case["setsid"]["plan"]
    check("plan-setsid-flags", p["flags"] == 16 | 2 | 1 and p["setsid"] is True)
    p = by_case["empty_env_argv0_alias"]["plan"]
    check("plan-empty-env", p["exec"]["kind"] == "execve"
          and p["exec"]["env"] != "inherit", str(p["exec"]))
    p = by_case["r1_p_form"]["plan"]
    check("plan-p-flags", p["flags"] == 16 | 2 | 8,
          "the plan is built even where the site falls back")
    check("cfg-size", all(s["cfg_size"] == 64 for s in sites))
    # Disabled means the output does not move.
    r = run([main_exe, src, "-o", os.path.join(WORK, "cases-off.sa")])
    on = open(os.path.join(WORK, "cases.sa"), "rb").read()
    off = open(os.path.join(WORK, "cases-off.sa"), "rb").read()
    check("sa-identical", r.returncode == 0 and on == off,
          "%d bytes" % len(on))
    check("no-spawn-extern", b"sa_unix_spawn" not in on)
    # And the program still behaves as stock does.
    rt = os.path.join(WORK, "runtime.ml")
    with open(rt, "w") as f:
        f.write(RUNTIME)
    ref = run(["ocaml", "unix.cma", rt])
    r = run([os.path.join(HERE, "compile.sh"), rt, "-o", os.path.join(WORK, "runtime")])
    check("runtime-build", r.returncode == 0, (r.stdout + r.stderr)[-400:])
    if r.returncode == 0:
        got = run([os.path.join(WORK, "runtime")])
        check("runtime-matches-stock",
              got.stdout == ref.stdout and got.stderr == ref.stderr
              and got.returncode == ref.returncode,
              "stock=%r ours=%r stderr=%r/%r" % (ref.stdout, got.stdout,
                                                  ref.stderr, got.stderr))
    if passed + len(failed) != EXPECTED_TOTAL:
        failed.append("check-total-%d" % (passed + len(failed)))
    print("spawn-disabled: %d passed, %d failed%s"
          % (passed, len(failed), ("; " + ",".join(failed)) if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
