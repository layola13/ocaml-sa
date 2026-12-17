(* Lazy basics. The keyword is not always a suspension, and the
   cases where it is not are observable, so this file spells them
   out: an identifier, a constant, a function and a constant
   constructor come out already forced, while a constructor with an
   argument suspends even when it looks just as constant. A forward
   wrapper is only there when the type does not rule out a float or
   another lazy, which physical equality can see. *)
let p n = print_int n; print_string " "
let b x = p (if x then 1 else 0)

let c = ref 0
let x = lazy (incr c; 40 + 2)
let () =
  p !c; b (Lazy.is_val x);
  p (Lazy.force x); p !c; b (Lazy.is_val x);
  p (Lazy.force x); p !c;
  print_newline ()

(* Memoisation is physical, not just equal: the same block comes
   back, and mutations through one alias show through the other. *)
let () =
  let r = lazy (ref 3) in
  let a = Lazy.force r in
  b (a == Lazy.force r);
  a := 99;
  p !(Lazy.force r);
  let hide x = x in
  let lst = lazy (hide [1; 2]) in
  b (Lazy.force lst == Lazy.force lst);
  b (r == r);
  b (lazy (1 + 1) == lazy (1 + 1));
  print_newline ()

let lst = [1; 2]
let fl = 1.5
let lz = lazy (2 + 2)
let fn = fun y -> y + 1
module M = struct let v = 3 let lz = lazy (3 + 3) end
type t = A | B of int

let () =
  b (Lazy.is_val (lazy 3)); b (Lazy.is_val (lazy 1.5));
  b (Lazy.is_val (lazy "hi")); b (Lazy.is_val (lazy 'c'));
  b (Lazy.is_val (lazy lst)); b (Lazy.is_val (lazy fl));
  b (Lazy.is_val (lazy lz)); b (Lazy.is_val lz);
  b (Lazy.is_val (lazy fn)); b (Lazy.is_val (lazy None));
  b (Lazy.is_val (lazy (Some 1))); b (Lazy.is_val (lazy [1]));
  b (Lazy.is_val (lazy (1, 2))); b (Lazy.is_val (lazy [|1|]));
  b (Lazy.is_val (lazy (fun y -> y))); b (Lazy.is_val (lazy `A));
  b (Lazy.is_val (lazy (`A 1))); b (Lazy.is_val (lazy M.v));
  b (Lazy.is_val (lazy M.lz)); b (Lazy.is_val M.lz);
  b (Lazy.is_val (lazy A)); b (Lazy.is_val (lazy (B 1)));
  b (Lazy.is_val (lazy Not_found)); b (Lazy.is_val (lazy (lazy 3)));
  b (Lazy.is_val (lazy (ref 1))); b (Lazy.is_val (lazy max_int));
  print_newline ()

(* Direct values are the value itself, wrapped ones are a fresh
   forward each time. A type variable and an abstract type wrap,
   because either could be a float at runtime. *)
module Abs : sig type t val v : t val read : t -> int end =
struct type t = int list let v = [7] let read = function x :: _ -> x | [] -> 0 end

let poly x = lazy x
let poly_list (x : 'a list) = lazy x

let () =
  b (lazy lst == lazy lst);
  b (lazy fl == lazy fl);
  b (poly lst == poly lst);
  b (poly_list lst == poly_list lst);
  b (lazy Abs.v == lazy Abs.v);
  p (Abs.read (Lazy.force (lazy Abs.v)));
  b (Lazy.force (poly fl) = 1.5);
  b (Lazy.force (lazy lz) == lz);
  p (Lazy.force (Lazy.force (lazy lz)));
  print_newline ()

(* from_val decides at runtime: float, suspension and forward wrap,
   everything else is itself. The array cases are why the wrapper
   exists at all, since a bare float block would make the runtime
   build a float array. *)
let () =
  b (Lazy.from_val lst == lazy lst);
  b (Lazy.is_val (Lazy.from_val (lazy (1 + 1))));
  print_string (string_of_float (Lazy.force (Lazy.from_val 1.5)));
  print_string " ";
  let arr = [| Lazy.from_val 1.5; lazy (2.5 +. 1.0) |] in
  p (Array.length arr);
  print_string (string_of_float (Lazy.force arr.(0))); print_string " ";
  print_string (string_of_float (Lazy.force arr.(1))); print_string " ";
  let made = Array.make 2 (Lazy.from_val 2.5) in
  print_string (string_of_float (Lazy.force made.(1))); print_string " ";
  let poly_arr x = [| x |] in
  print_string (string_of_float (Lazy.force (poly_arr (Lazy.from_val 3.5)).(0)));
  print_newline ()

(* from_fun, map, map_val, and lazy as an ordinary value in
   containers and higher-order code. *)
let () =
  let n = ref 0 in
  let f = Lazy.from_fun (fun () -> incr n; 3) in
  p !n; p (Lazy.force f); p (Lazy.force f); p !n;
  let src = lazy (incr n; 10) in
  let m = Lazy.map (fun v -> incr n; v + 1) src in
  p !n; b (Lazy.is_val m); p (Lazy.force m); p !n;
  let v = Lazy.map_val (fun v -> incr n; v + 1) (Lazy.from_val 5) in
  p !n; b (Lazy.is_val v); p (Lazy.force v);
  let w = Lazy.map_val (fun v -> incr n; v + 1) (lazy (incr n; 5)) in
  b (Lazy.is_val w); p (Lazy.force w); p !n;
  print_newline ()

let () =
  let cells = [lazy (1 + 1); Lazy.from_val 3; lazy (2 + 2)] in
  let rec go = function
    | [] -> ()
    | x :: rest -> b (Lazy.is_val x); p (Lazy.force x); go rest in
  go cells;
  let force = Lazy.force in
  p (force (lazy (6 * 7)));
  let rec map f = function [] -> [] | x :: r -> f x :: map f r in
  go (map (fun n -> lazy (n * n)) [3; 4]);
  let pair = (lazy (1 + 1), lazy "s") in
  p (Lazy.force (fst pair)); print_string (Lazy.force (snd pair));
  print_newline ()

(* A computation that tail-calls for a long time keeps the constant
   stack, because the thunk is an ordinary closure. *)
let rec count n acc = if n = 0 then acc else count (n - 1) (acc + 1)
let () = p (Lazy.force (lazy (count 200000 0))); print_newline ()

(* Over- and under-application through the module, open, and mutable
   homes for a suspension. *)
let () =
  let f = lazy (fun x -> x + 1) in p (Lazy.force f 41);
  let m = Lazy.map (fun x -> x * 2) in p (Lazy.force (m (lazy (20 + 1))));
  let open Lazy in p (force (lazy (1 + 1)));
  let a = [| lazy (1 + 1) |] in
  a.(0) <- Lazy.from_val 9; p (Lazy.force a.(0));
  print_newline ()

type floats = { x : float Lazy.t; y : float Lazy.t }
let () =
  let r = { x = Lazy.from_val 1.5; y = lazy (2.5 +. 1.0) } in
  print_string (string_of_float (Lazy.force r.x)); print_string " ";
  print_string (string_of_float (Lazy.force r.y)); print_newline ()
