(* /dev/full refuses every write with ENOSPC. The buffer keeps what
   the kernel would not take, so flushing again raises again, and a
   close_out whose flush fails has not closed anything -- it raises
   the same way the second time. close_out_noerr and flush_all are
   the ones that swallow it, and flush_all must not let a full
   channel keep the others from flushing. *)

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
  let n = in_channel_length ic in close_in ic; n
let () =
  let oc = open_out_bin "/dev/full" in
  output_string oc "hello";
  show "pos buffered" (fun () -> string_of_int (pos_out oc));
  show "flush" (fun () -> flush oc; "ok");
  show "pos after failed flush" (fun () -> string_of_int (pos_out oc));
  show "flush again" (fun () -> flush oc; "ok");
  show "close" (fun () -> close_out oc; "ok");
  show "close again" (fun () -> close_out oc; "ok");
  show "close_noerr" (fun () -> close_out_noerr oc; "ok");
  show "flush after noerr" (fun () -> flush oc; "ok");
  let oc = open_out_bin "/dev/full" in
  show "empty flush" (fun () -> flush oc; "ok");
  show "empty close" (fun () -> close_out oc; "ok");
  let oc = open_out_bin "/dev/full" in
  show "65536 string" (fun () -> output_string oc (String.make 65536 'x'); "ok");
  show "pos" (fun () -> string_of_int (pos_out oc));
  show "char on full buffer" (fun () -> output_char oc 'y'; "ok");
  show "empty string" (fun () -> output_string oc ""; "ok");
  close_out_noerr oc;
  (* flush_all with a full channel between two honest ones. *)
  let a = open_out_bin "a" in output_string a "aaa";
  let full = open_out_bin "/dev/full" in output_string full "nope";
  let b = open_out_bin "b" in output_string b "bbbb";
  show "flush_all" (fun () -> flush_all (); "ok");
  print_endline ("a on disk " ^ string_of_int (on_disk "a")
                 ^ " b on disk " ^ string_of_int (on_disk "b"));
  close_out a; close_out b; close_out_noerr full;
  (* Reading /dev/full is just zeros, like /dev/zero. *)
  let ic = open_in_bin "/dev/full" in
  show "read full" (fun () -> "[" ^ String.escaped (really_input_string ic 4) ^ "]");
  close_in ic;
  let ic = open_in_bin "/dev/zero" in
  show "zero length" (fun () -> string_of_int (in_channel_length ic));
  show "read zero" (fun () -> string_of_int (input ic (Bytes.create 100) 0 100));
  close_in ic
