(* When a default runs, and where a parameter group ends. A default
   waits until its whole group has been supplied and then runs in
   parameter order; a non-simple pattern ends the group, so its
   Match_failure is immediate. Simple means a variable, a wildcard,
   unit, or a tuple of simple patterns. An alias of a variable is
   not simple, which still surprises me, but stock is stock. *)
let log s v = print_string s; v
type r = { a : int }
let () =
  let t n g = print_string n; (try print_int (g ()) with Match_failure _ -> print_string "M"); print_newline () in
  t "defer:" (fun () -> let f ?(x = log "D" 10) () y = x + y in let p = f () in print_string " p;"; p 3);
  t "defer2:" (fun () -> let f ?(x = log "D" 10) () ~b ~c () = x + b + c in let p = f () ~b:2 in print_string " p;"; p ~c:3 ());
  t "pat:" (fun () -> let f (0|1) y = y in let p = f 2 in print_string " p;"; p 3);
  t "pat2:" (fun () -> let f x (0|1) z = x + z in let p = f 1 in print_string " p;"; let q = p 2 in print_string " q;"; q 3);
  t "alias:" (fun () -> let f ?(x = log "D" 10) (y as z) w = x + y + z + w in let p = f 1 in print_string " p;"; p 2);
  t "tuple:" (fun () -> let f ?(x = log "D" 10) ((y, z), w) v = x + y + z + w + v in let p = f ((1, 2), 3) in print_string " p;"; p 4);
  t "record:" (fun () -> let f ?(x = log "D" 10) { a } w = x + a + w in let p = f { a = 1 } in print_string " p;"; p 2);
  t "array:" (fun () -> let f ?(x = log "D" 10) [| y |] v = x + y + v in let p = f [| 1 |] in print_string " p;"; p 2);
  t "true:" (fun () -> let f ?(x = log "D" 10) true w = x + w in let p = f true in print_string " p;"; p 2);
  t "two-groups:" (fun () -> let f (0|1) ?(x = log "D" 10) (0|1) y = x + y in let p = f 1 1 in print_string " p;"; p 2);
  t "fun:" (fun () -> let f ?(x = log "D" 10) () = fun y -> x + y in let p = f () in print_string " p;"; p 2);
  t "letbody:" (fun () -> let f ?(x = log "D" 10) () = let y = log "L" 1 in fun z -> x + y + z in let p = f () in print_string " p;"; p 2)

(* Defaults among themselves: order, using earlier parameters and
   earlier defaults, capturing, raising, and not running at all when
   the argument is given. *)
let () =
  let k ?(x = log "X" 3) ?(y = log "Y" (x * 10)) () = x + y in
  print_string "both:"; print_int (k ()); print_newline ();
  print_string "given-y:"; print_int (k ~y:1 ()); print_newline ();
  print_string "given-x:"; print_int (k ~x:2 ()); print_newline ();
  let base = 100 in
  let k ~a ?(b = a + base) () = b in
  print_string "capture:"; print_int (k ~a:3 ()); print_newline ();
  (try let k ?(x = (print_string "D"; failwith "d")) (0|1) = x in print_int (k 2)
   with Failure s -> print_string ("F" ^ s) | Match_failure _ -> print_string "M");
  print_newline ();
  (try let k (0|1) ?(x = (print_string "D"; failwith "d")) () = x in print_int (k 2 ())
   with Failure s -> print_string ("F" ^ s) | Match_failure _ -> print_string "M");
  print_newline ();
  (* A default is a fresh value per call, refs included. *)
  let k ?(r = ref 0) () = r := !r + 1; !r in
  print_string "fresh:"; print_int (k ()); print_int (k ()); print_newline ();
  let shared = ref 0 in
  let k ?(r = shared) () = r := !r + 1; !r in
  print_string "shared:"; print_int (k ()); print_int (k ()); print_newline ();
  (* Recursion reruns the default every turn. *)
  let rec f ?(a = log "D" 0) n = if n = 0 then a else f (n - 1) in
  print_string "rec:"; print_int (f 2); print_newline ()
