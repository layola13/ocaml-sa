(* The same bytes through a pipe and through a regular file. Only
   \n ends a line, so the \r stays at the end of the first one, the
   empty line and the bare \r line are both real lines, NUL and 0xff
   are ordinary bytes, and the last line comes back without needing
   a newline. End_of_file is only for end of input at the very start
   of a line. What the feeding changes is the arithmetic: pos_in
   starts at -1 on a pipe, because that is what the failed lseek
   answered, and the length and seek that a file allows are Illegal
   seek on a pipe. *)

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
  print_endline ("pos at start " ^ string_of_int (pos_in stdin));
  let rec lines n =
    match (try Some (input_line stdin) with End_of_file -> None) with
    | None -> print_endline ("eof after " ^ string_of_int n
                             ^ " lines, pos " ^ string_of_int (pos_in stdin))
    | Some s ->
        print_endline ("line " ^ string_of_int n ^ " [" ^ String.escaped s
                       ^ "] len " ^ string_of_int (String.length s)
                       ^ " pos " ^ string_of_int (pos_in stdin));
        lines (n + 1)
  in
  lines 0;
  show "line again" (fun () -> input_line stdin);
  show "char at eof" (fun () -> String.make 1 (input_char stdin));
  show "input at eof" (fun () -> string_of_int (input stdin (Bytes.create 8) 0 8));
  show "length" (fun () -> string_of_int (in_channel_length stdin));
  show "pos after length" (fun () -> string_of_int (pos_in stdin));
  show "seek 0" (fun () -> seek_in stdin 0; "ok, pos " ^ string_of_int (pos_in stdin));
  show "first line again" (fun () -> "[" ^ String.escaped (input_line stdin) ^ "] pos "
                                     ^ string_of_int (pos_in stdin));
  show "seek 7" (fun () -> seek_in stdin 7; "[" ^ String.escaped (input_line stdin) ^ "]")
