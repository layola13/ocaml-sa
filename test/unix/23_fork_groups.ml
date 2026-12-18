(* Sessions, process groups and the double fork, in ococ's shapes:
   the shell registry setsids a child and later kills the whole group
   so grandchildren do not outlive the job, and server start
   double-forks its migration into a grandchild nobody waits for. *)

let show = function
  | Unix.WEXITED n -> "exited " ^ string_of_int n
  | Unix.WSIGNALED n ->
      "signaled " ^ (if n = Sys.sigterm then "term" else string_of_int n)
  | Unix.WSTOPPED n -> "stopped " ^ string_of_int n

let err f =
  try f (); "no error"
  with Unix.Unix_error (e, fn, _) -> fn ^ ": " ^ Unix.error_message e

let read_line fd =
  let b = Bytes.create 128 in
  let n = Unix.read fd b 0 128 in
  Bytes.sub_string b 0 n

let () =
  (* setsid in a forked child that keeps running OCaml, which is the
     pty daemon's shape and the reason a pending-setsid-at-exec trick
     was never worth building. *)
  (match Unix.fork () with
   | 0 ->
       let sid = Unix.setsid () in
       Unix._exit (if sid = Unix.getpid () then 6 else 1)
   | pid ->
       let _, st = Unix.waitpid [] pid in
       Printf.printf "setsid child: %s\n%!" (show st));

  (* A group kill reaches the grandchild. The child setsids, forks a
     sleeper, reports both pids, and sleeps; the parent kills the
     group by negative pid, reaps the child, and then probes the
     grandchild until the kernel says it is gone -- it is init's to
     reap, not ours, so the probe is the only honest reading. *)
  let r, w = Unix.pipe () in
  (match Unix.fork () with
   | 0 ->
       Unix.close r;
       ignore (Unix.setsid ());
       (match Unix.fork () with
        | 0 -> Unix.sleepf 60.0; Unix._exit 0
        | grand ->
            let msg = string_of_int grand ^ "\n" in
            ignore (Unix.write_substring w msg 0 (String.length msg));
            Unix.close w;
            Unix.sleepf 60.0;
            Unix._exit 0)
   | pid ->
       Unix.close w;
       let grand = int_of_string (String.trim (read_line r)) in
       Unix.close r;
       Printf.printf "grandchild alive: %s\n%!" (err (fun () -> Unix.kill grand 0));
       Unix.kill (-pid) Sys.sigterm;
       let _, st = Unix.waitpid [] pid in
       Printf.printf "group leader: %s\n%!" (show st);
       let rec gone tries =
         match (try Unix.kill grand 0; false
                with Unix.Unix_error (Unix.ESRCH, _, _) -> true) with
         | true -> true
         | false ->
             if tries = 0 then false
             else begin Unix.sleepf 0.05; gone (tries - 1) end
       in
       Printf.printf "grandchild gone: %b\n%!" (gone 100));

  (* The double fork from cli_wire, handler and all: the migration
     runs OCaml in the grandchild and leaves a file, the middle child
     is waited for at once, and a failure would be a Unix_error the
     handler can catch rather than a crash. *)
  let migration () =
    let oc = open_out "migration.txt" in
    let total = List.fold_left ( + ) 0 (List.init 1000 (fun i -> i)) in
    Printf.fprintf oc "migrated %d\n" total;
    close_out oc
  in
  (match Unix.fork () with
   | 0 -> (
       (match Unix.fork () with
        | 0 -> (try migration () with _ -> ())
        | _pid -> ()
        | exception Unix.Unix_error _ -> ());
       Unix._exit 0)
   | pid -> (try ignore (Unix.waitpid [] pid) with Unix.Unix_error _ -> ())
   | exception Unix.Unix_error _ -> ());
  let rec wait_file tries =
    if Sys.file_exists "migration.txt" then true
    else if tries = 0 then false
    else begin Unix.sleepf 0.05; wait_file (tries - 1) end
  in
  Printf.printf "double fork file: %b\n%!" (wait_file 100);
  (* Nothing is left to wait for: the grandchild was never ours. *)
  Printf.printf "no children left: %s\n%!"
    (err (fun () -> ignore (Unix.waitpid [ Unix.WNOHANG ] (-1))));

  (* Fork, dup2 and exec with the child's own session and directory,
     the shell registry's order: setsid, chdir, then execve with an
     environment the parent never had. *)
  Unix.mkdir "sub" 0o755;
  let r, w = Unix.pipe ~cloexec:true () in
  (match Unix.fork () with
   | 0 ->
       (try
          ignore (Unix.setsid ());
          Unix.chdir "sub";
          Unix.dup2 w Unix.stdout;
          Unix.close r; Unix.close w;
          Unix.execve "/bin/sh"
            [| "/bin/sh"; "-c"; "pwd; echo mark=$MARK; echo home=${HOME-unset}" |]
            [| "MARK=from-child"; "PATH=/usr/bin:/bin" |]
        with _ -> ());
       Unix._exit 127
   | pid ->
       Unix.close w;
       let buf = Buffer.create 256 in
       let chunk = Bytes.create 4096 in
       let rec drain () =
         match Unix.read r chunk 0 4096 with
         | 0 -> ()
         | n -> Buffer.add_subbytes buf chunk 0 n; drain ()
       in
       drain ();
       Unix.close r;
       let _, st = Unix.waitpid [] pid in
       (* The run directory differs by construction; the harness
          normalises it to $WORK, and the /sub tail is the point. *)
       Printf.printf "execve child %s:\n%s%!" (show st) (Buffer.contents buf))
