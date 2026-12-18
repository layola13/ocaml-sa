let run label pid r =
  let ic = Unix.in_channel_of_descr r in
  (match input_line ic with l -> Printf.printf "%s %s\n" label l | exception End_of_file -> Printf.printf "%s <eof>\n" label);
  ignore (Unix.waitpid [] pid)
let () =
  Unix.putenv "KOMODO_X" "from-putenv";
  Printf.printf "getenv %s sys %s\n" (Unix.getenv "KOMODO_X") (Sys.getenv "KOMODO_X");
  let r, w = Unix.pipe () in
  let pid = Unix.create_process "/bin/sh" [|"/bin/sh";"-c";"echo child=[$KOMODO_X][$KOMODO_INH]"|] Unix.stdin w Unix.stderr in
  Unix.close w; run "putenv" pid r;
  let r, w = Unix.pipe () in
  let env = [|"PATH=/usr/bin:/bin"; "A=1"; "B=two=2"; "EMPTY="|] in
  let pid = Unix.create_process_env "sh" [|"sh";"-c";"echo A=[$A] B=[$B] E=[$EMPTY] X=[$KOMODO_X] HOME=[$HOME]"|] env Unix.stdin w Unix.stderr in
  Unix.close w; run "env" pid r;
  let r, w = Unix.pipe () in
  let pid = Unix.create_process_env "sh" [|"strange-arg0";"-c";"echo argv0=$0 A=$A"|] env Unix.stdin w Unix.stderr in
  Unix.close w; run "env-arg0" pid r;
  let e = Unix.environment () in
  Printf.printf "in environment %b\n" (Array.exists (fun s -> s = "KOMODO_X=from-putenv") e);
  (try ignore (Unix.getenv "KOMODO_MISSING_XYZ"); print_endline "missing ok"
   with Not_found -> print_endline "missing Not_found")
