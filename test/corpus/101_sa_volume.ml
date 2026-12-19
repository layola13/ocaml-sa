(* The shapes the emitter stopped writing control flow for: a shared
   exception exit instead of a trampoline per check, branches that
   name a handler directly, failure blocks behind patterns that
   cannot fail, cases behind a case that always runs, and jumps to
   the label on the next line. Every case here has a refutable or
   reachable twin, so a cut that went too far shows up as a wrong
   answer rather than a smaller file. *)
[@@@warning "-8-11"]

exception Boom of int

let allocs n =
  (* Many allocation checks with no handler in sight, then a raise
     that has to leave through the one exit they share. *)
  let acc = ref [] in
  for i = 1 to n do acc := (i, string_of_int i, [i; i + 1]) :: !acc done;
  if n > 5 then raise (Boom (List.length !acc));
  List.length !acc

let guarded n =
  try
    let a = Array.init n (fun i -> (i, string_of_int i)) in
    let b = List.map (fun (i, s) -> (s, i * 2)) (Array.to_list a) in
    if n > 3 then raise (Boom (List.length b));
    List.length b
  with Boom k -> k * 100

let nested n =
  try
    try
      let x = (n, [n; n + 1], string_of_int n) in
      if n = 1 then raise (Boom 1);
      if n = 2 then raise Exit;
      let (a, _, _) = x in a
    with Boom k -> k + 10
  with Exit -> 20

let rec loop n acc = if n = 0 then acc else loop (n - 1) (acc + n)
let plain (a, b) = a * 10 + b
let record { contents } = contents + 1

let refutable_param = function Some n -> n | None -> -1

let classify x =
  match x with
  | Some n when n > 3 -> "big"
  | Some n -> "some" ^ string_of_int n
  | None -> "none"

let irrefutable_last x = match x with (a, Some b) -> a + b | (a, None) -> a
let only_case (a, (b, c)) = match (a, b, c) with (x, y, z) -> x + y + z
let or_pat = function Some (1 | 2) -> "low" | Some _ -> "high" | None -> "none"

let () =
  Printf.printf "%d %d %d %d %d\n" (guarded 2) (guarded 9) (nested 0) (nested 1) (nested 2);
  (try Printf.printf "no raise %d\n" (allocs 9) with Boom k -> Printf.printf "boom %d\n" k);
  Printf.printf "%d %d %d %d %d\n" (loop 100 0) (plain (3, 4)) (record (ref 41))
    (refutable_param (Some 7)) (refutable_param None);
  let (x, (y, z)) = (1, (2, 3)) in
  Printf.printf "%d %d %d %d\n" (x + y + z) (only_case (x, (y, z)))
    (irrefutable_last (5, Some 6)) (irrefutable_last (5, None));
  Printf.printf "%s %s %s %s %s %s\n" (classify (Some 9)) (classify (Some 1))
    (classify None) (or_pat (Some 2)) (or_pat (Some 8)) (or_pat None);
  (* A refutable let still raises Match_failure, at the same place. *)
  (try let (Some n) = None in Printf.printf "no %d\n" n
   with Match_failure _ -> print_endline "let match_failure");
  (try let f (Some n) = n in Printf.printf "no %d\n" (f None)
   with Match_failure _ -> print_endline "param match_failure");
  (* Cases the type checker calls unused, behind a case that always
     runs, and behind one that only sometimes does. *)
  let f x = (match x with _ -> 1 | 2 -> 2) in
  let g x = match x with 0 -> "zero" | _ -> "other" in
  Printf.printf "%d %d %s %s\n" (f 0) (f 2) (g 0) (g 5);
  (* Straight-line allocation under a handler that a finaliser-style
     raise has to cross, plus reraise of the original value. *)
  (try
     try raise (Boom 7) with Exit -> ()
   with Boom k -> Printf.printf "reraised %d\n" k);
  let s = ref 0 in
  for i = 1 to 50 do
    let t = (i, string_of_int i) in
    s := !s + fst t
  done;
  Printf.printf "%d %s\n" !s (String.concat "," (List.map string_of_int [1;2;3]))
