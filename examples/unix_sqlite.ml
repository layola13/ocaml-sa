(* A long-lived sqlite3 subprocess, the way ococ's store runs one:
   two close-on-exec pipes, a sentinel row to know where a script's
   output ends, and a deadline on the read. SQLite is a subprocess
   there rather than a binding, so this is the shape that decides
   whether the process surface is real. *)

let () =
  let in_r, in_w = Unix.pipe ~cloexec:true () in
  let out_r, out_w = Unix.pipe ~cloexec:true () in
  let pid =
    Unix.create_process "sqlite3"
      [| "sqlite3"; "-batch"; "-noheader"; "-list"; "--"; ":memory:" |]
      in_r out_w out_w
  in
  Unix.close in_r;
  Unix.close out_w;
  let oc = Unix.out_channel_of_descr in_w in
  let ic = Unix.in_channel_of_descr out_r in
  let counter = ref 0 in
  let query sql =
    incr counter;
    let sentinel = Printf.sprintf "__done_%d__" !counter in
    Printf.fprintf oc "%s\nSELECT '%s';\n" sql sentinel;
    flush oc;
    let rec collect acc =
      let line = input_line ic in
      if line = sentinel then List.rev acc else collect (line :: acc)
    in
    collect []
  in
  ignore (query "CREATE TABLE t (name, n);");
  ignore (query "INSERT INTO t VALUES ('alpha', 1), ('beta', 2), ('gamma', 3);");
  List.iter
    (fun row -> Printf.printf "row: %s\n" row)
    (query "SELECT name || '=' || n FROM t ORDER BY n;");
  Printf.printf "sum: %s\n" (List.hd (query "SELECT sum(n) FROM t;"));
  close_out oc;
  match Unix.waitpid [] pid with
  | _, Unix.WEXITED c -> Printf.printf "sqlite3 exited %d\n" c
  | _ -> print_endline "sqlite3 died on a signal"
