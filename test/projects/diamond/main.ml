let () =
  print_endline "main init";
  print_int Left.mine; print_char ' '; print_int Right.mine; print_char ' ';
  print_int (Right.score (Left.make 40)); print_newline ();
  (try raise (Base.Boom (Base.next ())) with Base.Boom n -> print_int n);
  print_newline ()
