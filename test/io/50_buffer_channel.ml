(* Buffer's two channel operations. add_channel asks for a count and
   raises End_of_file when the channel runs out first, keeping what
   it did get; output_buffer writes the whole buffer without
   clearing it. *)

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
  let oc = open_out_bin "data" in
  for i = 0 to 199999 do output_byte oc (i mod 251) done;
  close_out oc;
  let ic = open_in_bin "data" in
  let b = Buffer.create 16 in
  Buffer.add_string b "head:";
  Buffer.add_channel b ic 10;
  print_endline ("after 10 len " ^ string_of_int (Buffer.length b)
                 ^ " pos " ^ string_of_int (pos_in ic));
  Buffer.add_channel b ic 0;
  Buffer.add_channel b ic 100000;
  print_endline ("after 100000 len " ^ string_of_int (Buffer.length b)
                 ^ " digest " ^ Digest.to_hex (Digest.string (Buffer.contents b)));
  show "add_channel too much" (fun () ->
    Buffer.add_channel b ic 200000; "ok");
  print_endline ("kept what there was: len " ^ string_of_int (Buffer.length b)
                 ^ " pos " ^ string_of_int (pos_in ic));
  show "add_channel negative" (fun () -> Buffer.add_channel b ic (-1); "ok");
  close_in ic;
  let oc = open_out_bin "out" in
  Buffer.output_buffer oc b;
  print_endline ("buffer still " ^ string_of_int (Buffer.length b)
                 ^ " pos " ^ string_of_int (pos_out oc));
  Buffer.clear b;
  Buffer.add_string b "tail";
  Buffer.output_buffer oc b;
  close_out oc;
  let ic = open_in_bin "out" in
  print_endline ("out len " ^ string_of_int (in_channel_length ic));
  close_in ic;
  (* Straight from a pipe, where add_channel has to keep reading. *)
  let b = Buffer.create 16 in
  show "stdin add_channel" (fun () ->
    (try Buffer.add_channel b stdin 1000000; "ok"
     with End_of_file -> "End_of_file")
    ^ " len " ^ string_of_int (Buffer.length b)
    ^ " digest " ^ Digest.to_hex (Digest.string (Buffer.contents b)))
