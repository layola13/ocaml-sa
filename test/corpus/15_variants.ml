type t = A | B of int | C | D of int * int | E of { x : int; y : int }
type u = U of int [@@unboxed]
type shape = Circle of int | Rect of int * int | Nothing
let f = function
  | A -> 0 | B n -> n | C -> 2 | D (m, n) -> m * 100 + n
  | E { x; y } -> x * 10 + y
let either = function B n | D (n, _) -> n + 1000 | _ -> 7
let area = function Circle r -> 3 * r * r | Rect (w, h) -> w * h | Nothing -> 0
let classify = function
  | B n when n > 10 -> 1
  | B _ -> 2
  | D (m, n) when m = n -> 3
  | D _ -> 4
  | _ -> 5
let () =
  print_int (f A + f (B 5) * 10 + f C * 100); print_newline ();
  print_int (f (D (3, 4))); print_newline ();
  print_int (f (E { x = 6; y = 7 })); print_newline ();
  print_int (either (B 1) + either (D (2, 9)) + either A); print_newline ();
  print_int (area (Circle 10) + area (Rect (3, 4)) + area Nothing); print_newline ();
  print_int (classify (B 20) * 10000 + classify (B 1) * 1000
             + classify (D (2, 2)) * 100 + classify (D (2, 3)) * 10
             + classify C); print_newline ();
  let U n = U 42 in print_int n; print_newline ();
  let r = Ok 5 in
  print_int (match r with Ok n -> n | Error _ -> 0); print_newline ();
  print_int (match Error 9 with Ok n -> n | Error e -> e * 10); print_newline ()
