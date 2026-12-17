let counter () = ref 0
let bump r = r := !r + 1; !r
type cell = { mutable v : int }
let () =
  let a = counter () in
  let b = a in
  print_int (bump a + bump b * 10 + !a * 100); print_newline ();
  let cells = [ref 1; ref 2; ref 3] in
  (match cells with r :: _ -> r := 10 | [] -> ());
  print_int (match cells with r :: s :: _ -> !r * 10 + !s | _ -> 0); print_newline ();
  let c = { v = 1 } in
  let d = c in
  d.v <- 42;
  print_int c.v; print_newline ();
  (* a ref of a list, grown in a loop *)
  let acc = ref [] in
  for i = 1 to 5 do acc := i :: !acc done;
  print_int (match !acc with h :: _ -> h | [] -> 0); print_newline ();
  incr a; decr a; incr a;
  print_int !a; print_newline ()
