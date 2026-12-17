(* When bytes actually reach the disk, observed from inside the
   program by opening the file again and asking its length (and
   once through a child wc, so the answer does not depend on our
   own channels agreeing with themselves).

   output_char and putblock disagree at the boundary, and both
   behaviours are stock's: 65536 single characters fill the buffer
   exactly and land nothing, the next character pushes all 65536
   out; a 65536-byte output_string flushes the moment it fills the
   buffer. A string bigger than the buffer never bypasses it. *)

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

let on_disk name =
  let ic = open_in_bin name in
  let n = in_channel_length ic in
  close_in ic; n
let report label oc name =
  print_endline (label ^ " disk " ^ string_of_int (on_disk name)
                 ^ " pos " ^ string_of_int (pos_out oc))
let () =
  let oc = open_out_bin "chars" in
  for _ = 1 to 65535 do output_char oc 'a' done;
  report "65535 chars" oc "chars";
  output_char oc 'a';
  report "65536 chars" oc "chars";
  let _ = Sys.command "printf 'wc says '; wc -c < chars" in
  output_char oc 'b';
  report "one more char" oc "chars";
  let _ = Sys.command "printf 'wc says '; wc -c < chars" in
  flush oc;
  report "after flush" oc "chars";
  close_out oc;
  let oc = open_out_bin "blocks" in
  output_string oc (String.make 65535 'c');
  report "65535 string" oc "blocks";
  output_string oc "d";
  report "filled exactly by string" oc "blocks";
  output_string oc (String.make 65536 'e');
  report "65536 string" oc "blocks";
  output_string oc (String.make 100000 'f');
  report "100000 string" oc "blocks";
  output_string oc "";
  output_bytes oc (Bytes.create 0);
  report "empty writes" oc "blocks";
  close_out oc;
  print_endline ("blocks final " ^ string_of_int (on_disk "blocks"));
  (* A full buffer met by the other kind of write. *)
  let oc = open_out_bin "mixed" in
  output_string oc (String.make 65535 'g');
  output_char oc 'h';
  report "string then char to full" oc "mixed";
  output_string oc "";
  report "empty string on full" oc "mixed";
  output_string oc "i";
  report "string on full" oc "mixed";
  close_out oc;
  let oc = open_out_bin "mixed2" in
  for _ = 1 to 65536 do output_char oc 'j' done;
  output_bytes oc (Bytes.of_string "kl");
  report "chars to full then bytes" oc "mixed2";
  close_out oc;
  (* output_binary_int does not flush when the int fills the buffer
     exactly. *)
  let oc = open_out_bin "binint" in
  output_string oc (String.make 65532 'm');
  output_binary_int oc 0x01020304;
  report "binary int fills exactly" oc "binint";
  output_char oc 'n';
  report "char after" oc "binint";
  close_out oc;
  (* The same int with only three bytes left in the buffer lives in
     22_binary_int_boundary, because ours gets it wrong there and
     one known failure should not be able to hide a new one here. *)
  (* output_byte wraps, and the substring operations check bounds
     before anything is written. *)
  let oc = open_out_bin "bytes" in
  List.iter (output_byte oc) [ 0; 65; 255; 256; 300; -1; -256 ];
  output oc (Bytes.of_string "0123456789") 3 4;
  output_substring oc "abcdefghij" 0 10;
  output_substring oc "abc" 3 0;
  show "output past end" (fun () -> output oc (Bytes.create 4) 3 2; "ok");
  show "output negative ofs" (fun () -> output oc (Bytes.create 4) (-1) 1; "ok");
  show "output negative len" (fun () -> output oc (Bytes.create 4) 0 (-1); "ok");
  show "substring past end" (fun () -> output_substring oc "abc" 2 2; "ok");
  show "substring ofs past" (fun () -> output_substring oc "abc" 4 0; "ok");
  report "bytes before close" oc "bytes";
  close_out oc
