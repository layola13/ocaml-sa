let classify n =
  if n < 0 then -1 else if n = 0 then 0 else if n < 10 then 1 else 2
let rec show n =
  if n > 3 then ()
  else (print_int (classify (n * n - 5)); print_string " "; show (n + 1))
let () = show 0; print_newline ()
