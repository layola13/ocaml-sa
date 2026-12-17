(* Registering a handler from inside a handler. Stock takes the
   chain as it stood when do_at_exit started, so the late handler
   never runs -- not in this pass, and there is no later one at the
   end of the program. The explicit do_at_exit variant asks whether
   a late handler at least survives to the real end. *)
let note s =
  let oc = open_out_gen [Open_append; Open_creat] 0o666 "order" in
  output_string oc (s ^ "\n"); close_out oc
let () =
  at_exit (fun () -> note "first"; print_string "handler 1\n");
  at_exit (fun () ->
    note "second";
    at_exit (fun () -> note "late"; print_string "late handler\n");
    print_string "handler 2\n");
  (match Sys.argv.(1) with
   | "end" -> print_string "main done\n"
   | "explicit" ->
       do_at_exit ();
       print_endline "main after do_at_exit";
       note "main continues"
   | other -> print_endline ("unknown " ^ other))
