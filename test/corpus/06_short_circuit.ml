let boom x = print_endline "rhs ran"; x / 0 = 0
let () =
  if false && boom 1 then print_endline "bad1" else print_endline "and ok";
  if true || boom 1 then print_endline "or ok" else print_endline "bad2";
  if true && 1 < 2 then print_endline "both"
