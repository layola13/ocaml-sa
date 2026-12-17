(* Deep non-tail recursion with a live block per frame, mutual tail
   calls carrying heap arguments through the bounce buffer, and a
   self tail loop whose parameters are replaced every turn. *)
let rec build n =
  let mine = (n, string_of_int n, List.init 6 (fun i -> n - i)) in
  if n = 0 then [mine]
  else let rest = build (n - 1) in
       let _ = List.init 20 (fun i -> string_of_int (n + i)) in
       mine :: rest
let rec even n xs = if n = 0 then xs
  else odd (n - 1) (if n mod 1000 = 0 then string_of_int n :: xs else xs)
and odd n xs = if n = 0 then xs
  else even (n - 1) (if n mod 1000 = 0 then string_of_int n :: xs else xs)
let () =
  let xs = build 4000 in
  let s = List.fold_left (fun a (n, t, l) -> a + n mod 31 + String.length t + List.hd l mod 7) 0 xs in
  let ys = even 200000 [] in
  let rec loop n acc =
    if n = 0 then acc
    else loop (n - 1) (if n mod 5000 = 0 then (n, string_of_int n) :: acc
                       else (ignore (List.init 10 (fun i -> n + i)); acc)) in
  let zs = loop 100000 [] in
  Printf.printf "s=%d ys=%d %s zs=%d %d\n" s (List.length ys) (List.hd ys)
    (List.length zs) (fst (List.hd zs))
