(* Sys.command exit codes, including the ones the shell invents:
   127 for a command that is not there, 126 for one that is not
   executable, and 255 when the shell itself dies by a signal,
   whether TERM or KILL. The shell's own complaints live in
   33_command_shell_stderr, because ours spawns the shell under a
   different argv.(0) and every dash message carries it; here the
   failing commands send stderr away so the codes stand alone. *)
let () =
  let run label cmd =
    let c = Sys.command cmd in
    print_endline (label ^ " -> " ^ string_of_int c)
  in
  run "true" "true";
  run "false" "false";
  run "exit 3" "exit 3";
  run "exit 42" "exit 42";
  run "exit 255" "exit 255";
  run "exit 256" "exit 256";
  run "exit -1 2>/dev/null" "exit -1 2>/dev/null";
  run "empty" "";
  run "missing" "nosuch_command_xyz_123 2>/dev/null";
  let oc = open_out "noexec.sh" in
  output_string oc "echo should not run\n"; close_out oc;
  run "not executable" "./noexec.sh 2>/dev/null";
  run "directory" "./ 2>/dev/null";
  run "term" "kill -TERM $$";
  run "kill" "kill -9 $$";
  run "segv" "kill -SEGV $$";
  (* A syntax error cannot redirect its own complaint away, so that
     code (2) is read in 33 alongside the message. *)
  (* It really is a shell: pipes, redirection, globbing, variables
     from the environment the harness set, and a subshell exit code
     that is the last command's. *)
  run "pipe" "printf 'c\\nb\\na\\n' | sort | tr '\\n' ' '; echo";
  run "redirect" "printf 'made by child\\n' > child.txt; printf 'err\\n' >&2";
  run "append" "printf 'second line\\n' >> child.txt";
  run "env" "printf 'env is %s\\n' \"$OCAML_SA_TEST\"";
  run "cwd" "printf 'child cwd '; basename \"$PWD\"";
  run "last wins" "exit 3; exit 0";
  run "subshell" "(exit 7)";
  run "and" "true && echo and-yes";
  run "or" "false || echo or-yes";
  let oc = open_out "script.sh" in
  output_string oc "#!/bin/sh\necho script says $1\nexit 11\n"; close_out oc;
  run "chmod" "chmod 755 script.sh";
  run "script" "./script.sh hello";
  run "glob" "echo *.txt *.sh";
  run "quotes" "printf '%s\\n' 'a  b' \"c d\"";
  run "big output" "head -c 200000 /dev/zero | tr '\\0' 'z' | wc -c"
