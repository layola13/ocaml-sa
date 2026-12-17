let () =
  print_int (0xFF land 0x0F); print_newline ();
  print_int (1 lsl 62); print_newline ();
  print_int ((-1) lsr 1); print_newline ();
  print_int ((-256) asr 4); print_newline ();
  print_int (lnot 0); print_newline ();
  print_int (5 lor 2 lxor 1); print_newline ()
