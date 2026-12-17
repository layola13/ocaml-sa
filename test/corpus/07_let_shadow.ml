let f x =
  let x = x + 1 in
  let y = x * 10 in
  let x = y - 1 in
  x
let g a b c = a * 100 + b * 10 + c
let () =
  print_int (f 4); print_newline ();
  print_int (g 1 2 3); print_newline ();
  let z = 5 in print_int (let z = z + 1 in z * z); print_newline ()
