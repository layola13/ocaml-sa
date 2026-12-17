(* 数组：筛法求素数，顺便把 Array 的常用面走一遍。
   筛法本身就是数组最自然的用法——按下标原地划掉合数，
   链表在这里只会碍事。 *)

let sieve n =
  let is_prime = Array.make (n + 1) true in
  is_prime.(0) <- false;
  if n >= 1 then is_prime.(1) <- false;
  for p = 2 to n do
    if is_prime.(p) && p * p <= n then begin
      let m = ref (p * p) in
      while !m <= n do
        is_prime.(!m) <- false;
        m := !m + p
      done
    end
  done;
  is_prime

let () =
  let primes =
    sieve 100 |> Array.to_list
    |> List.mapi (fun i ok -> (i, ok))
    |> List.filter_map (fun (i, ok) -> if ok then Some i else None)
  in
  print_endline
    ("primes up to 100: "
    ^ String.concat " " (List.map string_of_int primes));
  print_endline ("count: " ^ string_of_int (List.length primes));

  let squares = Array.init 8 (fun i -> i * i) in
  Array.sort (fun a b -> compare b a) squares;
  print_endline
    ("squares, descending: "
    ^ String.concat " " (List.map string_of_int (Array.to_list squares)));
  print_endline
    ("sum: " ^ string_of_int (Array.fold_left ( + ) 0 squares));

  (* 二维数组就是数组的数组，make_matrix 给的是独立的行。 *)
  let table = Array.make_matrix 3 3 0 in
  for i = 0 to 2 do
    for j = 0 to 2 do table.(i).(j) <- (i + 1) * (j + 1) done
  done;
  Array.iter
    (fun row ->
      print_endline
        (String.concat "  " (List.map string_of_int (Array.to_list row))))
    table
