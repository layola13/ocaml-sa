(* Writing to a fifo whose reader has gone. Plain Stdlib does not
   ignore SIGPIPE -- that is the Unix library's doing -- so stock
   dies by the signal at the flush, with whatever stdout had already
   been flushed. The harness compares the signal itself, since a
   negative exit code is part of the reading. *)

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
  let _ = Sys.command "mkfifo p" in
  let ic = open_in_gen [Open_rdonly; Open_nonblock] 0 "p" in
  let oc = open_out_bin "p" in
  output_string oc "anyone there?\n"; flush oc;
  show "read it" (fun () -> input_line ic);
  close_in ic;
  output_string oc "too late";
  show "flush to nobody" (fun () -> flush oc; "ok");
  show "flush again" (fun () -> flush oc; "ok");
  close_out_noerr oc;
  print_endline "still alive"
