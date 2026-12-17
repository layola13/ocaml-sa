let xs = [1; 2; 3]
let (first, rest_len) = (10, 3)
type t = A of int list | B of int list | C
let rec len acc = function [] -> acc | _ :: t -> len (acc + 1) t
let rec build n acc = if n = 0 then acc else build (n - 1) (n :: acc)
let describe = function
  | (A (_ :: _ as whole) | B (_ :: _ as whole)) -> len 0 whole
  | A [] | B [] -> 0
  | C -> 99
let () =
  print_int (len 0 xs * 10 + first + rest_len); print_newline ();
  print_int (describe (A [1;2;3]) * 100 + describe (B [1]) * 10 + describe C);
  print_newline ();
  (* structural compare down a few thousand cons cells *)
  let a = build 3000 [] in
  let b = build 3000 [] in
  print_int (if a = b then 1 else 0); print_newline ();
  print_int (compare (build 3000 []) (build 3001 [])); print_newline ();
  (* alias of a heap pattern, and a guard that reads the alias *)
  print_int (match [5;6;7] with
             | (h :: _ as whole) when len 0 whole > 10 -> h
             | h :: _ -> h * 10
             | [] -> 0);
  print_newline ();
  (* option of tuple of list, all the way down *)
  let v = Some ([1;2], (3, None)) in
  print_int (match v with
             | Some (_ :: x :: _, (y, None)) -> x * 10 + y
             | _ -> 0);
  print_newline ()
