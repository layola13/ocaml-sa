(* read_line and friends. read_int is int_of_string over a whole
   line, so hex works, surrounding spaces do not, and the last line
   needs no newline. The prompts go out unflushed with print_string;
   read_line flushes stdout itself before it reads. *)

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

let opt = function None -> "None" | Some n -> "Some " ^ string_of_int n
let () =
  print_string "n1> "; show "read_int" (fun () -> string_of_int (read_int ()));
  print_string "n2> "; show "read_int" (fun () -> string_of_int (read_int ()));
  print_string "n3> "; show "read_int hex" (fun () -> string_of_int (read_int ()));
  print_string "n4> "; show "read_int_opt junk" (fun () -> opt (read_int_opt ()));
  print_string "n5> "; show "read_int_opt empty" (fun () -> opt (read_int_opt ()));
  print_string "s1> "; show "read_line" (fun () -> "[" ^ read_line () ^ "]");
  print_string "n6> "; show "read_int_opt spaces" (fun () -> opt (read_int_opt ()));
  print_string "n7> "; show "read_int junk" (fun () -> string_of_int (read_int ()));
  print_string "n8> "; show "read_int last" (fun () -> string_of_int (read_int ()));
  show "read_line eof" (fun () -> read_line ());
  show "read_int eof" (fun () -> string_of_int (read_int ()))
