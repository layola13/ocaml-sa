(* do_at_exit by hand, mid-program. It runs the chain and flushes
   everything, and the program carries on with a clean chain: the
   old handlers do not run a second time at the real end, and a
   channel opened before it is still perfectly usable after. *)
let () =
  let oc = open_out_bin "f" in
  output_string oc "before\n";
  at_exit (fun () -> print_string "early handler\n");
  print_string "main before do_at_exit\n";
  do_at_exit ();
  print_endline "main after";
  output_string oc "after\n";
  let ic = open_in_bin "f" in
  print_endline ("f on disk now " ^ string_of_int (in_channel_length ic));
  close_in ic;
  at_exit (fun () -> print_string "late handler\n");
  do_at_exit ();
  do_at_exit ();
  print_string "the end\n"
