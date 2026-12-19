(* One literal site owns one block. Every line here was probed
   against stock 4.14.1 bytecode first: the same spelling evaluated
   twice is physically equal, two spellings of the same text are
   not, a folded concatenation is fresh per evaluation, and floats
   and sized ints follow the string rule. *)
let p n = print_int n; print_newline ()
let b v = p (if v then 1 else 0)
let s () = "site"
let e () = ""
let f () = 1.5
let i () = 1234567890123L
let j () = 42l
let c () = "a" ^ "b"
let m x = match x with "key" -> 1 | "" -> 2 | "k\000y" -> 3 | _ -> 4
let () =
  b (s () == s ()); b (s () == "site"); b ("site" == "site");
  b (e () == e ()); b (e () == "");
  b (f () == f ()); b (f () == 1.5);
  b (i () == i ()); b (i () == 1234567890123L);
  b (j () == j ()); b (j () == 42l);
  b (c () == c ()); b (c () = "ab");
  (* a literal stays itself across collections *)
  let a = s () in
  for _ = 1 to 200000 do ignore (Some (ref [1; 2; 3])) done;
  b (a == s ()); print_endline a;
  (* string patterns compare bytes, embedded NUL included *)
  p (m "key"); p (m ""); p (m "k\000y"); p (m "k\000z"); p (m "ke");
  p (m (String.make 3 'k')); p (m (s ()));
  (* literals in a loop do not allocate per turn *)
  let acc = ref 0 in
  for _ = 1 to 1000 do acc := !acc + String.length (s ()) done;
  p !acc;
  print_endline (Printf.sprintf "%s-%d-%.1f" (s ()) 7 (f ()))
