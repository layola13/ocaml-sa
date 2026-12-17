let () =
  print_string "hello, ";
  print_endline ("ocaml" ^ "-" ^ "sa");
  print_endline "tab\there \"quoted\" back\\slash";
  print_endline "中文也行";
  print_int 0; print_newline ()
