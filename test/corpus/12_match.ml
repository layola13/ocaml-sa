let rec sum n acc = match n with 0 -> acc | n -> sum (n - 1) (acc + n)
let bucket = function
  | 0 -> 0
  | 1 | 2 | 3 -> 1
  | n when n < 10 -> 2
  | n when n < 100 -> 3
  | _ -> 4
let describe b = match b with true -> 1 | false -> 0
let letter c = match c with 'a' .. 'z' -> 1 | 'A' .. 'Z' -> 2 | _ -> 0
let aliased n = match n with 0 as z -> z + 5 | n -> n
let () =
  print_int (sum 1000000 0); print_newline ();
  print_int (bucket 0 + bucket 2 * 10 + bucket 9 * 100 + bucket 50 * 1000
             + bucket 500 * 10000); print_newline ();
  print_int (describe true + describe false); print_newline ();
  print_int (letter 'q' + letter 'Q' * 10 + letter '7' * 100); print_newline ();
  print_int (aliased 0 + aliased 3); print_newline ();
  print_int (match 2 + 3 with 5 -> 50 | _ -> 0); print_newline ()
