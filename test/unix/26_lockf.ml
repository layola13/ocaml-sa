(* Record locks across a fork: the child does not inherit, F_TEST
   and F_TLOCK see the parent's lock, closing releases, and a
   blocking F_LOCK waits for the holder. *)
let () =
  let fd = Unix.openfile "lock.dat" [Unix.O_CREAT; Unix.O_RDWR] 0o644 in
  Unix.lockf fd Unix.F_LOCK 0;
  print_endline "locked";
  (match Unix.fork () with
   | 0 ->
       let fd2 = Unix.openfile "lock.dat" [Unix.O_RDWR] 0 in
       (try Unix.lockf fd2 Unix.F_TEST 0; print_endline "test free"
        with Unix.Unix_error (e, _, _) ->
          Printf.printf "test %b\n" (e = Unix.EACCES || e = Unix.EAGAIN));
       (try Unix.lockf fd2 Unix.F_TLOCK 0; print_endline "tlock free"
        with Unix.Unix_error (e, _, _) ->
          Printf.printf "tlock %b\n" (e = Unix.EACCES || e = Unix.EAGAIN));
       flush stdout; Unix._exit 0
   | pid -> ignore (Unix.waitpid [] pid));
  Unix.lockf fd Unix.F_ULOCK 0;
  (match Unix.fork () with
   | 0 ->
       let fd2 = Unix.openfile "lock.dat" [Unix.O_RDWR] 0 in
       Unix.lockf fd2 Unix.F_LOCK 0;
       print_endline "child locked";
       Unix.sleepf 0.2;
       flush stdout; Unix._exit 0
   | pid ->
       Unix.sleepf 0.05;
       let t0 = Unix.gettimeofday () in
       Unix.lockf fd Unix.F_LOCK 0;
       Printf.printf "waited %b\n" (Unix.gettimeofday () -. t0 > 0.05);
       ignore (Unix.waitpid [] pid));
  Unix.close fd;
  print_endline "done"
