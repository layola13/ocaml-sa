let rec even n = if n = 0 then true else odd (n - 1)
and odd n = if n = 0 then false else even (n - 1)
let () =
  if even 100 then print_endline "even" else print_endline "odd";
  if odd 7 then print_endline "seven is odd"
