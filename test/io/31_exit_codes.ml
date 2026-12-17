(* exit with whatever code argv says, including the ones the
   operating system wraps. The handlers run and the buffers flush on
   every one of them, and nothing after exit runs at all. *)
let () =
  let oc = open_out_bin "f" in
  output_string oc "buffered at exit\n";
  at_exit (fun () -> print_string "handler\n");
  print_string ("exiting " ^ Sys.argv.(1) ^ "\n");
  exit (int_of_string Sys.argv.(1));
  print_endline "unreachable"
