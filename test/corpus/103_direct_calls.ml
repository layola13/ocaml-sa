(* Known-code direct calls, locked against stock where the licence
   could go wrong: exact arity is the parameter group, so a reused
   partial application still reruns its default, over-application
   still goes through the runtime loop, a non-simple pattern still
   raises before the next argument exists, a callee that
   tail-bounces still finds a trampoline (a million mutual turns
   would overflow any stack that grew), exceptions cross both
   shapes, an alias keeps the old code after shadowing, captures
   differ per closure instance, arguments still run right to left,
   and a labelled hole still builds its wrapper. *)
let log = Buffer.create 256
let say s = Buffer.add_string log s; Buffer.add_char log ';'
let f ?(x = (say "def"; 10)) y z = x + y + z
let g = f 1
let () = Printf.printf "%d %d %d\n" (f 1 2) (g 2) (g 3)
let h a = fun b -> a * 100 + b
let () = Printf.printf "%d %d\n" (h 3 4) ((h 3) 5)
let p (0 | 1) y = y
let () =
  (try ignore (p 2); say "no-raise" with Match_failure _ -> say "mf");
  Printf.printf "%d\n" (p 1 42)
let rec even n = if n = 0 then true else odd (n - 1)
and odd n = if n = 0 then false else even (n - 1)
let () = Printf.printf "%b %b\n" (even 1000000) (odd 999999)
let rec boom n = if n = 0 then raise (Failure "b") else boom2 (n - 1)
and boom2 n = boom n
let () = (try ignore (boom 100); say "no" with Failure s -> say ("exn" ^ s))
let mk c = let add x = x + c in add
let a1 = mk 1 and a2 = mk 200
let alias = f
let () = Printf.printf "%d %d %d\n" (a1 1) (a2 1) (alias 1 2)
let f x = x * 7
let () = Printf.printf "%d %d\n" (f 6) (alias 1 2)
let ord a b c = a * 100 + b * 10 + c
let t n = say (string_of_int n); n
let () = Printf.printf "%d\n" (ord (t 1) (t 2) (t 3))
let lab ~a ~b ~c = a * 100 + b * 10 + c
let w = lab ~c:3
let () = Printf.printf "%d %d %b\n" (w ~a:1 ~b:2) (lab ~a:1 ~b:2 ~c:3) (w == w)
let rec fib n = if n < 2 then n else fib (n - 1) + fib (n - 2)
let () = Printf.printf "%d\n" (fib 20)
module M = struct
  let inc x = x + 1
  module N = struct let dbl x = x * 2 end
end
module I = struct include M let inc x = x + 1000 end
let () =
  Printf.printf "%d %d %d %s\n" (M.inc 1) (M.N.dbl 21) (I.inc 1)
    (String.concat "," (List.map string_of_int [ 1; 2; 3 ]))
let () = Printf.printf "%s\n" (Buffer.contents log)
