(* Lazy patterns and recursive streams. Forcing happens where the
   pattern is tested, left to right, so a case that fails early never
   forces a later lazy and a wildcard in front leaves the suspension
   alone; the trace letters below lock that order. *)
let p n = print_int n; print_string " "
let b x = p (if x then 1 else 0)
let tr name v = lazy (print_string name; print_string " "; v)

let () =
  (match (tr "a" 1, tr "b" 2) with
   | (lazy 9, lazy _) -> print_string "bad "
   | _ -> print_string "fall ");
  (match (tr "a" 1, tr "b" 2) with
   | (lazy 1, lazy 9) -> print_string "bad "
   | _ -> print_string "fall ");
  (match (0, tr "b" 2) with
   | (1, lazy _) -> print_string "bad "
   | _ -> print_string "fall ");
  (match (tr "a" 1, 0) with
   | (lazy _, 1) -> print_string "bad "
   | _ -> print_string "fall ");
  print_newline ()

let () =
  let l = tr "z" 1 in
  (match l with _ when true -> print_string "guard " | lazy _ -> print_string "forced ");
  b (Lazy.is_val l);
  (match tr "o" 2 with lazy 1 | lazy 2 -> print_string "or " | _ -> print_string "no ");
  (match lazy (print_string "outer "; lazy (print_string "inner "; 3)) with
   | lazy (lazy n) -> p n);
  (match [tr "1" 1; tr "2" 2] with
   | [lazy x; lazy y] -> p x; p y
   | _ -> ());
  (match tr "s" 4 with (lazy n as l) -> p n; b (Lazy.is_val l));
  (match tr "g" 5 with
   | lazy n when n > 10 -> print_string "bad "
   | lazy n -> p n);
  print_newline ()

(* An exception from a pattern's computation goes to the outer
   handler, not to this match's exception cases. *)
let () =
  (try (match lazy (raise (Failure "pat")) with
        | lazy n -> p n
        | exception Failure m -> print_string ("match:" ^ m ^ " "))
   with Failure m -> print_string ("outside:" ^ m ^ " "));
  let lazy z = lazy (20 + 22) in
  p z;
  print_newline ()

(* A lazy parameter is not simple, so it ends its parameter group:
   a partial application forces it before the rest arrives. *)
let () =
  let n = ref 0 in
  let f (lazy v) y = v + y in
  let g = f (lazy (incr n; 10)) in
  p !n; p (g 1); p !n;
  let h = function lazy (Some v) -> v | lazy None -> -1 in
  p (h (lazy (Some 5))); p (h (lazy None));
  print_newline ()

(* Streams, the shape Seq will need in the standard-library stage:
   a suspension whose tail names the stream itself, mutual streams,
   and a function and a lazy that mention each other. *)
type 'a stream = Nil | Cons of 'a * 'a stream Lazy.t

let rec take n s =
  if n = 0 then []
  else match Lazy.force s with Nil -> [] | Cons (x, t) -> x :: take (n - 1) t

let rec show = function [] -> () | x :: r -> p x; show r
let rec ones = lazy (Cons (1, ones))
let rec nats n = lazy (Cons (n, nats (n + 1)))
let rec fibs a b = lazy (Cons (a, fibs b (a + b)))
let rec g n = if n = 0 then 1 else Lazy.force w
and w = lazy (g 0 + 41)
let rec h = lazy (fun n -> if n = 0 then 0 else Lazy.force h (n - 1) + 1)

let () =
  show (take 5 ones); print_newline ();
  show (take 4 (nats 10)); print_newline ();
  show (take 8 (fibs 0 1)); print_newline ();
  let rec sa = lazy (Cons (1, sb)) and sb = lazy (Cons (2, sa)) in
  show (take 6 sa); print_newline ();
  p (Lazy.force w); p (g 1); p (Lazy.force h 5); b (Lazy.is_val h);
  (* Taking from the same stream again reuses the forced prefix. *)
  show (take 3 ones);
  print_newline ()

(* A long forced chain, built one suspension at a time. *)
let () =
  let rec chain n = if n = 0 then lazy 0 else lazy (Lazy.force (chain (n - 1)) + 1) in
  p (Lazy.force (chain 2000));
  print_newline ()
