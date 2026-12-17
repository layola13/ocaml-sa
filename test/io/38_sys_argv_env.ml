(* argv and the environment. argv.(0) and executable_name differ by
   directory between the two binaries -- that is the harness's doing,
   not behaviour -- so the program prints their shape and how they
   relate to each other, while every real argument is printed exact,
   empty strings and all. *)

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

let shape p =
  "absolute " ^ string_of_bool (String.length p > 0 && p.[0] = '/')
  ^ " basename " ^ Filename.basename p
  ^ " has-dir " ^ string_of_bool (Filename.dirname p <> ".")
let () =
  print_endline ("argc " ^ string_of_int (Array.length Sys.argv));
  print_endline ("argv0 " ^ shape Sys.argv.(0));
  print_endline ("executable " ^ shape Sys.executable_name);
  print_endline ("executable = argv0 "
                 ^ string_of_bool (Sys.executable_name = Sys.argv.(0)));
  print_endline ("executable exists "
                 ^ string_of_bool (Sys.file_exists Sys.executable_name));
  Array.iteri
    (fun i a -> if i > 0 then
        print_endline ("arg " ^ string_of_int i ^ " [" ^ String.escaped a
                       ^ "] len " ^ string_of_int (String.length a)))
    Sys.argv;
  List.iter
    (fun name ->
       show ("getenv " ^ name) (fun () ->
         "[" ^ String.escaped (Sys.getenv name) ^ "] opt "
         ^ (match Sys.getenv_opt name with
            | None -> "None" | Some v -> "Some [" ^ String.escaped v ^ "]")))
    [ "OCAML_SA_A"; "OCAML_SA_EMPTY"; "OCAML_SA_EQUALS"; "OCAML_SA_NL";
      "OCAML_SA_UNICODE"; "OCAML_SA_SPACES"; "OCAML_SA_MISSING";
      "LANG"; "LC_ALL"; ""; "a=b" ];
  show "PATH shape" (fun () ->
    let p = Sys.getenv "PATH" in
    "nonempty " ^ string_of_bool (String.length p > 0)
    ^ " has-colon-or-slash "
    ^ string_of_bool (String.contains p ':' || String.contains p '/'))
