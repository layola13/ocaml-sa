let show a =
  for i = 0 to Array.length a - 1 do print_int a.(i); print_char ' ' done;
  print_char '|'; print_newline ()
let () =
  let a = [|10; 20; 30|] in
  show a;
  a.(1) <- a.(0) + a.(2); show a;
  print_int (Array.length [||] + Array.length a); print_newline ();
  (* patterns: empty, exact, nested, as, guard fallthrough, or *)
  let describe = function
    | [||] -> "empty"
    | [|x|] -> if x = 1 then "one" else "single"
    | [|x; y|] when x > y -> "pair down"
    | [|_; _|] -> "pair"
    | a -> if Array.length a = 3 then "three" else "many"
  in
  print_endline (describe [||] ^ " " ^ describe [|1|] ^ " " ^ describe [|9|]
                 ^ " " ^ describe [|5; 2|] ^ " " ^ describe [|2; 5|]
                 ^ " " ^ describe a ^ " " ^ describe [|1;2;3;4|]);
  print_int (match [|[|1;2|]; [|3|]|] with [|[|a;b|]; [|c|]|] -> a+b+c | _ -> 0);
  print_newline ();
  print_int (match [|7;8|] with [|x; _|] | [|x|] -> x | _ -> 0); print_newline ();
  (* the shared empty array, every path that makes one *)
  let e = [||] in
  print_int (if e == [||] && e == Array.make 0 1 && e == Array.copy [||]
                && e == Array.append [||] [||] && e == Array.sub a 0 0
                && e == Array.concat [] && e == Array.concat [[||];[||]]
                && e == Array.init 0 (fun i -> i) then 1 else 0);
  print_newline ();
  print_int (if [|1|] == [|1|] then 1 else 0); print_newline ();
  (* structural compare walks elements, then length *)
  print_int (compare [|1;2|] [|1;2;0|] + compare [||] [|0|] * 10
             + compare [|"a"|] [|"b"|] * 100 + compare [|1|] [|1|] * 1000);
  print_newline ();
  print_int (if [|1;2|] = [|1;2|] && [|1;2|] <> [|1;3|] && [|1|] < [|2|] then 1 else 0);
  print_newline ();
  (* arrays inside heap structures and back *)
  let box = ([|1;2|], Some [|"x";"yy"|], [[|3|]; [|4;5|]]) in
  (match box with
   | (a, Some s, [b; c]) ->
       a.(0) <- 9;
       print_int (a.(0) + String.length s.(1) + b.(0) + c.(1))
   | _ -> print_int 0);
  print_newline ();
  let names = [|"c"; "a"; "b"|] in
  print_endline (names.(1) ^ names.(2) ^ names.(0))
