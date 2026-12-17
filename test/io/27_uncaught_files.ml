(* An uncaught exception still runs the exit handlers and flushes
   everything: the file nobody closed, the buffered stdout and the
   buffered stderr all arrive, and the fatal error message joins
   stderr after them. Exit code 2, as stock has it. *)
let () =
  let oc = open_out_bin "unclosed" in
  output_string oc "written but never closed\n";
  let oc2 = open_out_bin "also-unclosed" in
  for _ = 1 to 70000 do output_char oc2 'q' done;
  at_exit (fun () ->
    let h = open_out_bin "from-handler" in
    output_string h "handler ran\n"; close_out h;
    print_string "handler stdout\n");
  print_string "stdout before the crash\n";
  output_string stderr "stderr before the crash\n";
  output_string oc "and a little more\n";
  failwith "boom"
