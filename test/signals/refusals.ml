(* Built without any capability: the old behaviour has to be exactly
   what it was, and everything that needs a missing exit has to say
   so by name instead of dying on the backend's exit-99 stub. *)

external spawn_native :
  string array -> string array -> string -> int -> int -> int * Unix.file_descr
  = "ocaml_pty_spawn"

let fails = ref 0

let check name ok =
  Printf.printf "%s %s\n%!" (if ok then "ok  " else "FAIL") name;
  if not ok then incr fails

let refuses name needle f =
  match f () with
  | () -> check (name ^ " refuses") false
  | exception Failure m ->
      Printf.printf "     %s\n%!" m;
      let n = String.length m and k = String.length needle in
      let rec go i = i + k <= n && (String.sub m i k = needle || go (i + 1)) in
      check (name ^ " refuses by name") (go 0)

let () =
  (* What worked before still works. *)
  Sys.set_signal Sys.sigpipe Sys.Signal_ignore;
  check "SIGPIPE ignore recorded"
    (Sys.signal Sys.sigpipe Sys.Signal_ignore = Sys.Signal_ignore);
  (* Whether a closed pipe raises EPIPE or kills the process is the
     backend's startup disposition, fixed in 32c649e and not in the
     4f3e917 this tree's compile.sh still points at, so it is not
     checked here. With the signal exits on, the ignore above
     reaches the kernel and EPIPE stops depending on startup. *)
  let a, _, _ = Unix.select [] [] [] 0.05 in
  check "bare select timeout" (a = []);
  Unix.sleepf 0.05;
  print_endline "sleep fine";
  (* And what needs an exit says which one. *)
  refuses "handler" "sa_signal_watch" (fun () ->
      Sys.set_signal 28 (Sys.Signal_handle (fun _ -> ())));
  refuses "alarm" "sa_alarm" (fun () -> ignore (Unix.alarm 1));
  refuses "sigprocmask" "sigprocmask" (fun () ->
      ignore (Unix.sigprocmask Unix.SIG_BLOCK [ Sys.sigalrm ]));
  refuses "tcflush" "sa_ioctl" (fun () -> Unix.tcflush Unix.stdin Unix.TCIFLUSH);
  refuses "pty spawn" "sa_pty_master_fd" (fun () ->
      ignore (spawn_native [| "/bin/sh" |] [||] "" 80 24));
  refuses "catch_break" "sa_signal_watch" (fun () -> Sys.catch_break true);
  if !fails = 0 then print_endline "REFUSALS OK" else exit 1
