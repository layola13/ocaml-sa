(* The print and prerr families over both standard channels, plus
   the channel operations a program can aim at stdout itself. The
   stdout=file variant exists because pos_out can tell a pipe from
   a regular file: the pipe's failed lseek starts it at -1. *)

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
  let p0 = pos_out stdout in
  let e0 = pos_out stderr in
  let i0 = pos_in stdin in
  print_endline ("pos stdout " ^ string_of_int p0 ^ " stderr "
                 ^ string_of_int e0 ^ " stdin " ^ string_of_int i0);
  print_char 'a'; print_string "bc"; print_bytes (Bytes.of_string "de");
  print_int (-42); print_char ' '; print_float 1.5; print_newline ();
  print_endline "endline";
  List.iter (fun f -> print_float f; print_char ' ')
    [ 1.0; 0.1; -0.0; 1e20; 1e-20; infinity; neg_infinity; nan; 3.141592653589793 ];
  print_newline ();
  output_string stdout "direct "; output_byte stdout 65;
  output_substring stdout "0123456789" 2 3;
  output stdout (Bytes.of_string "xyz") 1 1;
  output_char stdout '\n'; flush stdout;
  prerr_char 'E'; prerr_string "rr"; prerr_bytes (Bytes.of_string "or");
  prerr_int 7; prerr_char ' '; prerr_float 2.5; prerr_newline ();
  prerr_endline "prerr endline";
  output_string stderr "stderr direct\n"; flush stderr;
  set_binary_mode_out stdout true;
  set_binary_mode_out stdout false;
  set_binary_mode_in stdin true;
  show "binary modes" (fun () -> "ok");
  show "stdout buffered" (fun () -> string_of_bool (Out_channel.is_buffered stdout));
  show "stderr buffered" (fun () -> string_of_bool (Out_channel.is_buffered stderr));
  show "stdin length" (fun () -> string_of_int (in_channel_length stdin));
  let p = pos_out stdout in
  print_endline ("pos stdout now " ^ string_of_int p)
