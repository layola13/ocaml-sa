(* Polymorphic variants, the plain shapes first. A constant tag is
   its hash as an immediate and a tag with an argument is a two-word
   block, both probed with Obj against stock 4.14.1, so comparison
   here is really testing that the runtime compare already knew the
   shape: immediates sort before blocks whatever the hashes say, and
   blocks order by hash before they order by argument. *)
type shape = [ `Circle of float | `Rect of int * int | `Point ]
type tree = [ `Leaf | `Node of tree * int * tree ]

let areaish = function
  | `Point -> 0
  | `Circle r -> int_of_float (r *. r)
  | `Rect (w, h) -> w * h

let rec sum = function
  | `Leaf -> 0
  | `Node (l, n, r) -> sum l + n + sum r

let rec depth = function
  | `Leaf -> 0
  | `Node (l, _, r) -> 1 + max (depth l) (depth r)

let p n = print_int n; print_string " "

let () =
  p (areaish `Point); p (areaish (`Circle 3.0)); p (areaish (`Rect (4, 5)));
  let t = `Node (`Node (`Leaf, 1, `Leaf), 2, `Node (`Leaf, 3, `Node (`Leaf, 4, `Leaf))) in
  p (sum t); p (depth t);
  print_newline ()

(* Every ordering among constants, blocks and equal-hash blocks.
   Tag names cover both cases, digits, underscore, a prime and a
   long name whose hash wraps, because those are the spellings the
   hash probe checked. *)
let () =
  let vals : [ `A | `B of int | `C | `D of int | `a | `Z | `_x | `A1 | `A'
             | `Very_long_constructor_name_123456789 | `ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ ] list =
    [ `A; `B 0; `C; `D 0; `a; `Z; `B (-1); `_x; `A1; `A';
      `Very_long_constructor_name_123456789; `ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ ] in
  let rec each f = function [] -> () | x :: rest -> f x; each f rest in
  each (fun v -> each (fun w -> p (compare v w)) vals; print_newline ()) vals;
  p (if `B 3 = `B 3 then 1 else 0);
  p (if `B 3 == `B 3 then 1 else 0);
  p (if `A == `A then 1 else 0);
  p (if `A <> `B 3 then 1 else 0);
  let f n = `B n in
  p (if f 1 == f 1 then 1 else 0);
  let x = `B 3 in p (if x == x then 1 else 0);
  print_newline ()

(* Containers and identity inside them: lists, arrays, records,
   refs, options, tuples, a mutable field swapped between a constant
   and a block, and NaN hiding under a tag, which must keep stock's
   answer that a value containing NaN is not equal to itself. *)
type box = { mutable v : [ `A | `B of int ]; name : string }

let () =
  let xs = [ `A; `B 1; `A; `B 2 ] in
  let rec total acc = function
    | [] -> acc | `A :: rest -> total acc rest | `B n :: rest -> total (acc + n) rest in
  p (total 0 xs);
  let arr = [| `A; `B 5; `C |] in
  arr.(0) <- `B 7;
  (match arr with [| `B a; `B b; `C |] -> p (a + b) | _ -> p (-1));
  let b = { v = `A; name = "b" } in
  b.v <- `B 9;
  (match b with { v = `B n; name } -> p (n + String.length name) | _ -> p (-1));
  let r = ref `A in r := `B 4;
  (match !r with `B n -> p n | `A -> p 0);
  (match (Some (`B 6), `A) with (Some (`B n), `A) -> p n | _ -> p (-1));
  let a = `B nan in
  p (if a = a then 1 else 0);
  p (if a <> a then 1 else 0);
  p (compare (`B nan) (`B neg_infinity));
  p (if [ `B nan ] = [ `B nan ] then 1 else 0);
  (* A closure under a tag still refuses structural compare, while a
     closure tag against a constant orders normally. *)
  (try p (compare (`F (fun x -> x)) (`F (fun x -> x)))
   with Invalid_argument m -> print_string m);
  print_string " ";
  p (compare `A (`F (fun x -> x)));
  print_newline ()

(* Sorting by hand, because List.sort is standard-library work and
   the order is the point anyway. *)
let () =
  let rec insert v = function
    | [] -> [ v ]
    | x :: rest -> if compare v x <= 0 then v :: x :: rest else x :: insert v rest in
  let rec sort = function [] -> [] | x :: rest -> insert x (sort rest) in
  let show = function
    | `A -> "A" | `C -> "C" | `a -> "a"
    | `B n -> "B" ^ (if n < 0 then "-" else "+")
    | `D _ -> "D" in
  let rec go = function
    | [] -> () | x :: rest -> print_string (show x); go rest in
  go (sort [ `D 0; `a; `B 1; `C; `A; `B (-1) ]);
  print_newline ()

(* Argument effects happen once, before the match sees the value,
   and a deep chain of tags survives recursion. *)
let () =
  let s = ref 0 in
  let bump n = s := !s + 1; n in
  (match `B (bump 3) with `B n -> p (n + !s) | `A -> p 0);
  let rec build n = if n = 0 then `Leaf else `Node (build (n - 1), 1, `Leaf) in
  p (sum (build 5000));
  print_newline ()
