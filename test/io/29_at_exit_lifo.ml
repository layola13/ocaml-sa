(* Exit handlers run last-registered first, and handlers can do
   real file IO, including writing to a file the main program left
   open. A handler that registers another one mid-chain is its own
   case, 34_at_exit_late. *)
let note s =
  let oc = open_out_gen [Open_append; Open_creat] 0o666 "order" in
  output_string oc (s ^ "\n"); close_out oc
let () =
  let oc = open_out_bin "main-file" in
  output_string oc "main wrote this\n";
  at_exit (fun () -> note "first registered"; print_string "handler 1\n");
  at_exit (fun () -> note "second"; output_string oc "handler 2 appended\n");
  at_exit (fun () ->
    note "third";
    print_string "handler 3\n");
  print_string "main done\n";
  note "main"
