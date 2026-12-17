(* Calling exit from inside an exit handler, and raising from one
   during an uncaught exception's cleanup. Both ask how many passes
   the chain gets and which exit code wins. *)
let note s =
  let oc = open_out_gen [Open_append; Open_creat] 0o666 "order" in
  output_string oc (s ^ "\n"); close_out oc
let () =
  (match Sys.argv.(1) with
   | "exit-in-handler" ->
       at_exit (fun () -> note "A");
       at_exit (fun () -> note "exiting"; exit 9);
       at_exit (fun () -> note "C");
       print_string "main\n";
       exit 3
   | "exit-in-handler-end" ->
       at_exit (fun () -> note "A");
       at_exit (fun () -> note "exiting"; exit 9);
       print_string "main\n"
   | "raise-during-uncaught" ->
       at_exit (fun () -> note "A");
       at_exit (fun () -> note "raiser"; failwith "handler");
       print_string "main\n";
       failwith "original"
   | "command-in-handler" ->
       at_exit (fun () ->
         let c = Sys.command "printf 'child in handler\\n' > child.txt" in
         note ("command " ^ string_of_int c));
       print_string "main\n"
   | other -> print_endline ("unknown " ^ other))
