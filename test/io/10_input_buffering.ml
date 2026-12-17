(* The reading side of the 65536 buffer: lines that end exactly on
   the boundary, a line far longer than the buffer, chunk sizes
   after a single byte has been taken out of a fresh buffer, and
   the bounds checks, which fire before any read happens. *)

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
  let oc = open_out_bin "lines" in
  output_string oc (String.make 65535 'a'); output_char oc '\n';
  output_string oc (String.make 65536 'b'); output_char oc '\n';
  output_string oc (String.make 65537 'c'); output_char oc '\n';
  output_string oc (String.make 200000 'd'); output_char oc '\n';
  output_string oc "tail";
  close_out oc;
  let ic = open_in_bin "lines" in
  let rec go n =
    match (try Some (input_line ic) with End_of_file -> None) with
    | None -> print_endline ("eof, pos " ^ string_of_int (pos_in ic))
    | Some s ->
        print_endline ("line " ^ string_of_int n ^ " len "
                       ^ string_of_int (String.length s)
                       ^ " digest " ^ Digest.to_hex (Digest.string s)
                       ^ " pos " ^ string_of_int (pos_in ic));
        go (n + 1)
  in
  go 0;
  close_in ic;
  let oc = open_out_bin "big" in
  for i = 0 to 199999 do output_byte oc (i mod 251) done;
  close_out oc;
  let ic = open_in_bin "big" in
  let b = Bytes.create 200000 in
  show "byte" (fun () -> string_of_int (input_byte ic));
  show "input 70000 after byte" (fun () -> string_of_int (input ic b 0 70000));
  show "input 70000 again" (fun () -> string_of_int (input ic b 0 70000));
  show "really 100000" (fun () ->
    really_input ic b 0 100000;
    Digest.to_hex (Digest.subbytes b 0 100000) ^ " pos " ^ string_of_int (pos_in ic));
  show "rest" (fun () -> string_of_int (input ic b 0 200000));
  show "at eof" (fun () -> string_of_int (input ic b 0 200000));
  close_in ic;
  let ic = open_in_bin "big" in
  let small = Bytes.make 4 '.' in
  show "input 4 0" (fun () -> string_of_int (input ic small 4 0));
  show "input 5 0" (fun () -> string_of_int (input ic small 5 0));
  show "input -1 0" (fun () -> string_of_int (input ic small (-1) 0));
  show "input 0 -1" (fun () -> string_of_int (input ic small 0 (-1)));
  show "input 3 2" (fun () -> string_of_int (input ic small 3 2));
  show "really -1" (fun () -> really_input ic small 0 (-1); "ok");
  show "really_string -1" (fun () -> really_input_string ic (-1));
  show "pos untouched by refusals" (fun () -> string_of_int (pos_in ic));
  close_in ic;
  (* A short really_input at the end of a small file: the bytes that
     existed are in the buffer, the rest is what the caller left. *)
  let oc = open_out_bin "small" in output_string oc "abc"; close_out oc;
  let ic = open_in_bin "small" in
  let b = Bytes.make 8 '.' in
  show "short really" (fun () ->
    (try really_input ic b 1 7; "ok" with End_of_file -> "End_of_file")
    ^ " [" ^ Bytes.to_string b ^ "] pos " ^ string_of_int (pos_in ic));
  close_in ic
