let rec sum_to n acc = if n = 0 then acc else sum_to (n - 1) (acc + n)
let rec gcd a b = if b = 0 then a else gcd b (a mod b)
let rec pow b e = if e = 0 then 1 else b * pow b (e - 1)
let () =
  print_int (sum_to 1000000 0); print_newline ();
  print_int (gcd 1071 462); print_newline ();
  print_int (pow 2 40); print_newline ()
