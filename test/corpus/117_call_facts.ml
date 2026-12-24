(* Direct call sites that owe no exception check and no shadow-top
   restore, locked against stock where dropping either could go
   wrong. The compiler removes the check only when the callee's own
   body cannot return with the exception flag set and cannot
   bounce, and the restore only when the callee pushes no shadow
   frame in the shipped text -- a body with no collection point has
   its mirrors pruned and its frame shrunk away. The cases mix the
   shapes as tightly as the language allows: plain leaves called
   inside handlers and in deep non-tail recursion (a wrong restore
   would corrupt the shadow top long before answering), a leaf that
   only writes through the barrier, a raising leaf whose check must
   stay, a bouncing mutual pair whose check must stay, a wrapper
   around a leaf that itself allocates, and enough allocation churn
   that the collector meets the frames these sites leave. *)
let leaf x = x * 2 + 1
let pair_leaf x = (x + 1, x + 2)
let set_leaf r x = r := x
let len_leaf a = Array.length a
let boom_leaf x = if x < 0 then raise (Failure "leaf") else x + 1
let rec even n = if n = 0 then true else odd (n - 1)
and odd n = if n = 0 then false else even (n - 1)
let rec deep n = if n = 0 then leaf 0 else leaf n + deep (n - 1)
let rec churn n acc =
  if n = 0 then acc
  else churn (n - 1) ((leaf n, string_of_int n) :: acc)
let guarded x =
  try leaf x + boom_leaf x with Failure s -> String.length s
let () =
  let r = ref 0 in
  set_leaf r (leaf 20);
  let (a, b) = pair_leaf !r in
  Printf.printf "%d %d %d %d %d\n" !r a b (len_leaf [| 1; 2; 3 |])
    (guarded 10);
  Printf.printf "%d %d %b %b\n" (guarded (-1)) (deep 50000)
    (even 100000) (odd 100000);
  let xs = churn 20000 [] in
  Gc.full_major ();
  Printf.printf "%d %d\n" (List.length xs)
    (List.fold_left (fun s (x, _) -> s + leaf x) 0 xs)
let wrap x =
  let ys = [ leaf x; leaf (x + 1); leaf (x + 2) ] in
  List.fold_left ( + ) 0 ys
let () = Printf.printf "%d %d\n" (wrap 100) (wrap (-50))
