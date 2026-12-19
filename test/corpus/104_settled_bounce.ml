(* Direct call sites without a bounce test, locked against stock
   where dropping the test could go wrong. The compiler removes the
   flag test only when the callee's own body cannot set the flag, so
   the cases here mix the two shapes as tightly as the language
   allows: a non-bouncing wrapper around a million mutual turns, a
   self-tail loop that jumps rather than bounces, a function that
   bounces on one branch and answers plainly on the other, an
   exception raised at the end of a bounce chain and caught outside
   a testless site, a handler that tail-calls, an unknown closure
   that bounces inside a testless callee, and deep non-tail
   recursion through testless sites, which would corrupt the shadow
   top long before it answered if the restore had gone with the
   test. Allocation runs throughout, so the collector meets the
   frames these sites leave. *)
let rec even n = if n = 0 then true else odd (n - 1)
and odd n = if n = 0 then false else even (n - 1)
let leaf x = x * 2 + 1
let wrap n = (if even n then 10 else 20) + leaf n
let rec loop n a = if n = 0 then a else loop (n - 1) (a + leaf 0)
let mixed n = if n > 100 then even n else n = 42
let () =
  Printf.printf "%d %d %b %b %b\n" (wrap 1000000) (loop 1000000 0)
    (mixed 1000000) (mixed 42) (mixed 7)
let rec dive n = if n = 0 then raise (Failure "bottom") else dive2 (n - 1)
and dive2 n = dive n
let guarded n =
  try dive n + 1 with Failure s -> String.length s
let () = Printf.printf "%d\n" (guarded 100000)
let rec spin n = if n = 0 then 5 else spin2 (n - 1)
and spin2 n = spin n
let recover n =
  try if n < 0 then raise Exit else leaf n
  with Exit -> spin 100000
let () = Printf.printf "%d %d\n" (recover (-1)) (recover 3)
let through f n = f n + 1
let () = Printf.printf "%d\n" (through spin 100000)
let rec build n = if n = 0 then [] else (n, string_of_int n) :: build (n - 1)
let rec sum = function [] -> 0 | (n, s) :: t -> n + String.length s + sum t
let () =
  let xs = build 20000 in
  Gc.full_major ();
  Printf.printf "%d %d\n" (sum xs) (List.length (List.map leaf [ 1; 2; 3 ]))
module M = struct
  let rec a n = if n = 0 then 0 else b (n - 1) + 1
  and b n = if n = 0 then 0 else a (n - 1)
  let plain x = a 1000 + x
end
let () = Printf.printf "%d %d\n" (M.plain 1) (M.a 100000)
let inner n =
  let rec go k a = if k = 0 then a else go (k - 1) (a + 1) in
  go n 0 + leaf n
let () = Printf.printf "%d %s\n" (inner 100000) (String.concat "," (List.map string_of_int (List.map wrap [ 1; 2; 3; 4 ])))
