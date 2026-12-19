(* Entry invariants, locked against stock where sharing them could go
   wrong. The GC state pointer, the end of a function's own shadow
   frame and one register per constant all live in the prologue now,
   so the cases here are the ones that would expose a definition that
   does not dominate its uses or a top that is not where the prologue
   said it was: constants whose first use sits in one branch and
   whose later uses sit in the other and after the join, direct calls
   interleaved with unknown closures, lazy forcing, exceptions and
   enough allocation that the collector meets the frames, deep
   non-tail recursion through direct sites (a wrong top corrupts the
   shadow stack long before it answers), a loop that allocates and
   calls on every turn so the tick and the restore take turns,
   sized integers and float bit patterns that share the constant
   table with plain immediates, and top-level work, because an init
   chunk and main itself get their invariants in different places. *)
let pick b =
  let a = if b then (1, 1, 1) else (2, 2, 2) in
  let c = if b then 2 else 1 in
  (a, c, 1, 2, 1, 2)
let () =
  let show ((x, y, z), c, p, q, r, s) =
    Printf.printf "%d%d%d %d %d%d%d%d\n" x y z c p q r s
  in
  show (pick true);
  show (pick false)
let leaf x = x * 3 + 1
let allocy n = (n, string_of_int n, [ n; n + 1; 1; 1 ])
let rec dive n =
  if n = 0 then []
  else
    let here = allocy n in
    let rest = dive (n - 1) in
    here :: rest
let () =
  let xs = dive 20000 in
  Gc.full_major ();
  Printf.printf "%d %d %s\n" (List.length xs)
    (List.fold_left (fun a (n, _, _) -> a + n) 0 xs)
    (match xs with (_, s, _) :: _ -> s | [] -> "-")
let boom n = if n = 0 then raise (Failure "x") else allocy n
let guard n =
  try
    let a = boom n in
    let b = leaf n in
    (a, b, 1, 1)
  with Failure _ -> (allocy 7, leaf 7, 1, 1)
let through f n = (f n, allocy n, 1)
let lz = lazy (allocy 9)
let () =
  let (a, b, _, _) = guard 0 in
  let (c, d, _, _) = guard 5 in
  let (e, _, _) = through allocy 3 in
  let (n, s, _) = Lazy.force lz in
  Printf.printf "%d %d %d %d %d %d %s\n" (match a with n, _, _ -> n) b
    (match c with n, _, _ -> n) d (match e with n, _, _ -> n) n s
let () =
  let acc = ref [] in
  for i = 1 to 200000 do
    if i mod 1000 = 0 then acc := allocy (leaf i) :: !acc;
    ignore (allocy i)
  done;
  Gc.full_major ();
  Printf.printf "%d %d\n" (List.length !acc)
    (match !acc with (n, _, _) :: _ -> n | [] -> 0)
let rec spin n a = if n = 0 then a else spin (n - 1) (a + leaf 0)
let () =
  let n = ref 0 in
  while !n < 1000000 do
    incr n
  done;
  Printf.printf "%d %d\n" !n (spin 1000000 0)
let sized () =
  ( Int64.add 4611686018427387903L 1L,
    Int32.mul 12345l 12345l,
    Nativeint.of_int 42,
    1.5, 1.5, max_int, min_int, 1, 1 )
let () =
  let (a, b, c, d, e, f, g, _, _) = sized () in
  Printf.printf "%Ld %ld %nd %g %b %d %d\n" a b c (d +. e) (d = e) f g
(* Top level: the init chunk allocates, calls known code directly and
   repeats its constants, and main's own frame carries the rest. *)
let top = (allocy 11, leaf 11, 1, 1, dive 100)
let () =
  let ((n, s, _), b, _, _, xs) = top in
  Printf.printf "%d %s %d %d %d\n" n s b (List.length xs) (leaf 1 + leaf 1)
