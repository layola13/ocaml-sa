(* Things only a typed frontend can get right: abbreviations expand,
   polymorphism erases to a word, bool/char/unit compare by their
   type, and a user (+) never gets mistaken for Stdlib.(+). *)
type age = int
type flag = bool
let id x = x
let eq x y = x = y
let birthday (a : age) : age = a + 1
let yes (b : flag) = b
let () =
  print_int (birthday 41); print_newline ();
  print_int (id 7); print_char (id 'x'); print_newline ();
  if eq true true && yes (1 < 2) then print_endline "bool eq";
  if eq () () then print_endline "unit eq";
  print_int (compare 'a' 'b'); print_newline ();
  print_int (compare 100 3 + compare 3 3); print_newline ();
  print_int (min 3 7 + max 3 7 + succ 0 + pred 2); print_newline ();
  print_int (int_of_char 'A'); print_newline ();
  if 'a' < 'b' && false < true then print_endline "ordering";
  ignore (id 123)
let (+) a b = a * 10 + b
let () =
  print_int (1 + 2); print_newline ();
  print_int (Stdlib.(1 + 2)); print_newline ()
