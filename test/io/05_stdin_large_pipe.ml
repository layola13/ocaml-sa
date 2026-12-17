(* 160000 bytes with no newline anywhere, through a pipe: one
   input_line has to stitch several buffers together, and pos counts
   from -1 the whole way. *)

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
  let line = input_line stdin in
  print_endline ("line len " ^ string_of_int (String.length line)
                 ^ " digest " ^ Digest.to_hex (Digest.string line)
                 ^ " pos " ^ string_of_int (pos_in stdin));
  show "line again" (fun () -> input_line stdin);
  show "length" (fun () -> string_of_int (in_channel_length stdin))
