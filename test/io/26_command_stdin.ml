(* The child inherits stdin as a descriptor, so it gets whatever the
   parent's channel has not already pulled into its buffer. Reading
   two bytes of a small file is enough to steal all of it; with a
   file bigger than the buffer the child gets everything past the
   first 65536 bytes, and the parent's position never learns that
   the descriptor moved. *)
let () =
  let captured () =
    let ic = open_in_bin "captured" in
    let n = in_channel_length ic in
    let s = if n <= 64 then really_input_string ic n
            else really_input_string ic 16 in
    close_in ic;
    string_of_int n ^ " bytes [" ^ String.escaped s ^ "]"
  in
  (match Sys.argv.(1) with
   | "cat" ->
       print_endline ("child exit " ^ string_of_int (Sys.command "cat > captured"));
       print_endline ("captured " ^ captured ());
       print_endline ("parent pos " ^ string_of_int (pos_in stdin))
   | "steal" ->
       let first = really_input_string stdin 2 in
       print_endline ("parent read [" ^ first ^ "] pos "
                      ^ string_of_int (pos_in stdin));
       let _ = Sys.command "cat > captured" in
       print_endline ("captured " ^ captured ());
       print_endline ("parent rest [" ^ String.escaped (input_line stdin)
                      ^ "] pos " ^ string_of_int (pos_in stdin))
   | "big" ->
       let first = really_input_string stdin 10 in
       print_endline ("parent read [" ^ first ^ "] pos "
                      ^ string_of_int (pos_in stdin));
       let _ = Sys.command "cat > captured" in
       print_endline ("captured " ^ captured ());
       let b = Bytes.create 70000 in
       print_endline ("parent input now " ^ string_of_int (input stdin b 0 70000)
                      ^ " pos " ^ string_of_int (pos_in stdin));
       print_endline ("parent input again " ^ string_of_int (input stdin b 0 70000))
   | other -> print_endline ("unknown " ^ other))
