(* Ordinary positioning. Length does not flush, so buffered bytes
   are invisible to it; seeking within the buffered window is just
   arithmetic, seeking outside it refills; writing past the end
   leaves a hole of zeros that the tree comparison checks byte for
   byte. LargeFile is the same positions in int64 here, and gets
   its own multi-gigabyte case separately. *)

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
  let oc = open_out_bin "f" in
  output_string oc "0123456789";
  show "length unflushed" (fun () -> string_of_int (out_channel_length oc)
                                     ^ " pos " ^ string_of_int (pos_out oc));
  flush oc;
  show "length flushed" (fun () -> string_of_int (out_channel_length oc));
  seek_out oc 3;
  output_string oc "XYZ";
  show "overwrite pos" (fun () -> string_of_int (pos_out oc));
  flush oc;
  show "length after overwrite" (fun () -> string_of_int (out_channel_length oc));
  seek_out oc 20;
  output_string oc "end";
  close_out oc;
  let ic = open_in_bin "f" in
  show "content" (fun () -> "[" ^ String.escaped (really_input_string ic 23) ^ "]");
  show "pos" (fun () -> string_of_int (pos_in ic));
  seek_in ic 0;
  show "reread 4" (fun () -> really_input_string ic 4 ^ " pos " ^ string_of_int (pos_in ic));
  seek_in ic 2;
  show "back in window" (fun () -> really_input_string ic 4);
  seek_in ic 23;
  show "at exact eof" (fun () -> string_of_int (input_byte ic));
  seek_in ic 100;
  show "past eof pos" (fun () -> string_of_int (pos_in ic)
                                 ^ " len " ^ string_of_int (in_channel_length ic));
  show "read past eof" (fun () -> string_of_int (input_byte ic));
  show "line past eof" (fun () -> input_line ic);
  seek_in ic 20;
  show "tail" (fun () -> really_input_string ic 3);
  close_in ic;
  (* A window that is not the whole file. *)
  let oc = open_out_bin "big" in
  for i = 0 to 199999 do output_byte oc (i mod 251) done;
  close_out oc;
  let ic = open_in_bin "big" in
  let _ = really_input_string ic 70000 in
  show "pos 70000" (fun () -> string_of_int (pos_in ic));
  seek_in ic 65536;
  show "seek to window base" (fun () -> string_of_int (input_byte ic)
                                        ^ " pos " ^ string_of_int (pos_in ic));
  seek_in ic 65535;
  show "seek before window" (fun () -> string_of_int (input_byte ic)
                                       ^ " pos " ^ string_of_int (pos_in ic));
  seek_in ic 199999;
  show "last byte" (fun () -> string_of_int (input_byte ic));
  show "largefile in" (fun () ->
    LargeFile.seek_in ic 123456L;
    Int64.to_string (LargeFile.pos_in ic) ^ " byte "
    ^ string_of_int (input_byte ic) ^ " len "
    ^ Int64.to_string (LargeFile.in_channel_length ic));
  close_in ic;
  let oc = open_out_gen [Open_wronly; Open_binary] 0o666 "big" in
  show "largefile out" (fun () ->
    LargeFile.seek_out oc 1000L;
    output_string oc "patch";
    Int64.to_string (LargeFile.pos_out oc) ^ " len "
    ^ Int64.to_string (LargeFile.out_channel_length oc));
  close_out oc;
  let ic = open_in_bin "big" in
  seek_in ic 998;
  show "patched" (fun () -> "[" ^ String.escaped (really_input_string ic 9) ^ "]");
  close_in ic
