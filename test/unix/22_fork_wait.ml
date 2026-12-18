(* Fork and the pid-shaped waits behind it. The shapes are ococ's:
   children that keep running OCaml, named waits, a stop reported
   once, and the errors the cleanup paths match by name. Pids never
   print; whether they agree with each other does. *)

let show = function
  | Unix.WEXITED n -> "exited " ^ string_of_int n
  | Unix.WSIGNALED n ->
      "signaled "
      ^ (if n = Sys.sigterm then "term"
         else if n = Sys.sigkill then "kill"
         else if n = Sys.sigalrm then "alrm"
         else string_of_int n)
  | Unix.WSTOPPED n ->
      "stopped " ^ (if n = Sys.sigstop then "stop" else string_of_int n)

let err f =
  try f (); "no error"
  with Unix.Unix_error (e, fn, _) -> fn ^ ": " ^ Unix.error_message e

let () =
  (* A child that keeps running OCaml: allocation, a collector's
     worth of churn, and an exit code computed in the child. *)
  let before = Array.init 100 (fun i -> i * i) in
  (match Unix.fork () with
   | 0 ->
       let total = ref 0 in
       for i = 1 to 20000 do
         let a = Array.make 16 i in
         total := !total + a.(15) mod 7
       done;
       before.(0) <- 999;
       Unix._exit (if !total > 0 && before.(9) = 81 then 42 else 1)
   | pid ->
       let p, st = Unix.waitpid [] pid in
       Printf.printf "child ran: p=pid:%b %s parent-array=%d\n%!"
         (p = pid) (show st) before.(0));

  (* Buffered bytes duplicate, because stock fork does not flush. *)
  print_string "BUF";
  (match Unix.fork () with
   | 0 -> exit 0
   | pid -> ignore (Unix.waitpid [] pid));
  print_endline "-end";

  (* WNOHANG on a sleeper, then a named wait after SIGTERM. *)
  (match Unix.fork () with
   | 0 -> Unix.sleepf 30.0; Unix._exit 3
   | pid ->
       let p0, st0 = Unix.waitpid [ Unix.WNOHANG ] pid in
       Printf.printf "wnohang sleeper: %d %s\n%!" p0 (show st0);
       Unix.kill pid Sys.sigterm;
       let _, st = Unix.waitpid [] pid in
       Printf.printf "termed: %s\n%!" (show st);
       Printf.printf "second wait: %s\n%!"
         (err (fun () -> ignore (Unix.waitpid [] pid))));

  (* WUNTRACED reports the stop once, and the child stays ours. *)
  (match Unix.fork () with
   | 0 -> Unix.sleepf 30.0; Unix._exit 3
   | pid ->
       Unix.kill pid Sys.sigstop;
       let _, st = Unix.waitpid [ Unix.WUNTRACED ] pid in
       Printf.printf "untraced: %s\n%!" (show st);
       let p2, _ = Unix.waitpid [ Unix.WUNTRACED; Unix.WNOHANG ] pid in
       Printf.printf "untraced again: %d\n%!" p2;
       Unix.kill pid Sys.sigkill;
       let _, st = Unix.waitpid [] pid in
       Printf.printf "killed after stop: %s\n%!" (show st));

  (* Any-child waits collect both, in whichever order the kernel
     chooses, so the codes sort before they print. *)
  let codes = ref [] in
  List.iter
    (fun c ->
      match Unix.fork () with 0 -> Unix._exit c | _ -> ())
    [ 11; 22 ];
  for _ = 1 to 2 do
    match Unix.wait () with
    | _, Unix.WEXITED c -> codes := c :: !codes
    | _ -> codes := -1 :: !codes
  done;
  Printf.printf "wait any: %s\n%!"
    (String.concat "," (List.map string_of_int (List.sort compare !codes)));
  Printf.printf "wait none left: %s\n%!"
    (err (fun () -> ignore (Unix.waitpid [ Unix.WNOHANG ] (-1))));

  (* The forked child forgets the parent's children: a spawn the
     parent made is ECHILD in the child, and the parent still reaps
     it afterwards. *)
  let spawned =
    Unix.create_process "/bin/sh" [| "/bin/sh"; "-c"; "exit 5" |]
      Unix.stdin Unix.stdout Unix.stderr
  in
  (match Unix.fork () with
   | 0 ->
       let ok =
         try ignore (Unix.waitpid [] spawned); false
         with Unix.Unix_error (Unix.ECHILD, _, _) -> true
       in
       Unix._exit (if ok then 7 else 1)
   | pid ->
       let _, st = Unix.waitpid [] pid in
       let _, st2 = Unix.waitpid [] spawned in
       Printf.printf "child forgot: %s, parent reaped spawn: %s\n%!"
         (show st) (show st2));

  (* Kill by pid, including the probe and the names. *)
  Printf.printf "kill self 0: %s\n%!" (err (fun () -> Unix.kill (Unix.getpid ()) 0));
  Printf.printf "kill group 0: %s\n%!" (err (fun () -> Unix.kill 0 0));
  Printf.printf "kill stranger: %s\n%!" (err (fun () -> Unix.kill 999999 0));
  Printf.printf "kill dead group: %s\n%!"
    (err (fun () -> Unix.kill (-999999) Sys.sigterm));
  Printf.printf "kill bad signal: %s\n%!"
    (err (fun () -> Unix.kill (Unix.getpid ()) 999));
  Printf.printf "kill bad abstract: %s\n%!"
    (err (fun () -> Unix.kill (Unix.getpid ()) (-999)));
  Printf.printf "waitpid stranger: %s\n%!"
    (err (fun () -> ignore (Unix.waitpid [] 999999)));

  (* Alarm, in children so the default can do what the default does. *)
  (match Unix.fork () with
   | 0 -> ignore (Unix.alarm 1); Unix.sleepf 30.0; Unix._exit 0
   | pid ->
       let _, st = Unix.waitpid [] pid in
       Printf.printf "alarm default: %s\n%!" (show st));
  (match Unix.fork () with
   | 0 ->
       Sys.set_signal Sys.sigalrm Sys.Signal_ignore;
       ignore (Unix.alarm 1);
       Unix.sleepf 1.4;
       Unix._exit 9
   | pid ->
       let _, st = Unix.waitpid [] pid in
       Printf.printf "alarm ignored: %s\n%!" (show st));
  let a0 = Unix.alarm 10 in
  let a1 = Unix.alarm 5 in
  let a2 = Unix.alarm 0 in
  let a3 = Unix.alarm 0 in
  Printf.printf "alarm returns: %d %d %d %d\n%!" a0 a1 a2 a3;
  ignore (Unix.alarm 2);
  Unix.sleepf 1.5;
  Printf.printf "alarm remaining rounds up: %d\n%!" (Unix.alarm 0);

  (* Dispositions are the kernel's now, refusals included. *)
  let disp name f =
    Printf.printf "%s: %s\n%!" name
      (try f (); "ok"
       with Sys_error m -> "Sys_error " ^ m
          | Invalid_argument m -> "Invalid_argument " ^ m)
  in
  disp "ignore sigkill" (fun () -> Sys.set_signal Sys.sigkill Sys.Signal_ignore);
  disp "ignore 999" (fun () -> Sys.set_signal 999 Sys.Signal_ignore);
  disp "ignore -29" (fun () -> Sys.set_signal (-29) Sys.Signal_ignore);
  disp "ignore 0" (fun () -> Sys.set_signal 0 Sys.Signal_ignore);
  Printf.printf "prev pipe: %s\n%!"
    (match Sys.signal Sys.sigpipe Sys.Signal_ignore with
     | Sys.Signal_default -> "default" | Sys.Signal_ignore -> "ignore"
     | _ -> "handle");
  Printf.printf "prev pipe by number: %s\n%!"
    (match Sys.signal 13 Sys.Signal_ignore with
     | Sys.Signal_default -> "default" | Sys.Signal_ignore -> "ignore"
     | _ -> "handle");
  (* An ignored SIGPIPE earns EPIPE, on purpose this time. *)
  let r, w = Unix.pipe () in
  Unix.close r;
  Printf.printf "closed pipe: %s\n%!"
    (err (fun () -> ignore (Unix.write w (Bytes.of_string "x") 0 1)));
  Unix.close w
