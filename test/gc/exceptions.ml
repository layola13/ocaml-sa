(* Roots on the exception path: the exception value itself, locals
   in frames the exception passes through, and the handler's own
   captures. Allocation happens between raise and catch. *)
exception Boom of string * int list
let churn n = let a = ref [] in
  for i = 1 to n do a := (i, string_of_int i) :: !a done; List.length !a
let rec deep n keep =
  let mine = (n, string_of_int (n * 3), List.init 8 (fun i -> n + i)) in
  if n = 0 then raise (Boom (snd3 mine, keep))
  else (try deep (n - 1) (n :: keep)
        with Boom _ as e -> let _ = churn 20 in
          if n mod 50 = 0 then raise e else raise e)
and snd3 (_, s, _) = s
let () =
  let acc = ref 0 in
  for i = 1 to 300 do
    (try deep 60 [i]
     with Boom (s, xs) ->
       let _ = churn 100 in
       acc := !acc + String.length s + List.fold_left ( + ) 0 xs mod 997)
  done;
  let v = Fun.protect ~finally:(fun () -> acc := !acc + churn 50 mod 7)
            (fun () -> List.init 100 (fun i -> string_of_int i)) in
  Printf.printf "acc=%d v=%s\n" !acc (List.nth v 99)
