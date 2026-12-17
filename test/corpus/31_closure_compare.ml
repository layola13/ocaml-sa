let p n = print_int n; print_newline ()
let b v = p (if v then 1 else 0)
let f x = x + 1
let eq a c = a = c
let () =
  (* A closure against an immediate orders normally in stock, and a
     comparison that decides on an earlier field never reaches the
     function. Comparing two closures themselves is the deviation
     test, because stock raises Invalid_argument. *)
  b (eq [f] []);
  p (compare (Some f) None);
  p (compare None (Some f));
  b ((1, f) < (2, f));
  b (f == f);
  let g = f in b (f == g)
