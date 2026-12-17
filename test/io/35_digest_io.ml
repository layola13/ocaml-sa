(* Digest over channels and files. A negative length means the rest
   of the channel, and the position afterwards is the surprise: the
   digest reads through the buffer without the channel position
   following it, so pos_in still says where the program left it even
   though the descriptor is at the end. A length past the end is
   End_of_file with the bytes consumed. *)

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
  let oc = open_out_bin "small" in output_string oc "abc"; close_out oc;
  let oc = open_out_bin "empty" in close_out oc;
  show "file" (fun () -> Digest.to_hex (Digest.file "data"));
  show "file small" (fun () -> Digest.to_hex (Digest.file "small"));
  show "file empty" (fun () -> Digest.to_hex (Digest.file "empty"));
  show "file missing" (fun () -> Digest.to_hex (Digest.file "nosuch"));
  Sys.mkdir "adir" 0o755;
  show "file dir" (fun () -> Digest.to_hex (Digest.file "adir"));
  show "file dev null" (fun () -> Digest.to_hex (Digest.file "/dev/null"));
  let ic = open_in_bin "data" in
  show "channel -1" (fun () -> Digest.to_hex (Digest.channel ic (-1))
                               ^ " pos " ^ string_of_int (pos_in ic));
  show "channel -1 again" (fun () -> Digest.to_hex (Digest.channel ic (-1)));
  show "read after" (fun () -> string_of_int (input_byte ic));
  close_in ic;
  let ic = open_in_bin "data" in
  show "channel 0" (fun () -> Digest.to_hex (Digest.channel ic 0)
                              ^ " pos " ^ string_of_int (pos_in ic));
  show "channel 10" (fun () -> Digest.to_hex (Digest.channel ic 10)
                               ^ " pos " ^ string_of_int (pos_in ic));
  show "byte after 10" (fun () -> string_of_int (input_byte ic)
                                  ^ " pos " ^ string_of_int (pos_in ic));
  show "channel 65536" (fun () -> Digest.to_hex (Digest.channel ic 65536)
                                  ^ " pos " ^ string_of_int (pos_in ic));
  show "channel rest" (fun () -> Digest.to_hex (Digest.channel ic (-1))
                                 ^ " pos " ^ string_of_int (pos_in ic));
  close_in ic;
  let ic = open_in_bin "data" in
  let _ = really_input_string ic 70000 in
  show "channel -1 partial" (fun () ->
    Digest.to_hex (Digest.channel ic (-1)) ^ " pos " ^ string_of_int (pos_in ic));
  close_in ic;
  let ic = open_in_bin "small" in
  show "channel too much" (fun () -> Digest.to_hex (Digest.channel ic 100));
  show "pos after short" (fun () -> string_of_int (pos_in ic));
  close_in ic;
  let ic = open_in_bin "small" in
  show "channel -5" (fun () -> Digest.to_hex (Digest.channel ic (-5)));
  close_in ic;
  let ic = open_in_bin "small" in close_in ic;
  show "channel closed 0" (fun () -> Digest.to_hex (Digest.channel ic 0));
  show "channel closed -1" (fun () -> Digest.to_hex (Digest.channel ic (-1)));
  show "channel closed 1" (fun () -> Digest.to_hex (Digest.channel ic 1));
  (* output and input move a raw sixteen bytes, no hex anywhere. *)
  let oc = open_out_bin "digests" in
  Digest.output oc (Digest.string "abc");
  Digest.output oc (Digest.file "data");
  output_string oc "trailer";
  close_out oc;
  let ic = open_in_bin "digests" in
  show "input 1" (fun () -> Digest.to_hex (Digest.input ic)
                            ^ " pos " ^ string_of_int (pos_in ic));
  show "input 2" (fun () -> Digest.to_hex (Digest.input ic));
  show "input trailer as digest" (fun () -> Digest.to_hex (Digest.input ic));
  show "pos" (fun () -> string_of_int (pos_in ic));
  close_in ic;
  let ic = open_in_bin "empty" in
  show "input empty" (fun () -> Digest.to_hex (Digest.input ic));
  close_in ic;
  (* Digesting stdin is the channel case with a pipe under it. *)
  show "stdin digest" (fun () -> Digest.to_hex (Digest.channel stdin (-1))
                                 ^ " pos " ^ string_of_int (pos_in stdin))
