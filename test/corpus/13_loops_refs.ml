let () =
  let total = ref 0 in
  for i = 1 to 100 do total := !total + i done;
  print_int !total; print_newline ();
  let c = ref 0 in
  let acc = ref 1 in
  while !c < 10 do incr c; acc := !acc * 2 done;
  print_int !acc; print_newline ();
  decr c; print_int !c; print_newline ();
  for i = 3 downto 1 do print_int i done;
  print_newline ();
  for i = 5 to 3 do print_endline "never up" done;
  for i = 3 downto 5 do print_endline "never down" done;
  let edge = ref 0 in
  for i = max_int - 1 to max_int do incr edge; ignore i done;
  print_int !edge; print_newline ();
  let nested = ref 0 in
  for i = 1 to 4 do for j = 1 to i do nested := !nested + j done done;
  print_int !nested; print_newline ();
  assert (!total = 5050 && !acc = 1024);
  print_endline "loops ok"
