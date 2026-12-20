(* Shadow slots reused across lifetimes that never overlap, locked
   where a colouring could be wrong rather than where it is fast.

   A reused slot stops rooting the value it overwrote, so the
   dangerous shapes are the ones where "never overlap" is easy to
   say and hard to mean: blocks that live one after another across
   a collection each, blocks that really are all alive at one
   collection and must keep slots of their own, a loop accumulator
   beside per-iteration blocks (the back edge is what makes the
   accumulator overlap every iteration), arms of a match that each
   allocate across a collection, an exception handler holding its
   own block while the body it unwound held several, arguments
   staged in the argument buffer for a callee that collects, and
   recursion where every level runs the same sequence of phases.
   Every block carries a string whose contents are read back after
   forced collections and churn, because a root the collector
   missed is only visible once the block has been reused, and a
   length alone would not notice the wrong string. *)

let churn n =
  let s = ref 0 in
  for i = 1 to n do
    let a = (i, String.make (i mod 17 + 1) 'z', [ i; i + 1; i + 2 ]) in
    s := !s + (let (x, w, ys) = a in x mod 7 + String.length w + List.length ys)
  done;
  !s

let tag c n = String.make (n mod 9 + 2) c ^ string_of_int n

let sum_string w =
  let s = ref 0 in
  String.iter (fun c -> s := !s + Char.code c) w;
  !s

(* One after another: each block crosses a collection, is read, and
   dies before the next is born. These are the slots reuse is for. *)
let phases n =
  let a = (n, tag 'a' n, [ n; n + 1 ]) in
  ignore (churn 120);
  Gc.full_major ();
  let ra = (let (x, w, ys) = a in x + sum_string w + List.length ys) in
  let b = [| tag 'b' (n + 1); tag 'B' (n + 2); "mid" |] in
  ignore (churn 120);
  Gc.full_major ();
  let rb = sum_string b.(0) + sum_string b.(1) + sum_string b.(2) in
  let c = Some (tag 'c' (n + 3), fun x -> x + n) in
  ignore (churn 120);
  Gc.full_major ();
  let rc = match c with Some (w, f) -> sum_string w + f 7 | None -> 0 in
  let d = [ tag 'd' n; tag 'e' n; tag 'f' n; tag 'g' n ] in
  ignore (churn 120);
  Gc.full_major ();
  ra + rb + rc + List.fold_left (fun s w -> s + sum_string w) 0 d

(* All at once: eight blocks alive at the same collection, each read
   afterwards. A colouring that shared any two of these slots loses
   a string here. *)
let together n =
  let a = tag 'a' n in
  let b = (n, tag 'b' n) in
  let c = [ tag 'c' n; tag 'C' n ] in
  let d = [| tag 'd' n; tag 'D' n |] in
  let e = Some (tag 'e' n) in
  let f = (fun x -> x + n) in
  let g = ref (tag 'g' n) in
  let h = Bytes.of_string (tag 'h' n) in
  ignore (churn 300);
  Gc.full_major ();
  ignore (churn 300);
  sum_string a + fst b + sum_string (snd b)
  + List.fold_left (fun s w -> s + sum_string w) 0 c
  + sum_string d.(0) + sum_string d.(1)
  + (match e with Some w -> sum_string w | None -> 0)
  + f 11 + sum_string !g + sum_string (Bytes.to_string h)

