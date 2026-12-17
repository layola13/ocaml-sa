(* Empty input four ways. A zero-length read succeeds even at end of
   input and even on a closed descriptor, because it never reaches
   the fd; everything that wants a byte gets End_of_file, or Bad
   file descriptor when there is no fd at all. *)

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
  show "pos" (fun () -> string_of_int (pos_in stdin));
  show "input 0" (fun () -> string_of_int (input stdin (Bytes.create 4) 0 0));
  show "input 4" (fun () -> string_of_int (input stdin (Bytes.create 4) 0 4));
  show "line" (fun () -> input_line stdin);
  show "char" (fun () -> String.make 1 (input_char stdin));
  show "byte" (fun () -> string_of_int (input_byte stdin));
  show "really 0" (fun () -> really_input stdin (Bytes.create 4) 0 0; "ok");
  show "really_string 0" (fun () -> "[" ^ really_input_string stdin 0 ^ "]");
  show "really 1" (fun () -> really_input stdin (Bytes.create 4) 0 1; "ok");
  show "binary_int" (fun () -> string_of_int (input_binary_int stdin));
  show "length" (fun () -> string_of_int (in_channel_length stdin));
  show "pos at end" (fun () -> string_of_int (pos_in stdin))
