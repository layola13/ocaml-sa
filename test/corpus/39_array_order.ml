let log = ref ""
let t n v = log := !log ^ n; v
let flush () = print_endline !log; log := ""
let bad f =
  try f (); print_endline "ok"
  with Invalid_argument s -> print_endline ("Invalid_argument " ^ s)
let () =
  let a = [|t "0" 0; t "1" 1; t "2" 2|] in flush ();
  ignore ((t "a" a).(t "i" 1)); flush ();
  (t "a" a).(t "i" 0) <- t "v" 9; flush ();
  ignore (Array.make (t "n" 2) (t "v" 0)); flush ();
  ignore (Array.init (t "n" 2) (t "f" (fun i -> i))); flush ();
  ignore (Array.sub (t "a" a) (t "o" 0) (t "n" 1)); flush ();
  Array.fill (t "a" a) (t "o" 0) (t "n" 1) (t "v" 5); flush ();
  Array.blit (t "s" a) (t "1" 0) (t "d" a) (t "2" 1) (t "n" 1); flush ();
  ignore (Array.append (t "a" a) (t "b" a)); flush ();
  (* every bounds message, probed per primitive on stock *)
  bad (fun () -> ignore a.(3));
  bad (fun () -> ignore a.(-1));
  bad (fun () -> a.(5) <- (print_endline "value ran"; 1));
  bad (fun () -> ignore (Array.get a 9));
  bad (fun () -> ignore (Array.make (-1) 0));
  bad (fun () -> ignore (Array.make max_int 0));
  bad (fun () -> ignore (Array.init (-1) (fun i -> print_endline "f ran"; i)));
  bad (fun () -> ignore (Array.init max_int (fun i -> print_endline "f0 ran"; i)));
  bad (fun () -> ignore (Array.sub a 1 3));
  bad (fun () -> ignore (Array.sub a max_int max_int));
  bad (fun () -> ignore (Array.sub a 0 (-1)));
  bad (fun () -> Array.fill a 0 4 0);
  bad (fun () -> Array.blit a 0 a 0 4);
  bad (fun () -> Array.blit a 0 a 0 (-1));
  bad (fun () -> ignore (Array.make_matrix (-1) 2 0));
  bad (fun () -> ignore (Array.make_matrix 2 (-1) 0));
  (* a failed set leaves the array alone *)
  print_int (a.(0) * 100 + a.(1) * 10 + a.(2)); print_newline ()
