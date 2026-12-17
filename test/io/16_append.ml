(* Append mode starts pos_out at 0 however long the file is, because
   the descriptor's own offset is 0 until a write moves it, and the
   channel never learns where the kernel really put the bytes.
   Seeking an append channel does not stop the next write going to
   the end either. *)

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

let content name =
  let ic = open_in_bin name in
  let s = really_input_string ic (in_channel_length ic) in
  close_in ic; s
let () =
  let oc = open_out_bin "f" in output_string oc "0123456789"; close_out oc;
  let oc = open_out_gen [Open_wronly; Open_append; Open_binary] 0o666 "f" in
  show "pos at open" (fun () -> string_of_int (pos_out oc)
                                ^ " len " ^ string_of_int (out_channel_length oc));
  output_string oc "XY";
  show "pos buffered" (fun () -> string_of_int (pos_out oc));
  flush oc;
  show "pos flushed" (fun () -> string_of_int (pos_out oc)
                                ^ " len " ^ string_of_int (out_channel_length oc));
  seek_out oc 0;
  output_string oc "Z"; flush oc;
  show "after seek 0 and write" (fun () ->
    string_of_int (pos_out oc) ^ " content " ^ content "f");
  close_out oc;
  let oc = open_out_gen [Open_append; Open_creat] 0o640 "fresh" in
  show "append creates" (fun () -> string_of_int (pos_out oc));
  output_string oc "made"; close_out oc;
  (* Two append channels at once, interleaved flushes: the kernel
     serialises them, so the file is the flush order. *)
  let a = open_out_gen [Open_append] 0o666 "f" in
  let b = open_out_gen [Open_append] 0o666 "f" in
  output_string a "a1"; output_string b "b1";
  flush b; flush a;
  output_string a "a2"; output_string b "b2";
  close_out a; close_out b;
  show "interleaved" (fun () -> content "f")
