(* Closing the standard channels themselves, one per run. The exit
   machinery flushes everything open, so what matters is whether a
   closed stdout stays quiet at the end, and what printing to it
   afterwards does. *)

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
  (match Sys.argv.(1) with
   | "stdout-clean" ->
       print_endline "before close";
       print_string "buffered at close\n";
       close_out stdout;
       let oc = open_out "evidence" in
       output_string oc "closed stdout and carried on\n"; close_out oc
   | "stdout-print" ->
       print_endline "before close";
       close_out stdout;
       let oc = open_out "evidence" in
       (try print_endline "after close";
            output_string oc "printing to closed stdout did not raise\n"
        with Sys_error s -> output_string oc ("Sys_error [" ^ s ^ "]\n"));
       close_out oc
   | "stderr" ->
       prerr_endline "stderr before";
       close_out stderr;
       print_endline "stdout still works";
       (try prerr_endline "stderr after"; print_endline "no raise"
        with Sys_error s -> print_endline ("Sys_error [" ^ s ^ "]"))
   | "stdin" ->
       show "read" (fun () -> input_line stdin);
       close_in stdin;
       show "read closed" (fun () -> input_line stdin);
       show "close again" (fun () -> close_in stdin; "ok")
   | "stdout-recycled" ->
       print_endline "before";
       close_out stdout;
       let oc = open_out "evidence" in
       output_string oc "new file, possibly the same descriptor\n";
       (try print_string "should not reach the file\n";
            flush stdout;
            output_string oc "closed stdout stayed quiet\n"
        with Sys_error s -> output_string oc ("Sys_error [" ^ s ^ "]\n"));
       close_out oc
   | other -> print_endline ("unknown " ^ other))
