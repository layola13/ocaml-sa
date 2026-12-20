(* A type-annotated parameter is an alias over a wildcard in the
   Typedtree, and the compiler now groups it with its neighbours
   instead of currying there -- unless a default is in the group,
   because stock runs a pending default's effect as soon as the
   annotated parameter arrives and does not rerun it for a reused
   partial application. What must not move: Match_failure timing
   for a following real pattern, default timing and counts in
   every position, labelled and optional annotated parameters,
   partial reuse, over-application, and the alias shapes that are
   not this one ((x as y), ((0|1) as x)). *)
type mont = { n : int; k : int }

let () =
  let mont_mul (m : mont) (a : int) (b : int) = m.n * a + b + m.k in
  let m = { n = 100; k = 7 } in
  Printf.printf "mont=%d partial=%d reuse=%d\n" (mont_mul m 3 4)
    ((mont_mul m) 3 4)
    (let p = mont_mul m 3 in p 4 + p 40);
  let f (x : int) (y : int) z = x + y + z in
  let p = f 1 in
  Printf.printf "annot=%d %d %d\n" (f 1 2 3) (p 2 3) (p 10 20);
  let t ((a : int), b) c = a + b + c in
  let u ((a, b) : int * int) c = a * b + c in
  let j (_ : int) c = c * 2 in
  let w (_ as x) y = x + y in
  Printf.printf "tuple=%d %d any=%d aliasany=%d\n" (t (1, 2) 3)
    ((t (4, 5)) 6 + u (3, 4) 5) (j 99 21) (w 10 5 + (w 1) 2);
  (* Match_failure timing: the bad pattern raises when it arrives,
     annotated neighbours or not, and not before. *)
  let g (x : int) (0 | 1 as y) z = x + y + z in
  let try_ s h =
    try Printf.printf "%s=%d\n" s (h ())
    with Match_failure _ -> Printf.printf "%s=Match_failure\n" s
  in
  try_ "bad-partial1" (fun () -> let _ = g 10 in 0);
  try_ "bad-partial2" (fun () -> let _ = g 10 5 in 0);
  try_ "bad-ok" (fun () -> g 10 1 2);
  let v ((0 | 1) as x) y = x + y in
  try_ "alias-pat-partial" (fun () -> let _ = v 5 in 0);
  let h (x as y) z = x + y + z in
  Printf.printf "alias-var=%d %d\n" (h 3 4) ((h 10) 1);
  (* Default timing and rerun counts, probed against stock. *)
  let c = ref 0 in
  let d ?(x = (incr c; 5)) (y : int) z = x + y + z in
  let p = d 1 in
  Printf.printf "def-annot p c=%d" !c;
  let a = p 2 and b = p 3 in
  Printf.printf " reuse=%d,%d c=%d\n" a b !c;
  let c = ref 0 in
  let d ?(x = (incr c; 5)) y z = x + y + z in
  let p = d 1 in
  Printf.printf "def-plain p c=%d" !c;
  let a = p 2 and b = p 3 in
  Printf.printf " reuse=%d,%d c=%d\n" a b !c;
  let c = ref 0 in
  let d ?(x = (incr c; 5)) ((y : int), b) z = x + y + b + z in
  let p = d (1, 2) in
  Printf.printf "def-tuple-annot p c=%d" !c;
  let a = p 3 and b = p 4 in
  Printf.printf " reuse=%d,%d c=%d\n" a b !c;
  let c = ref 0 in
  let d (y : int) ?(x = (incr c; 5)) () z = x + y + z in
  let p = d 1 in
  Printf.printf "annot-def p c=%d" !c;
  let q = p () in
  Printf.printf " q c=%d" !c;
  let r = q 2 in
  Printf.printf " r=%d c=%d\n" r !c;
  (* Labels, optionals and over-application through annotated
     groups. *)
  let l ~(x : int) ~(y : int) z = x * 100 + y * 10 + z in
  Printf.printf "labels=%d %d %d\n" (l ~y:2 ~x:1 3) ((l ~x:1) ~y:2 3)
    ((l ~y:2) ~x:1 3);
  let o ?(x = 5) (y : int) = x + y in
  Printf.printf "opt=%d %d\n" (o 1) (o ~x:10 1);
  let over (x : int) (y : int) z = x + y + z in
  let maker (x : int) = fun (y : int) z -> x + y + z in
  Printf.printf "over=%d maker=%d\n" (over 1 2 3) (maker 1 2 3);
  let rec loop (n : int) (acc : int) =
    if n = 0 then acc else loop (n - 1) (acc + n)
  in
  Printf.printf "tail=%d\n" (loop 100000 0)
