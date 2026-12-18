(* The subset bear's backend already carries (signals dbd7e1a, pty
   master fcfeaee, epoll EINTR status 4), run against the real
   exits with no shim anywhere. Masks and itimers aren't here
   because those exits aren't in yet; signals.ml covers them
   through the shim and the note asks for them. *)

let ready s = Printf.printf "READY %s\n%!" s

let () =
  let got = ref [] in
  Sys.set_signal Sys.sigalrm (Sys.Signal_handle (fun n -> got := n :: !got));
  Printf.printf "alarm arm=%d\n%!" (Unix.alarm 1);
  let t0 = Unix.gettimeofday () in
  while !got = [] && Unix.gettimeofday () -. t0 < 4.0 do
    ignore (Sys.opaque_identity (Array.make 10 1))
  done;
  Printf.printf "alrm arg=%s\n%!" (String.concat ";" (List.map string_of_int !got));
  Printf.printf "alarm5=%d\n%!" (Unix.alarm 5);
  Unix.sleepf 1.2;
  Printf.printf "alarm0 after 1.2=%d alarm0 again=%d\n%!" (Unix.alarm 0) (Unix.alarm 0);
  Sys.set_signal Sys.sigalrm Sys.Signal_default;
  let hit = ref 0 in
  Sys.set_signal 28 (Sys.Signal_handle (fun n -> hit := n));
  let buf = Bytes.create 10 in
  ready "read";
  (try
     let n = Unix.read Unix.stdin buf 0 10 in
     Printf.printf "read n=%d hit=%d\n%!" n !hit
   with Unix.Unix_error (Unix.EINTR, f, _) ->
     Printf.printf "read EINTR %s hit=%d\n%!" f !hit);
  hit := 0;
  ready "select";
  (try
     let a, _, _ = Unix.select [ Unix.stdin ] [] [] 5.0 in
     Printf.printf "select ready=%d hit=%d\n%!" (List.length a) !hit
   with Unix.Unix_error (Unix.EINTR, f, _) ->
     Printf.printf "select EINTR %s hit=%d\n%!" f !hit);
  Sys.set_signal Sys.sigusr2 Sys.Signal_ignore;
  ready "ignore";
  Unix.sleepf 0.3;
  print_endline "usr2 ignored, alive";
  Sys.catch_break true;
  ready "break";
  (try
     let _ = read_line () in
     print_endline "no break"
   with Sys.Break -> print_endline "Break caught");
  Sys.catch_break false;
  print_endline "done"
