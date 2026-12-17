(* The IO exceptions left uncaught, one per run. The message shape
   on stderr and the exit code are the comparison, along with the
   buffered stdout that must not be lost on the way out. *)
let () =
  print_string "buffered stdout\n";
  (match Sys.argv.(1) with
   | "sys_error" ->
       let ic = open_in "definitely/missing" in close_in ic
   | "sys_error_nul" ->
       let ic = open_in "ab\000cd" in close_in ic
   | "eof" ->
       let oc = open_out_bin "f" in output_string oc "x"; close_out oc;
       let ic = open_in_bin "f" in
       let _ = input_line ic in
       let _ = input_line ic in
       ()
   | "blocked" ->
       let _ = Sys.command "mkfifo p" in
       let ic = open_in_gen [Open_rdonly; Open_nonblock] 0 "p" in
       let oc = open_out_bin "p" in
       let _ = input_byte ic in
       close_out oc
   | "invalid" ->
       let ic = open_in_bin "/dev/null" in
       let _ = input ic (Bytes.create 4) 3 2 in
       ()
   | "not_found" -> let _ = Sys.getenv "OCAML_SA_DEFINITELY_UNSET" in ()
   | "failure_nul" -> failwith "before\000after"
   | "failure_quotes" -> failwith "say \"hi\" \\ back"
   | "failure_control" -> failwith "a\tb\001c\255d\nsecond line"
   | other -> print_endline ("unknown " ^ other));
  print_endline "unreachable"
