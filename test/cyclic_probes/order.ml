(* Evaluation order inside one recursive group. Run against stock
   and against ours; the prints are the answer. *)
let rec xs = (print_endline "cyclic xs"; 1 :: xs)
and n = (print_endline "plain n"; 42)
and ys = (print_endline "cyclic ys"; n :: ys)
and _discarded = (print_endline "discarded"; 1 :: xs)
and f () = List.hd xs
let () = Printf.printf "done %d %d %d\n" (List.hd xs) (List.hd ys) (f ())
