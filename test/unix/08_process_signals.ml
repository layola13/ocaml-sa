let () =
  let pid = Unix.create_process "/bin/sh" [|"/bin/sh";"-c";"sleep 30"|] Unix.stdin Unix.stdout Unix.stderr in
  let p, _ = Unix.waitpid [Unix.WNOHANG] pid in
  Printf.printf "nohang %d\n" p;
  Unix.kill pid Sys.sigterm;
  (match Unix.waitpid [] pid with
   | _, Unix.WSIGNALED s -> Printf.printf "killed term=%b abstract=%d\n" (s = Sys.sigterm) s
   | _, Unix.WEXITED c -> Printf.printf "exited %d\n" c
   | _ -> print_endline "stopped");
  let a = Unix.create_process "/bin/sh" [|"/bin/sh";"-c";"exit 1"|] Unix.stdin Unix.stdout Unix.stderr in
  let b = Unix.create_process "/bin/sh" [|"/bin/sh";"-c";"exit 2"|] Unix.stdin Unix.stdout Unix.stderr in
  let codes = ref [] in
  for _ = 1 to 2 do
    match Unix.wait () with
    | p, Unix.WEXITED c -> codes := ((if p = a then "a" else if p = b then "b" else "?") ^ string_of_int c) :: !codes
    | _ -> codes := "sig" :: !codes
  done;
  Printf.printf "any %s\n" (String.concat "," (List.sort compare !codes));
  (try ignore (Unix.wait ()); print_endline "wait none ok"
   with Unix.Unix_error (e, _, _) -> Printf.printf "wait none echild=%b\n" (e = Unix.ECHILD))