(* The back edge: the accumulator overlaps every iteration's block,
   while the iterations' blocks never overlap each other. *)
let loop_carried n =
  let acc = ref [ tag 's' n ] in
  let total = ref 0 in
  for i = 1 to 40 do
    let block = (i, tag 'i' (n + i), [ i; i * 2; i * 3 ]) in
    let other = [| tag 'o' i; tag 'p' i |] in
    ignore (churn 40);
    if i mod 7 = 0 then Gc.full_major ();
    let (x, w, ys) = block in
    total := !total + x + sum_string w + List.fold_left ( + ) 0 ys
      + sum_string other.(0) + sum_string other.(1);
    if i mod 5 = 0 then acc := tag 's' (n + i) :: !acc
  done;
  Gc.full_major ();
  !total + List.fold_left (fun s w -> s + sum_string w) 0 !acc

(* Arms that each allocate across a collection, with a block from
   before the match alive through all of them. *)
let arms n =
  let before = tag 'q' n in
  let r =
    match n mod 4 with
    | 0 ->
        let a = (tag 'a' n, [ n; n + 1 ]) in
        ignore (churn 150); Gc.full_major ();
        sum_string (fst a) + List.length (snd a)
    | 1 ->
        let b = [| tag 'b' n; tag 'B' n; tag 'x' n |] in
        ignore (churn 150); Gc.full_major ();
        sum_string b.(0) + sum_string b.(2)
    | 2 ->
        let c = Some [ tag 'c' n; tag 'C' n ] in
        ignore (churn 150); Gc.full_major ();
        (match c with
         | Some ws -> List.fold_left (fun s w -> s + sum_string w) 0 ws
         | None -> 0)
    | _ ->
        let d = ref (tag 'd' n) in
        ignore (churn 150); Gc.full_major ();
        sum_string !d
  in
  r + sum_string before

exception Bail of string * int list

(* The handler holds its own blocks while the body it unwound held
   several, and a block from before the try crosses both. *)
let handler n =
  let before = (tag 'v' n, [ n ]) in
  let r =
    try
      let a = tag 'a' n in
      let b = [| tag 'b' n; tag 'B' n |] in
      ignore (churn 150);
      Gc.full_major ();
      if sum_string a + sum_string b.(0) > 0 then
        raise (Bail (tag 'e' n, [ n; n + 1; n + 2 ]));
      0
    with Bail (w, ys) ->
      let own = (tag 'w' n, fun x -> x * 2 + n) in
      ignore (churn 150);
      Gc.full_major ();
      sum_string w + List.fold_left ( + ) 0 ys
      + sum_string (fst own) + snd own 3
  in
  r + sum_string (fst before) + List.length (snd before)

(* Arguments staged for a callee that collects before it reads them:
   the buffer is not scanned, so the caller's frame is the only root
   the staged blocks have. *)
let callee a b c d e f =
  ignore (churn 200);
  Gc.full_major ();
  sum_string a + sum_string (snd b) + sum_string c.(1)
  + List.fold_left (fun s w -> s + sum_string w) 0 d
  + (match e with Some w -> sum_string w | None -> 0) + f 5

let staged n =
  let r1 =
    callee (tag 'a' n) (n, tag 'b' n) [| tag 'c' n; tag 'C' n |]
      [ tag 'd' n; tag 'D' n ] (Some (tag 'e' n)) (fun x -> x + n)
  in
  let r2 =
    callee (tag 'f' n) (n + 1, tag 'g' n) [| tag 'h' n; tag 'H' n |]
      [ tag 'i' n; tag 'I' n ] (Some (tag 'j' n)) (fun x -> x * 3 + n)
  in
  r1 + r2

(* Closures made one after another, each capturing a block its maker
   also held, applied after collections. *)
let closures n =
  let make c k =
    let w = tag c (n + k) in
    let ys = [ k; k + 1 ] in
    fun x -> x + sum_string w + List.fold_left ( + ) 0 ys
  in
  let f = make 'a' 1 in
  ignore (churn 100); Gc.full_major ();
  let r = f 1 in
  let g = make 'b' 2 in
  ignore (churn 100); Gc.full_major ();
  let r = r + g 2 in
  let h = make 'c' 3 in
  let i = make 'd' 4 in
  ignore (churn 100); Gc.full_major ();
  r + h 3 + i 4

(* Every level runs the same phases around the recursive call, so
   reused slots sit at several depths of the stack at once, and the
   block held across the call must survive all of them. *)
let rec deep n =
  let held = (n, tag 'r' n) in
  let before =
    let a = [| tag 'a' n; tag 'A' n |] in
    ignore (churn 30);
    sum_string a.(0) + sum_string a.(1)
  in
  if n = 0 then (Gc.full_major (); before + sum_string (snd held))
  else begin
    let below = deep (n - 1) in
    let after =
      let b = [ tag 'b' n; tag 'B' n ] in
      ignore (churn 30);
      if n mod 50 = 0 then Gc.full_major ();
      List.fold_left (fun s w -> s + sum_string w) 0 b
    in
    before + below + after + fst held mod 5 + sum_string (snd held)
  end

(* Mutual recursion through direct calls, each side phasing its own
   blocks around the call that restores its frame top. *)
let rec ping n =
  let held = tag 'p' n in
  if n <= 0 then sum_string held
  else begin
    let a = (n, tag 'a' n) in
    ignore (churn 20);
    let r = pong (n - 1) in
    r + sum_string held + sum_string (snd a) mod 13
  end
and pong n =
  let held = [| tag 'o' n; tag 'O' n |] in
  if n <= 0 then (Gc.full_major (); sum_string held.(0))
  else begin
    let b = [ tag 'b' n ] in
    ignore (churn 20);
    let r = ping (n - 1) in
    r + sum_string held.(1) + List.length b
  end

(* Tail bounces carrying a block, beside per-step blocks. *)
let rec tail n acc =
  if n = 0 then List.fold_left (fun s w -> s + sum_string w) 0 acc
  else begin
    let step = (n, tag 't' n) in
    ignore (churn 20);
    if n mod 200 = 0 then Gc.full_major ();
    tail (n - 1) (if n mod 100 = 0 then snd step :: acc else acc)
  end

let () =
  let total = ref 0 in
  for n = 1 to 30 do
    total := !total + phases n + together n + arms n + handler n
      + staged n + closures n
  done;
  Printf.printf "phases %d\n" !total;
  Printf.printf "loop %d\n" (loop_carried 7 + loop_carried 100);
  Printf.printf "deep %d\n" (deep 400);
  Printf.printf "ping %d\n" (ping 300);
  Printf.printf "tail %d\n" (tail 5000 []);
  Gc.full_major ();
  Printf.printf "again %d %d\n" (phases 41) (together 41)
