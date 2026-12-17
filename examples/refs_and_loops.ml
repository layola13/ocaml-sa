(* ref、while、for：命令式的那半边也在。
   递归能写的大多能写，但状态机和原地算法用 ref 就是更直白。 *)

let () =
  (* Collatz：数一数 27 要走多少步才到 1，顺便记下最高点。 *)
  let n = ref 27 and steps = ref 0 and peak = ref 27 in
  while !n <> 1 do
    n := (if !n mod 2 = 0 then !n / 2 else 3 * !n + 1);
    incr steps;
    if !n > !peak then peak := !n
  done;
  print_endline
    ("27 takes " ^ string_of_int !steps ^ " steps, peaking at "
    ^ string_of_int !peak);

  let total = ref 0 in
  for i = 1 to 100 do total := !total + i done;
  print_endline ("1 + .. + 100 = " ^ string_of_int !total);

  let countdown = ref [] in
  for i = 5 downto 1 do countdown := !countdown @ [ i ] done;
  print_endline
    ("downto collected: "
    ^ String.concat " " (List.map string_of_int !countdown));

  (* ref 是堆上的格子，两个名字指同一个，改一个另一个看得见。 *)
  let a = ref 1 in
  let b = a in
  b := 99;
  print_endline ("aliasing: a is now " ^ string_of_int !a);

  (* 原地反转数组，两个游标往中间走。 *)
  let arr = [| 1; 2; 3; 4; 5; 6 |] in
  let i = ref 0 and j = ref (Array.length arr - 1) in
  while !i < !j do
    let t = arr.(!i) in
    arr.(!i) <- arr.(!j);
    arr.(!j) <- t;
    incr i; decr j
  done;
  print_endline
    ("reversed: "
    ^ String.concat " " (List.map string_of_int (Array.to_list arr)))
