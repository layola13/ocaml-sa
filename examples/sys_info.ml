(* Sys：程序周围的世界。
   argv、环境变量、工作目录、常量。试着带几个参数跑它：
   ./compile.sh examples/sys_info.ml -o /tmp/sys_info && /tmp/sys_info a b *)

let () =
  let args = Array.to_list Sys.argv in
  let rest = match args with _ :: r -> r | [] -> [] in
  print_endline
    ("arguments after the program name: "
    ^ (if rest = [] then "(none)" else String.concat ", " rest));
  print_endline ("os: " ^ Sys.os_type);
  print_endline ("OCaml version this speaks: " ^ Sys.ocaml_version);
  print_endline
    ("word size " ^ string_of_int Sys.word_size ^ ", int size "
    ^ string_of_int Sys.int_size ^ " (the tag bit is the missing one)");
  print_endline
    ("HOME is "
    ^ (match Sys.getenv_opt "HOME" with
       | Some _ -> "set"
       | None -> "not set"));
  print_endline
    ("a made-up variable is "
    ^ (match Sys.getenv_opt "OCAML_SA_EXAMPLE_NOPE" with
       | Some v -> v
       | None -> "absent, as expected"));
  let code = Sys.command "exit 3" in
  print_endline ("a child that exits 3 reports: " ^ string_of_int code);
  print_endline
    ("max string length: " ^ string_of_int Sys.max_string_length)
