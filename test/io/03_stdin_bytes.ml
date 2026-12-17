(* Byte-at-a-time and block reads mixed on one stream, watching pos
   after each. really_input_string that runs off the end raises
   End_of_file with the stream already consumed, and a short
   really_input leaves the bytes it did get sitting in the caller's
   buffer. *)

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
  let pos () = " pos " ^ string_of_int (pos_in stdin) in
  show "char" (fun () -> String.escaped (String.make 1 (input_char stdin)) ^ pos ());
  show "byte" (fun () -> string_of_int (input_byte stdin) ^ pos ());
  show "byte cr" (fun () -> string_of_int (input_byte stdin) ^ pos ());
  show "line rest" (fun () -> "[" ^ String.escaped (input_line stdin) ^ "]" ^ pos ());
  let b = Bytes.make 10 '.' in
  show "input into middle" (fun () ->
    let n = input stdin b 3 4 in
    string_of_int n ^ " [" ^ Bytes.to_string b ^ "]" ^ pos ());
  show "really_string 3" (fun () -> really_input_string stdin 3 ^ pos ());
  let b = Bytes.make 10 '.' in
  show "really short" (fun () ->
    (try really_input stdin b 2 8; "ok" with End_of_file -> "End_of_file")
    ^ " buffer [" ^ String.escaped (Bytes.to_string b) ^ "]" ^ pos ());
  show "really_string past end" (fun () -> really_input_string stdin 1);
  show "input 0 at eof" (fun () -> string_of_int (input stdin b 0 0) ^ pos ())
