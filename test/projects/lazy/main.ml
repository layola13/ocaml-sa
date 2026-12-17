let p n = print_int n; print_string " "
let b x = p (if x then 1 else 0)
let rec show = function [] -> () | x :: r -> p x; show r

(* Memoisation is shared across the module boundary: the counter in
   Config is the witness, and Stream already forced the answer while
   it initialised. *)
let () =
  p !Config.runs;
  b (Lazy.is_val Config.answer);
  b (Lazy.is_val Config.table);
  show (Lazy.force Config.table);
  p !Config.runs;
  show (Lazy.force Config.table);
  p !Config.runs;
  print_newline ()

let () =
  show (Stream.take 4 Stream.shared);
  print_newline ();
  (match Lazy.force Stream.shared with
   | Stream.Cons (a, lazy (Stream.Cons (c, _))) -> p a; p c
   | _ -> ());
  print_string (string_of_float (Lazy.force Config.scale));
  print_string " ";
  (try p (Lazy.force Config.loop) with Lazy.Undefined -> print_string "undefined ");
  let alias = Config.table in
  b (alias == Config.table);
  print_newline ()
