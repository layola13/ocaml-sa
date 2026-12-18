(* ococ's SQLite store as it is actually written (lib/sqlite_store.ml
   spawn): two close-on-exec pipes, a fork, dup2 onto stdio with
   stderr merged into stdout, execvp of a long-lived sqlite3, then
   nonblocking ends, a select pump and a sentinel row per script.
   The earlier sqlite case had to stand cat in through create_process
   because fork was the missing exit; this one keeps nothing in
   reserve, and the database file it leaves behind is part of the
   comparison only through what the queries read back, since the
   file's bytes carry sqlite's own counters. *)

let spawn path =
  let in_read, in_write = Unix.pipe ~cloexec:true () in
  let out_read, out_write = Unix.pipe ~cloexec:true () in
  match Unix.fork () with
  | 0 ->
      (try
         Unix.dup2 in_read Unix.stdin;
         Unix.dup2 out_write Unix.stdout;
         Unix.dup2 out_write Unix.stderr;
         List.iter Unix.close [ in_read; in_write; out_read; out_write ];
         Unix.execvp "sqlite3"
           [| "sqlite3"; "-batch"; "-noheader"; "-list"; "--"; path |]
       with _ -> ());
      Unix._exit 127
  | pid ->
      Unix.close in_read;
      Unix.close out_write;
      Unix.set_nonblock in_write;
      Unix.set_nonblock out_read;
      (pid, in_write, out_read)

let counter = ref 0

let run_script (_, stdin_fd, stdout_fd) script =
  incr counter;
  let sentinel = Printf.sprintf "__lion_sqlite_done_%d__" !counter in
  let payload = script ^ "\nSELECT '" ^ sentinel ^ "';\n" in
  let deadline = Unix.gettimeofday () +. 10. in
  let written = ref 0 in
  let pending = Buffer.create 4096 in
  let chunk = Bytes.create 8192 in
  let done_seen () =
    let s = Buffer.contents pending in
    let tail = sentinel ^ "\n" in
    String.length s >= String.length tail
    && String.sub s (String.length s - String.length tail)
         (String.length tail) = tail
  in
  let rec pump () =
    if done_seen () then ()
    else if Unix.gettimeofday () > deadline then failwith "sqlite3 timed out"
    else begin
      let want_write = !written < String.length payload in
      let readable, writable, _ =
        Unix.select [ stdout_fd ]
          (if want_write then [ stdin_fd ] else []) [] 0.5
      in
      if writable <> [] then begin
        match
          Unix.single_write_substring stdin_fd payload !written
            (String.length payload - !written)
        with
        | n -> written := !written + n
        | exception Unix.Unix_error (Unix.EAGAIN, _, _) -> ()
      end;
      if readable <> [] then begin
        match Unix.read stdout_fd chunk 0 8192 with
        | 0 -> failwith "sqlite3 closed its stdout"
        | n -> Buffer.add_subbytes pending chunk 0 n
        | exception Unix.Unix_error (Unix.EAGAIN, _, _) -> ()
      end;
      pump ()
    end
  in
  pump ();
  let s = Buffer.contents pending in
  let tail = sentinel ^ "\n" in
  String.sub s 0 (String.length s - String.length tail)

let () =
  Sys.set_signal Sys.sigpipe Sys.Signal_ignore;
  let store = spawn "store.db" in
  Printf.printf "create: %S\n%!"
    (run_script store
       "CREATE TABLE session (id TEXT PRIMARY KEY, title TEXT, n INTEGER);");
  Printf.printf "insert: %S\n%!"
    (run_script store
       "INSERT INTO session VALUES ('s1','first',10),('s2','second',32);");
  Printf.printf "query:\n%s%!"
    (run_script store "SELECT id, title, n FROM session ORDER BY id;");
  Printf.printf "aggregate: %s%!"
    (run_script store "SELECT count(*), sum(n) FROM session;");
  (* A script bigger than a pipe buffer, so the pump has to interleave
     writes and reads rather than writing it all first. *)
  let big = Buffer.create 100000 in
  Buffer.add_string big "BEGIN;\n";
  for i = 1 to 2000 do
    Printf.bprintf big "INSERT INTO session VALUES ('b%d','bulk',%d);\n" i i
  done;
  Buffer.add_string big "COMMIT;";
  ignore (run_script store (Buffer.contents big));
  Printf.printf "bulk: %s%!"
    (run_script store "SELECT count(*), sum(n) FROM session WHERE title='bulk';");
  (* Close the store the way mark_dead does, then respawn against the
     same file: the second fork has to find the first one's data. *)
  let pid, stdin_fd, stdout_fd = store in
  Unix.close stdin_fd;
  Unix.close stdout_fd;
  (match Unix.waitpid [] pid with
   | _, Unix.WEXITED c -> Printf.printf "sqlite exited %d\n%!" c
   | _ -> print_endline "sqlite signaled");
  let store = spawn "store.db" in
  Printf.printf "respawned: %s%!"
    (run_script store "SELECT title FROM session WHERE id='s2';");
  (* And the timeout path's ending: kill by pid, then reap. *)
  let pid, stdin_fd, stdout_fd = store in
  Unix.kill pid Sys.sigkill;
  (match Unix.waitpid [] pid with
   | _, Unix.WSIGNALED s ->
       Printf.printf "sqlite killed: %b\n%!" (s = Sys.sigkill)
   | _ -> print_endline "sqlite not signaled");
  Unix.close stdin_fd;
  Unix.close stdout_fd;
  Sys.remove "store.db"
