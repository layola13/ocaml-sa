let status = function
  | Unix.WEXITED c -> Printf.sprintf "exited %d" c
  | Unix.WSIGNALED s -> Printf.sprintf "signaled %d" s
  | Unix.WSTOPPED s -> Printf.sprintf "stopped %d" s
let () =
  Printf.printf "system %s\n" (status (Unix.system "exit 3"));
  Printf.printf "system sig %s\n" (status (Unix.system "kill -TERM $$"));
  let r, w = Unix.pipe ~cloexec:true () in
  let pid = Unix.create_process "sh" [|"myarg0"; "-c"; "echo argv0=$0; echo out; echo err 1>&2; exit 7"|] Unix.stdin w w in
  Unix.close w;
  let ic = Unix.in_channel_of_descr r in
  let rec lines acc = match input_line ic with l -> lines (l :: acc) | exception End_of_file -> List.rev acc in
  List.iter (Printf.printf "child: %s\n") (lines []);
  Printf.printf "wait %s\n" (status (snd (Unix.waitpid [] pid)));
  (try ignore (Unix.waitpid [] pid); print_endline "second wait ok"
   with Unix.Unix_error (e, fn, _) -> Printf.printf "second %s echild=%b\n" fn (e = Unix.ECHILD));
  (try ignore (Unix.create_process "nosuchprog-xyz" [|"x"|] Unix.stdin Unix.stdout Unix.stderr);
       print_endline "missing ok"
   with Unix.Unix_error (e, fn, a) -> Printf.printf "missing %s %s enoent=%b\n" fn a (e = Unix.ENOENT))
