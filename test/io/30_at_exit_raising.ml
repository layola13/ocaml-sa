(* A handler that raises. The exception stops the chain where it
   stands; if it escapes, the uncaught path runs the handlers again
   and the ones that had not run yet still do, which is the second
   pass stock is known for. Catching it around exit leaves the
   remaining handlers for the real end of the program. *)
let note s =
  let oc = open_out_gen [Open_append; Open_creat] 0o666 "order" in
  output_string oc (s ^ "\n"); close_out oc
let setup () =
  at_exit (fun () -> note "A"; print_string "handler A\n");
  at_exit (fun () -> note "raiser"; failwith "handler failed");
  at_exit (fun () -> note "C"; print_string "handler C\n")
let () =
  setup ();
  (match Sys.argv.(1) with
   | "exit-uncaught" ->
       print_string "calling exit 5\n";
       exit 5
   | "end-uncaught" ->
       print_string "falling off the end\n"
   | "exit-caught" ->
       (try exit 5 with Failure s -> print_endline ("caught: " ^ s));
       print_string "still running\n";
       note "main continues"
   | "do-at-exit-caught" ->
       (try do_at_exit () with Failure s -> print_endline ("caught: " ^ s));
       print_string "after do_at_exit\n";
       note "main continues"
   | other -> print_endline ("unknown " ^ other))
