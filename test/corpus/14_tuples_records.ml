type point = { x : int; y : int }
type person = { name_len : int; mutable age : int; pos : point }
type only = { only : int } [@@unboxed]
let swap (a, b) = (b, a)
let add3 (a, b, c) d = a + b + c + d
let dist2 { x; y } = x * x + y * y
let () =
  let (a, b) = swap (3, 7) in
  print_int (a * 10 + b); print_newline ();
  print_int (add3 (1, 2, 3) 4); print_newline ();
  let p = { x = 3; y = 4 } in
  print_int (dist2 p + p.x); print_newline ();
  let q = { p with x = 10 } in
  print_int (p.x * 100 + q.x * 10 + q.y); print_newline ();
  let who = { name_len = 5; age = 30; pos = { x = 1; y = 2 } } in
  who.age <- who.age + 1;
  print_int (who.age + who.pos.y + who.name_len); print_newline ();
  let o = { only = 41 } in
  print_int (o.only + 1); print_newline ();
  print_int (fst (8, 9) * 10 + snd (8, 9)); print_newline ();
  let nested = ((1, 2), (3, (4, 5))) in
  let ((a, _), (_, (_, e))) = nested in
  print_int (a * 10 + e); print_newline ()
