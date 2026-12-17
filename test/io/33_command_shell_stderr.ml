(* What the shell itself says on stderr. Stock runs system(), which
   execs /bin/sh with argv.(0) plain "sh", so dash signs its
   complaints "sh: 1: ...". *)
let () =
  let run label cmd =
    let c = Sys.command cmd in
    print_endline (label ^ " -> " ^ string_of_int c)
  in
  run "missing" "nosuch_command_xyz_123";
  let oc = open_out "noexec.sh" in output_string oc "echo no\n"; close_out oc;
  run "not executable" "./noexec.sh";
  run "syntax error" "if then";
  run "argv0" "printf 'shell argv0 is %s\\n' \"$0\"";
  run "shell name" "printf 'dollar-dash %s\\n' \"$-\""
