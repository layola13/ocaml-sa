(* One write to a closed out channel per run, chosen by argv, so a
   crash in one operation cannot hide the others. Stock answers
   every one of them with Sys_error "Bad file descriptor": closing
   leaves the buffer looking exactly full, which is what sends the
   next write to the dead descriptor. *)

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
  let oc = open_out_bin "g" in output_string oc "abc"; close_out oc;
  print_endline ("pos closed " ^ string_of_int (pos_out oc));
  (match Sys.argv.(1) with
   | "char" -> show "char" (fun () -> output_char oc 'x'; "ok")
   | "string" -> show "string" (fun () -> output_string oc "x"; "ok")
   | "bytes" -> show "bytes" (fun () -> output_bytes oc (Bytes.of_string "x"); "ok")
   | "byte" -> show "byte" (fun () -> output_byte oc 65; "ok")
   | "binary_int" -> show "binary_int" (fun () -> output_binary_int oc 1; "ok")
   | "unbuffered" ->
       Out_channel.set_buffered oc false;
       show "unbuffered char" (fun () -> output_char oc 'x'; "ok")
   | "char-then-string" ->
       show "char" (fun () -> output_char oc 'x'; "ok");
       show "string" (fun () -> output_string oc "x"; "ok")
   | "seek-1" ->
       (* Seeking a live channel to -1 fakes success, because the
          failed lseek answers -1. A closed one is Bad file
          descriptor in stock, not the same trick twice. *)
       show "seek_out -1" (fun () -> seek_out oc (-1); "ok")
   | "recycled" ->
       (* The descriptor number gets reused by the next open; the
          old channel must stay dead rather than write into the new
          file. *)
       let oc2 = open_out_bin "h" in
       output_string oc2 "fresh";
       show "old channel" (fun () -> output_string oc "x"; "ok");
       close_out oc2
   | other -> print_endline ("unknown mode " ^ other));
  show "flush after" (fun () -> flush oc; "ok");
  show "pos after" (fun () -> string_of_int (pos_out oc));
  print_endline "survived"
