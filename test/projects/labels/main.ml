let () =
  print_int (Geom.area ~w:6 ()); print_newline ();
  print_int (Geom.area ~h:7 ~w:6 ()); print_newline ();
  let p = Geom.scale ~x:9 in
  print_int (p ~factor:3); print_newline ();
  let c = Geom.counter ~start:100 () in
  print_int (c ~step:1 ()); print_int (c ~step:10 ()); print_newline ();
  let open Geom in
  print_int (area ~w:2 ~h:3 ()); print_newline ();
  print_int (Fun.protect ~finally:(fun () -> print_string " fin;") (fun () -> Geom.area ~w:5 ()));
  print_newline ()
