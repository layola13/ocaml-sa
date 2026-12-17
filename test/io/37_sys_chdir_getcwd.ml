(* getcwd and chdir, including the directory that gets removed from
   under the program. The harness rewrites each run directory's own
   path to $WORK, so the absolute answers can be compared exactly
   instead of by shape. *)

let show label f =
  print_endline
    (label ^ " "
     ^ (try f () with
        | Sys_error s -> "Sys_error [" ^ String.escaped s ^ "]"
        | End_of_file -> "End_of_file"
        | Invalid_argument s -> "Invalid_argument [" ^ s ^ "]"
        | Failure s -> "Failure [" ^ s ^ "]"
        | Not_found -> "Not_found"
        | Sys_blocked_io -> "Sys_blocked_io"))

let () =
  let home = Sys.getcwd () in
  print_endline ("cwd " ^ home);
  Sys.mkdir "sub" 0o755;
  Sys.mkdir "sub/deep" 0o755;
  Sys.chdir "sub";
  print_endline ("cwd " ^ Sys.getcwd ());
  let oc = open_out "made-in-sub" in output_string oc "sub\n"; close_out oc;
  Sys.chdir "deep";
  print_endline ("cwd " ^ Sys.getcwd ());
  show "exists up" (fun () -> string_of_bool (Sys.file_exists "../made-in-sub"));
  Sys.chdir "../..";
  print_endline ("cwd " ^ Sys.getcwd ());
  show "chdir file" (fun () -> Sys.chdir "sub/made-in-sub"; "ok");
  show "chdir missing" (fun () -> Sys.chdir "nosuch"; "ok");
  show "chdir empty" (fun () -> Sys.chdir ""; "ok");
  show "chdir dot" (fun () -> Sys.chdir "."; Sys.getcwd ());
  Sys.chdir "/";
  print_endline ("cwd " ^ Sys.getcwd ());
  show "readdir root has dev" (fun () ->
    string_of_bool (Array.exists (fun n -> n = "dev") (Sys.readdir "/")));
  Sys.chdir home;
  print_endline ("back " ^ Sys.getcwd ());
  (* A symlink in the path: getcwd answers with the real place. *)
  let _ = Sys.command "ln -s sub link" in
  Sys.chdir "link/deep";
  print_endline ("through link " ^ Sys.getcwd ());
  Sys.chdir home;
  (* Removing the ground from under the program. *)
  Sys.mkdir "gone" 0o755;
  Sys.chdir "gone";
  Sys.rmdir "../gone";
  show "getcwd nowhere" (fun () -> Sys.getcwd ());
  show "create nowhere" (fun () -> let oc = open_out "x" in close_out oc; "ok");
  show "exists dot" (fun () -> string_of_bool (Sys.file_exists "."));
  show "chdir dot nowhere" (fun () -> Sys.chdir "."; "ok");
  show "command nowhere" (fun () -> string_of_int (Sys.command "pwd"));
  Sys.chdir home;
  print_endline ("recovered " ^ Sys.getcwd ())
