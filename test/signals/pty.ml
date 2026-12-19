(* ococ's pty stubs, driven the way lib/pty.ml drives them:
   nonblocking master, select, read and write as a file_descr,
   resize by descriptor, waitpid, kill, close. The externals are
   ococ's own declarations, copied exactly. *)

external spawn_native :
  string array -> string array -> string -> int -> int -> int * Unix.file_descr
  = "ocaml_pty_spawn"

external resize_native : Unix.file_descr -> int -> int -> unit
  = "ocaml_pty_resize"

external term_restore_install : string -> unit
  = "ocaml_term_restore_install"

external term_restore_set_active : bool -> unit
  = "ocaml_term_restore_set_active"
external unsetenv : string -> unit = "ocaml_unsetenv"

let fails = ref 0

let check name ok =
  Printf.printf "%s %s\n%!" (if ok then "ok  " else "FAIL") name;
  if not ok then incr fails

let contains s sub =
  let n = String.length s and m = String.length sub in
  let rec go i = i + m <= n && (String.sub s i m = sub || go (i + 1)) in
  m = 0 || go 0

(* Drain the master until the needle shows up or time runs out,
   through select and read, which is the engine's own loop. *)
let drain_until fd needle =
  let buf = Bytes.create 65536 in
  let acc = ref "" in
  let deadline = Unix.gettimeofday () +. 5.0 in
  while (not (contains !acc needle)) && Unix.gettimeofday () < deadline do
    let r, _, _ = Unix.select [ fd ] [] [] 0.5 in
    if r <> [] then
      match Unix.read fd buf 0 (Bytes.length buf) with
      | 0 -> Unix.sleepf 0.05
      | n -> acc := !acc ^ Bytes.sub_string buf 0 n
      | exception Unix.Unix_error (Unix.EIO, _, _) -> Unix.sleepf 0.05
      | exception Unix.Unix_error (Unix.EAGAIN, _, _) -> ()
  done;
  !acc

let () =
  let work = Sys.argv.(1) in
  let home_cwd = Sys.getcwd () in
  let env =
    [| "TERM=xterm-256color"; "OPENCODE_TERMINAL=1"; "KOMODO_PTY=alive";
       "PATH=/usr/bin:/bin" |]
  in
  let script =
    "echo tty=$(tty) term=$TERM mark=$KOMODO_PTY cwd=$(pwd); stty size; \
     read line; echo got:$line; stty size; exit 5"
  in
  let pid, master =
    spawn_native [| "/bin/sh"; "-c"; script |] env work 111 33
  in
  check "pid positive" (pid > 0);
  check "master is not a standard descriptor" (master <> Unix.stdin && master <> Unix.stdout && master <> Unix.stderr);
  check "master isatty" (Unix.isatty master);
  Unix.set_nonblock master;
  Unix.set_close_on_exec master;
  let out = drain_until master "33 111" in
  Printf.printf "child said: %s\n%!" (String.trim out);
  check "controlling terminal" (contains out "tty=/dev/pts/");
  check "environment exact" (contains out "term=xterm-256color"
                              && contains out "mark=alive");
  check "cwd" (contains out ("cwd=" ^ work));
  (* The cwd is the child's business now (sa_pty_spawn_cwd): the
     parent must not have moved, on success or on failure. *)
  check "parent cwd unmoved" (Sys.getcwd () = home_cwd);
  check "winsize 33 111" (contains out "33 111");
  resize_native master 90 20;
  let msg = Bytes.of_string "hello-pty\n" in
  ignore (Unix.write master msg 0 (Bytes.length msg));
  let out = drain_until master "20 90" in
  check "echo and read" (contains out "got:hello-pty");
  check "resize seen by child" (contains out "20 90");
  let rec reap () =
    match Unix.waitpid [ Unix.WNOHANG ] pid with
    | 0, _ -> Unix.sleepf 0.05; reap ()
    | p, Unix.WEXITED c -> (p, c)
    | _, _ -> (-1, -1)
  in
  let p, c = reap () in
  check "waitpid exit 5" (p = pid && c = 5);
  (* A missing program and a missing cwd are 127 children with a
     live master, the C stub's shape, not exceptions. *)
  let pid2, m2 = spawn_native [| "nosuch-program-xyz" |] env "" 80 24 in
  let _, st = Unix.waitpid [] pid2 in
  check "missing program exits 127" (st = Unix.WEXITED 127);
  let pid3, m3 =
    spawn_native [| "/bin/sh"; "-c"; "echo never" |] env "/nosuch/dir" 80 24
  in
  let _, st = Unix.waitpid [] pid3 in
  check "missing cwd exits 127" (st = Unix.WEXITED 127);
  check "parent cwd unmoved after bad cwd" (Sys.getcwd () = home_cwd);
  (* Kill a terminal's child by pid, then reap it. *)
  let pid4, m4 =
    spawn_native [| "/bin/sh"; "-c"; "echo up; sleep 30" |] env "" 80 24
  in
  Unix.set_nonblock m4;
  ignore (drain_until m4 "up");
  Unix.kill pid4 Sys.sighup;
  let t0 = Unix.gettimeofday () in
  let _, st = Unix.waitpid [] pid4 in
  Printf.printf "killed status %s in %.1fs\n%!"
    (match st with Unix.WEXITED c -> "exited " ^ string_of_int c
                 | Unix.WSIGNALED n -> "signaled " ^ string_of_int n
                 | Unix.WSTOPPED n -> "stopped " ^ string_of_int n)
    (Unix.gettimeofday () -. t0);
  check "kill by pid ends the child" (Unix.gettimeofday () -. t0 < 5.0);
  (* Closes come last, because the shim finds masters by scanning
     /proc and a reused descriptor number would hide the next
     terminal from it. The real exit is a handle lookup and has no
     such problem; this is the shim's limit, not the frontend's. *)
  Unix.close master;
  Unix.close m2;
  Unix.close m3;
  Unix.close m4;
  check "closed master refuses resize"
    (match resize_native master 80 24 with
     | () -> false
     | exception Unix.Unix_error _ -> true);
  (* ococ 0.1.48's terminal-restore stubs. With the term_restore
     exit capability on (bear a9b027e backend) install and
     set_active answer unit; with it off they refuse by name
     rather than faking an installed handler. Either way the
     process must not die and set_active false leaves it
     disarmed. *)
  let restore_outcome =
    match term_restore_install "\027[?25h\027[0m" with
    | () ->
        term_restore_set_active true;
        term_restore_set_active false;
        "installed"
    | exception Failure msg -> msg
  in
  check "term_restore installs or refuses by name"
    (restore_outcome = "installed"
     || contains restore_outcome "term_restore");
  (* ococ 0.1.42's third stub: unsetenv(3), result ignored. A
     removal has to move Sys.getenv, Unix.getenv, the environment
     list and what a child actually inherits, and the names glibc
     refuses stay quiet. *)
  Unix.putenv "KOMODO_UNSET" "v1";
  check "putenv visible" (Sys.getenv_opt "KOMODO_UNSET" = Some "v1");
  unsetenv "KOMODO_UNSET";
  check "unset clears Sys" (Sys.getenv_opt "KOMODO_UNSET" = None);
  check "unset clears Unix"
    ((try Some (Unix.getenv "KOMODO_UNSET") with Not_found -> None) = None);
  check "unset leaves the list"
    (not (Array.exists
            (fun e -> String.length e >= 12
                      && String.sub e 0 12 = "KOMODO_UNSET")
            (Unix.environment ())));
  unsetenv "KOMODO_UNSET";
  unsetenv "";
  unsetenv "A=B";
  unsetenv "KOMODO_NEVER_SET_XYZ";
  check "refused names stay quiet" true;
  Unix.putenv "KOMODO_UNSET" "";
  check "empty is set, not unset" (Sys.getenv_opt "KOMODO_UNSET" = Some "");
  unsetenv "KOMODO_UNSET";
  let ic = Unix.open_process_in "echo child=[$KOMODO_UNSET]" in
  let line = input_line ic in
  ignore (Unix.close_process_in ic);
  check "child inherits the removal" (line = "child=[]");
  if !fails = 0 then print_endline "PTY OK" else exit 1
