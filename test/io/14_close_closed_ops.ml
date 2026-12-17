(* Closing twice is silent, and so is flushing a closed channel.
   Everything else meets the dead descriptor and comes back Bad file
   descriptor, zero-length operations excepted because they never
   reach it. The positions after close are stock's garbage values --
   pos_out answers the offset plus a whole buffer -- and seeking a
   closed input channel inside its old window still fakes success,
   because that path is arithmetic and never asks the kernel. *)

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
  let oc = open_out_bin "f" in output_string oc "0123456789"; close_out oc;
  let ic = open_in_bin "f" in
  let _ = really_input_string ic 4 in
  close_in ic;
  show "close_in twice" (fun () -> close_in ic; "ok");
  show "close_in_noerr" (fun () -> close_in_noerr ic; "ok");
  show "pos_in closed" (fun () -> string_of_int (pos_in ic));
  show "input 0 closed" (fun () -> string_of_int (input ic (Bytes.create 4) 0 0));
  show "really 0 closed" (fun () -> really_input ic (Bytes.create 4) 0 0; "ok");
  show "input closed" (fun () -> string_of_int (input ic (Bytes.create 4) 0 4));
  show "char closed" (fun () -> String.make 1 (input_char ic));
  show "line closed" (fun () -> input_line ic);
  show "binary_int closed" (fun () -> string_of_int (input_binary_int ic));
  show "length closed" (fun () -> string_of_int (in_channel_length ic));
  show "seek_in closed in window" (fun () ->
    seek_in ic 5; "ok, pos " ^ string_of_int (pos_in ic));
  show "read after that" (fun () -> string_of_int (input_byte ic));
  show "seek_in closed outside" (fun () -> seek_in ic 100; "ok");
  show "seek_in closed -1" (fun () ->
    seek_in ic (-1); "ok, pos " ^ string_of_int (pos_in ic));
  let oc = open_out_bin "g" in output_string oc "abc"; close_out oc;
  show "close_out twice" (fun () -> close_out oc; "ok");
  show "close_out_noerr" (fun () -> close_out_noerr oc; "ok");
  show "flush closed" (fun () -> flush oc; "ok");
  show "pos_out closed" (fun () -> string_of_int (pos_out oc));
  show "empty string closed" (fun () ->
    output_string oc ""; "ok, pos " ^ string_of_int (pos_out oc));
  show "empty bytes closed" (fun () -> output oc (Bytes.create 4) 0 0; "ok");
  (* Actually writing to a closed out channel lives in
     23_closed_out_writes, one variant per operation, because ours
     does not survive it and a crash here would take the rest of
     this case's readings with it. *)
  show "length closed" (fun () -> string_of_int (out_channel_length oc));
  show "seek_out closed" (fun () -> seek_out oc 0; "ok");
  show "flush closed again" (fun () -> flush oc; "ok");
  show "close_out thrice" (fun () -> close_out oc; "ok");
  (* close_out_noerr on a live channel still flushes what it can. *)
  let oc = open_out_bin "h" in output_string oc "kept"; close_out_noerr oc;
  show "noerr kept bytes" (fun () ->
    let ic = open_in_bin "h" in
    let s = really_input_string ic (in_channel_length ic) in close_in ic; s);
  (* Reopening after close gets a fresh channel, and the old one
     stays dead even though the descriptor number may be recycled. *)
  let oc2 = open_out_bin "g" in output_string oc2 "fresh"; close_out oc2;
  show "old pos" (fun () -> string_of_int (pos_out oc))
