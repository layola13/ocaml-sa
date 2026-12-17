module Ints = Table.Make (Ordered.Int)
module Strs = Table.Make (Ordered.Str)
module Ints2 = Table.Make (Ordered.Int)
let () =
  let m = Ints.add 1 "a" (Ints.add 2 "b" Ints.empty) in
  print_string (Ints.find 2 m);
  print_string (Ints.keys m);
  print_newline ();
  let s = Strs.add "x" 3 Strs.empty in
  print_int (Strs.find "x" s);
  print_string " ";
  print_int (Ints.fresh ());
  print_int (Ints.fresh ());
  print_int (Ints2.fresh ());
  print_newline ()
