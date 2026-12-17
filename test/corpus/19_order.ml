(* 4.14.1 evaluates fields, arguments and operands right to left *)
let p n = print_int n; n
type r = { a : int; b : int }
let f a b c = a + b + c
let () =
  let _ = (p 1, p 2, p 3) in print_newline ();
  let _ = [p 1; p 2; p 3] in print_newline ();
  let _ = { a = p 1; b = p 2 } in print_newline ();
  let _ = f (p 1) (p 2) (p 3) in print_newline ();
  let _ = p 1 + p 2 in print_newline ();
  let _ = Some (p 1, p 2) in print_newline ();
  for i = p 1 to p 2 do ignore i done; print_newline ()
