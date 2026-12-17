let rec len acc = function [] -> acc | _ :: t -> len (acc + 1) t
let rec build n acc = if n = 0 then acc else build (n - 1) (n :: acc)
let rec rev acc = function [] -> acc | h :: t -> rev (h :: acc) t
let rec sum acc = function [] -> acc | h :: t -> sum (acc + h) t
let rec double = function [] -> [] | h :: t -> (h * 2) :: double t
let rec filter_even = function
  | [] -> [] | h :: t -> if h mod 2 = 0 then h :: filter_even t else filter_even t
let rec append a b = match a with [] -> b | h :: t -> h :: append t b
let head_or d = function [] -> d | h :: _ -> h
let () =
  let xs = [1; 2; 3; 4; 5] in
  print_int (len 0 xs * 100 + sum 0 xs); print_newline ();
  print_int (sum 0 (double xs) + sum 0 (filter_even xs) * 1000); print_newline ();
  print_int (sum 0 (append xs [10; 20])); print_newline ();
  (* sharing: both heads point at the same tail block *)
  let t = [2; 3] in
  let a = 1 :: t and b = 0 :: t in
  print_int (match (a, b) with _ :: x, _ :: y -> if x == y then 1 else 0 | _ -> 9);
  print_newline ();
  (* guard falls through a heap pattern to the next case *)
  print_int (match xs with x :: _ :: _ when x > 5 -> 1 | x :: y :: _ -> x * 10 + y | _ -> 0);
  print_newline ();
  print_int (head_or 99 [] + head_or 0 xs); print_newline ();
  (* allocation in a loop, and a deep tail-recursive list *)
  let total = ref 0 in
  for i = 1 to 1000 do total := !total + len 0 [i; i; i] done;
  print_int !total; print_newline ();
  let big = build 100000 [] in
  print_int (len 0 big); print_newline ();
  print_int (head_or 0 (rev [] big)); print_newline ()
