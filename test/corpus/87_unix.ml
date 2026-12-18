(* Unix in the main corpus, shapes only: pids, ports and inode
   numbers differ by construction, so nothing here prints one. The
   deep differential cases live in test/unix/ under run_unix.py;
   this is the smoke that the unit rides the ordinary corpus gate
   too, pipe, stat, time and process exit included. *)
let () =
  Printf.printf "pid positive %b\n" (Unix.getpid () > 0);
  let r, w = Unix.pipe ~cloexec:true () in
  ignore (Unix.write_substring w "ping" 0 4);
  Unix.close w;
  let buf = Bytes.create 16 in
  let n = Unix.read r buf 0 16 in
  Printf.printf "pipe %d %s\n" n (Bytes.sub_string buf 0 n);
  Unix.close r;
  let st = Unix.stat "." in
  Printf.printf "dot is dir %b\n" (st.Unix.st_kind = Unix.S_DIR);
  let t = Unix.gmtime 0.0 in
  Printf.printf "epoch %d-%02d-%02d %02d:%02d:%02d\n"
    (t.Unix.tm_year + 1900) (t.Unix.tm_mon + 1) t.Unix.tm_mday
    t.Unix.tm_hour t.Unix.tm_min t.Unix.tm_sec;
  (try ignore (Unix.stat "no-such-file-here")
   with Unix.Unix_error (e, fn, _) ->
     Printf.printf "stat error %s %s\n" (Unix.error_message e) fn);
  let pid =
    Unix.create_process "/bin/true" [| "true" |]
      Unix.stdin Unix.stdout Unix.stderr
  in
  (match Unix.waitpid [] pid with
   | _, Unix.WEXITED c -> Printf.printf "true exited %d\n" c
   | _ -> print_endline "true died on a signal")
