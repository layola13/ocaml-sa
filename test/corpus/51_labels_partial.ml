(* Partial application with holes, and the evaluation order stock
   actually uses. Arguments evaluate in parameter order, not written
   order. With no holes that order is right to left with the function
   last. With holes the supplied prefix goes right to left, the
   function evaluates and the prefix is really applied, and only then
   do the later supplied arguments run, left to right. Every line
   here was a probe first. *)
let log s v = print_string s; v
let f ~a ?(b = log "D" 10) ~c ~d () = a + b + c + d
let () =
  print_string "full:"; print_int (f ~d:(log "d" 4) ~a:(log "a" 1) ~c:(log "c" 3) ()); print_newline ();
  print_string "fnfull:"; print_int ((log "F" f) ~d:(log "d" 4) ~a:(log "a" 1) ~c:(log "c" 3) ()); print_newline ();
  print_string "holeB:"; let p = f ~d:(log "d" 4) ~a:(log "a" 1) ~c:(log "c" 3) in print_string " p;"; print_int (p ()); print_newline ();
  print_string "holeA:"; let p = f ~d:(log "d" 4) ~c:(log "c" 3) ~b:(log "b" 2) in print_string " p;"; print_int (p ~a:(log "a" 1) ()); print_newline ();
  print_string "prefix:"; let p = f ~b:(log "b" 2) ~a:(log "a" 1) in print_string " p;"; print_int (p ~c:(log "c" 3) ~d:(log "d" 4) ()); print_newline ();
  print_string "fnhole:"; let p = (log "F" f) ~d:(log "d" 4) ~a:(log "a" 1) in print_string " p;"; print_int (p ~c:3 ()); print_newline ();
  print_string "opt:"; let p = f ~a:(log "a" 1) ~d:(log "d" 4) in print_string " p;"; print_int (p ~b:(log "b" 2) ~c:(log "c" 3) ()); print_newline ();
  print_string "h_c:"; let p = (log "F" f) ~c:(log "c" 3) in print_string " p;"; print_int (p ~a:1 ~d:4 ()); print_newline ();
  print_string "h_abd:"; let p = (log "F" f) ~a:(log "a" 1) ~b:(log "b" 2) ~d:(log "d" 4) in print_string " p;"; print_int (p ~c:3 ()); print_newline ()

(* The prefix application is real: a failing pattern or a body effect
   in the prefix fires before any later argument evaluates. *)
let () =
  let t n g = print_string n; (try print_int (g ()) with Match_failure _ -> print_string "M"); print_newline () in
  t "1:" (fun () -> let f (0|1) ~b ~c () = b + c in let p = f 2 ~c:(log "c" 3) in print_string " p;"; p ~b:2 ());
  t "2:" (fun () -> let f ?(x = log "D" 10) (0|1) ~b ~c () = x + b + c in let p = f 1 ~c:(log "c" 3) in print_string " p;"; p ~b:2 ());
  t "3:" (fun () -> let f x = (print_string "B"; fun ~b ~c () -> x + b + c) in let p = f (log "a" 1) ~c:(log "c" 3) in print_string " p;"; p ~b:2 ());
  t "4:" (fun () -> let f ~a ~b:(0|1) () = a in let p = f ~b:2 in print_string " p;"; p ~a:3 ())

(* Wrappers reused, filled in stages, over-applied, and an optional
   hole that later erases or gets given. A default runs per call. *)
let () =
  let g ~a ?(b = log "D" 10) ~c () = a + b + c in
  print_string "reuse:"; let p = g ~a:1 ~c:3 in print_string " p;"; print_int (p ()); print_string ","; print_int (p ()); print_string ","; print_int (p ~b:2 ()); print_newline ();
  print_string "stages:"; let p = g ~c:3 in let q = p ~a:1 in print_string " q;"; print_int (q ()); print_newline ();
  print_string "stages2:"; let p = g ~c:3 in let q = p ~b:2 in print_int (q ~a:1 ()); print_newline ();
  let h ~a () ~b () = a + b in
  print_string "over:"; print_int ((h ~b:2) ~a:1 () ()); print_newline ();
  print_string "over2:"; let p = h ~a:1 () in print_int (p ~b:2 ()); print_newline ();
  let k ~a ~b ~c ~d () = a + b + c + d in
  print_string "many:"; print_int (((k ~d:4) ~b:2) ~a:1 ~c:3 ()); print_newline ();
  (* A wrapper in tail position, turn after turn: its body bounces,
     so the stack stays flat however many wrappers the loop builds. *)
  let rec go ~a ~c n = if n = 0 then a + c else (go ~c:(c + 1)) ~a (n - 1) in
  print_string "wrapper-loop:"; print_int (go ~a:0 ~c:0 20000); print_newline ()

(* Exceptions in arguments stop the rest, in the same order stock
   evaluates them, and a handler around a partial application sees
   the prefix failure. *)
let () =
  let f ~a ~b ~c () = a + b + c in
  (try ignore (f ~c:(log "c" 3) ~a:(failwith "a") ~b:(log "b" 2) ())
   with Failure s -> print_endline ("F" ^ s));
  (try let _ = f ~a:(log "a" 1) ~c:(failwith "c") in print_endline "no"
   with Failure s -> print_endline ("F" ^ s))
