(* Patterns over tags: source order, guards, or-patterns that bind,
   aliases, nesting, and a dispatch wide enough that stock would
   build a switch. Ours tests cases in sequence, so this file locks
   the answers and the order of guard effects, not the speed. *)
let p n = print_int n; print_string " "

(* Guards run in case order, a failed guard leaves the scrutinee for
   the next case, and an earlier tag with a failing guard does not
   swallow a later identical tag. *)
let () =
  let log = ref "" in
  let note s = log := !log ^ s; false in
  let f = function
    | `B n when note "1" -> n
    | `B n when n > 10 -> 100 + n
    | `B n -> n
    | `A -> 0
    | `C _ -> -1 in
  p (f (`B 3)); p (f (`B 20)); p (f `A); p (f (`C "x"));
  print_string !log; print_string " ";
  print_newline ()

(* Or-patterns binding the same variable from different tags, from a
   tag and a wildcard side, and nested inside tuples and lists. *)
let () =
  let f = function `B n | `D n -> n | `A | `C -> 0 in
  p (f (`B 3)); p (f (`D 4)); p (f `C);
  let g = function (`B n, `D m) | (`D m, `B n) -> n * 10 + m | _ -> -1 in
  p (g (`B 1, `D 2)); p (g (`D 2, `B 1)); p (g (`A, `A));
  let h = function [ `B n ] | [ `A; `B n ] -> n | _ -> -1 in
  p (h [ `B 5 ]); p (h [ `A; `B 6 ]); p (h []);
  (* Same tag, different argument patterns, in order. *)
  let k = function
    | `B 0 -> 0
    | `B n when n < 0 -> -1
    | `B (1 | 2 | 3) -> 1
    | `B n -> n
    | `A -> 99 in
  p (k (`B 0)); p (k (`B (-5))); p (k (`B 2)); p (k (`B 42)); p (k `A);
  print_newline ()

(* Aliases at every level, string and float and char arguments, a
   tag carrying a record, a tag carrying a function that then runs,
   and tags in exception patterns. *)
type pt = { x : int; y : int }
exception Tagged of [ `A | `B of int ]
exception Pair of [ `A | `B of int ] * string

let () =
  let f = function
    | `B n as whole -> (match whole with `B m -> n + m | `A -> 0)
    | `A -> 0 in
  p (f (`B 7));
  let g = function
    | `S "hi" -> 1
    | `S s -> String.length s
    | `F 0.0 -> 2
    | `F x -> int_of_float x
    | `Ch 'a' -> 3
    | `Ch c -> Char.code c in
  p (g (`S "hi")); p (g (`S "abcd")); p (g (`F 0.0)); p (g (`F (-0.0)));
  p (g (`F 9.7)); p (g (`Ch 'a')); p (g (`Ch 'b'));
  (match `P { x = 3; y = 4 } with `P { x; y } -> p (x * y));
  (match `F (fun n -> n + 1) with `F h -> p (h 41));
  (try raise (Tagged (`B 5)) with Tagged (`B n) -> p n | Tagged `A -> p 0);
  (try raise (Tagged `A) with Tagged (`B n) -> p n | Tagged `A -> p 0);
  (try raise (Pair (`B 2, "abc")) with Pair (`B n, s) -> p (n + String.length s) | Pair _ -> p (-1));
  (* An exception case in a match, beside tag cases. *)
  let m f = match f () with
    | `B n -> n
    | `A -> 0
    | exception Tagged (`B n) -> 100 + n
    | exception Tagged `A -> 100 in
  p (m (fun () -> `B 1));
  p (m (fun () -> raise (Tagged (`B 2))));
  p (m (fun () -> raise (Tagged `A)));
  print_newline ()

(* Refutable let patterns over tags, and Match_failure with the
   official location when one really fails. *)
let () =
  let (`B n) = `B 11 in p n;
  (try
     let f = function `B n -> n | `C _ -> 1 in
     p (f (`C "x"));
     let g x = match x with `B n -> n | `D n -> n in
     p (g (`B 1))
   with Match_failure _ -> print_string "mf ");
  (try
     let f (x : [ `A | `B of int ]) = match x with `B n -> n in p (f `A)
   with Match_failure (file, line, col) ->
     print_string (if String.length file > 0 then "f" else "?");
     p line; p col);
  print_newline ()

(* Forty tags, constants and blocks interleaved, every one taken.
   Stock compiles this to a switch on the hash; sequence has to give
   the same forty answers. *)
let wide = function
  | `Tag00 -> 0
  | `Tag01 n -> 1*1000+n
  | `Tag02 -> 2
  | `Tag03 n -> 3*1000+n
  | `Tag04 -> 4
  | `Tag05 n -> 5*1000+n
  | `Tag06 -> 6
  | `Tag07 n -> 7*1000+n
  | `Tag08 -> 8
  | `Tag09 n -> 9*1000+n
  | `Tag10 -> 10
  | `Tag11 n -> 11*1000+n
  | `Tag12 -> 12
  | `Tag13 n -> 13*1000+n
  | `Tag14 -> 14
  | `Tag15 n -> 15*1000+n
  | `Tag16 -> 16
  | `Tag17 n -> 17*1000+n
  | `Tag18 -> 18
  | `Tag19 n -> 19*1000+n
  | `Tag20 -> 20
  | `Tag21 n -> 21*1000+n
  | `Tag22 -> 22
  | `Tag23 n -> 23*1000+n
  | `Tag24 -> 24
  | `Tag25 n -> 25*1000+n
  | `Tag26 -> 26
  | `Tag27 n -> 27*1000+n
  | `Tag28 -> 28
  | `Tag29 n -> 29*1000+n
  | `Tag30 -> 30
  | `Tag31 n -> 31*1000+n
  | `Tag32 -> 32
  | `Tag33 n -> 33*1000+n
  | `Tag34 -> 34
  | `Tag35 n -> 35*1000+n
  | `Tag36 -> 36
  | `Tag37 n -> 37*1000+n
  | `Tag38 -> 38
  | `Tag39 n -> 39*1000+n

let () =
  let rec go = function [] -> () | x :: rest -> p (wide x); go rest in
  go [ `Tag00; `Tag01 1; `Tag02; `Tag03 3; `Tag04; `Tag05 5; `Tag06; `Tag07 7; `Tag08; `Tag09 9; `Tag10; `Tag11 11; `Tag12; `Tag13 13; `Tag14; `Tag15 15; `Tag16; `Tag17 17; `Tag18; `Tag19 19; `Tag20; `Tag21 21; `Tag22; `Tag23 23; `Tag24; `Tag25 25; `Tag26; `Tag27 27; `Tag28; `Tag29 29; `Tag30; `Tag31 31; `Tag32; `Tag33 33; `Tag34; `Tag35 35; `Tag36; `Tag37 37; `Tag38; `Tag39 39 ];
  print_newline ()

(* A tail loop dispatching on tags a hundred thousand times: the
   trampoline keeps the stack flat whatever the cases look like. *)
let () =
  let rec loop n acc =
    if n = 0 then acc
    else
      let v = match n mod 3 with 0 -> `A | 1 -> `B n | _ -> `C in
      loop (n - 1) (acc + (match v with `A -> 1 | `B _ -> 2 | `C -> 3)) in
  p (loop 100000 0);
  print_newline ()
