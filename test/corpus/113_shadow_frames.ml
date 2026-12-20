(* Shadow frames shrunk to their surviving mirrors, locked where a
   renumbering could be wrong rather than where it is fast.

   A moved mirror is a root at a different offset, so the dangerous
   shapes are values that live across a collection at several frame
   depths at once, in functions whose frames had holes: a wide
   function where most registers die before the call that matters,
   deep recursion with a distinct heap block held at every level,
   mutual recursion through direct calls (the ones that restore the
   shadow top from the end of the caller's frame, which is now a
   smaller address), exceptions unwinding through shrunk frames,
   tail bounces, closures capturing blocks their maker also holds,
   and leaves that keep no frame at all called in a hot loop beside
   allocation. Every result is read back after forced collections,
   because a root the collector missed is only visible once the
   block has been reused. *)

let leaf x = x * 3 + 1
let leaf_string s = String.length s
let classify c =
  if c >= 'a' && c <= 'z' then 1
  else if c >= 'A' && c <= 'Z' then 2
  else if c >= '0' && c <= '9' then 3
  else 0

let churn n =
  let s = ref 0 in
  for i = 1 to n do
    let a = (i, string_of_int i, [ i; i + 1; i + 2 ]) in
    s := !s + (let (x, w, ys) = a in x mod 7 + String.length w + List.length ys)
  done;
  !s

(* Wide, with holes: the early blocks die at once, the late ones have
   to survive a full collection and a direct call. *)
let wide n =
  let a = (n, string_of_int n) in
  let b = [ n; n + 1; n + 2; n + 3 ] in
  let c = Some (string_of_int (n * 2)) in
  let early = fst a + List.length b + (match c with Some w -> String.length w | None -> 0) in
  let keep1 = (n + 100, String.make (n mod 13 + 1) 'k', [ n; n * 2 ]) in
  let keep2 = [| string_of_int n; string_of_int (n + 1); "tail" |] in
  let keep3 = (fun x -> x + n) in
  ignore (churn 200);
  Gc.full_major ();
  let (x, w, ys) = keep1 in
  early + x + String.length w + List.fold_left ( + ) 0 ys
  + String.length keep2.(0) + String.length keep2.(2) + keep3 5

(* A distinct block at every level, read on the way back up. *)
let rec deep n =
  let block = (n, String.make (n mod 11 + 1) 'd', [ n; n + 1 ]) in
  if n = 0 then (Gc.full_major (); 0)
  else begin
    let below = deep (n - 1) in
    let (x, w, ys) = block in
    below + x mod 5 + String.length w + List.length ys
  end

(* Mutual direct calls: each side restores the top of its own shrunk
   frame after the other returns, and both hold blocks across it. *)
let rec ping n =
  let mine = (n, string_of_int (n * 3)) in
  if n = 0 then (Gc.full_major (); 0)
  else pong (n - 1) + fst mine mod 3 + String.length (snd mine)
and pong n =
  let mine = [| string_of_int n; "pong" |] in
  let extra = (n + 1, n + 2, string_of_int n) in
  if n = 0 then (Gc.full_major (); 1)
  else
    ping (n - 1) + String.length mine.(0) + String.length mine.(1)
    + (let (a, _, _) = extra in a mod 2)

exception Bail of int * string

let rec raising n =
  let held = (n, String.make (n mod 7 + 1) 'r') in
  if n = 0 then raise (Bail (42, "from the bottom"))
  else
    try raising (n - 1) + fst held
    with Bail _ when n = 25 ->
      (* Halfway up: collect, then keep unwinding with a new block. *)
      Gc.full_major ();
      raise (Bail (n + String.length (snd held), "re-raised"))

let rec tail n acc =
  let block = (n, string_of_int n) in
  if n = 0 then acc
  else tail (n - 1) (acc + fst block mod 4 + String.length (snd block) mod 3)

let () =
  let total = ref 0 in
  for i = 1 to 60 do total := !total + wide i done;
  Printf.printf "wide=%d\n" !total;
  Printf.printf "deep=%d\n" (deep 400);
  Printf.printf "ping=%d pong=%d\n" (ping 300) (pong 301);
  (match raising 60 with
   | _ -> print_endline "raising returned"
   | exception Bail (n, w) -> Printf.printf "bail=%d %s\n" n w);
  Printf.printf "tail=%d\n" (tail 5000 0);
  (* Frameless leaves in a hot loop, with allocation beside them so
     the collector runs while their callers hold blocks. *)
  let held = Array.init 50 (fun i -> (i, String.make (i + 1) 'h')) in
  let s = ref 0 in
  for i = 1 to 20000 do
    s := !s + leaf (i mod 97) mod 11 + classify (Char.chr (32 + i mod 90))
         + leaf_string "abcd";
    if i mod 1000 = 0 then ignore (churn 100)
  done;
  Gc.full_major ();
  let back = Array.fold_left (fun a (x, w) -> a + x + String.length w) 0 held in
  Printf.printf "leaves=%d held=%d\n" !s back;
  (* Closures whose captures the maker also holds, forced apart. *)
  let makers =
    List.init 40 (fun i ->
        let block = (i * 10, String.make (i mod 9 + 1) 'c') in
        (block, fun x -> x + fst block + String.length (snd block)))
  in
  Gc.full_major ();
  let sum =
    List.fold_left
      (fun a ((x, w), f) -> a + x + String.length w + f 1)
      0 makers
  in
  Printf.printf "closures=%d\n" sum
