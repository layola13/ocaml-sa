let () =
  Printf.printf "%d %d %d %d %b\n" (B.use 5) (B.use 5) (A.f 1 2) (B.alias ~x:1 2 3) (A.even 100000);
  Printf.printf "%d %d %d %d %d\n" (B.I.g 7) (B.I.h 7) (B.F1.get 1) (B.F2.get 1) (A.R.r 50);
  let p = A.f 1 in Printf.printf "%d %d\n" (p 2) (p 3);
  let module L = List in Printf.printf "%d\n" (L.length [1;2;3;4]);
  Printf.printf "%d %s\n" (Hashtbl.hash "x" land 0) (String.uppercase_ascii "ok")
let () =
  Printf.printf "%d %d %b %b %d %b\n" (A.selfloop 1000000 0) (A.wrap_even 100000) (A.mixed 100000) (A.mixed 42) (B.re_self 100000 7) (B.re_even 99999);
  Printf.printf "%d %d %d %d\n" (B.J.x 100000) (B.J.plain 1) (B.use2 3) (A.T.plain 2)
