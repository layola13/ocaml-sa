let () =
  let ic = Unix.open_process_in "echo one; echo two; exit 5" in
  Printf.printf "pid>0 %b\n" (Unix.process_in_pid ic > 0);
  print_endline (input_line ic);
  print_endline (input_line ic);
  (match Unix.close_process_in ic with Unix.WEXITED c -> Printf.printf "code %d\n" c | _ -> print_endline "sig");
  let ic, oc = Unix.open_process_args "/bin/cat" [|"/bin/cat"|] in
  output_string oc "echoed\n"; flush oc;
  print_endline (input_line ic);
  (match Unix.close_process (ic, oc) with Unix.WEXITED c -> Printf.printf "cat %d\n" c | _ -> print_endline "sig");
  let ic, oc, ec = Unix.open_process_full "echo O; echo E 1>&2; cat" (Unix.environment ()) in
  output_string oc "through\n"; flush oc;
  print_endline (input_line ic);
  print_endline (input_line ic);
  print_endline (input_line ec);
  ignore (Unix.close_process_full (ic, oc, ec));
  print_endline "done"
