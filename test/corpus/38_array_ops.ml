let show a =
  for i = 0 to Array.length a - 1 do print_int a.(i); print_char ' ' done;
  print_char '|'; print_newline ()
let () =
  show (Array.make 4 7);
  show (Array.create 2 3);
  (* make shares the one element value *)
  let r = ref 0 in
  let rs = Array.make 3 r in
  rs.(0) := 42;
  print_int (!(rs.(2)) + (if rs.(0) == rs.(1) then 1 else 0)); print_newline ();
  show (Array.init 5 (fun i -> i * i));
  let a = [|0;1;2;3;4;5|] in
  let b = Array.copy a in b.(0) <- 99; show a; show b;
  show (Array.sub a 2 3); show (Array.sub a 6 0); show (Array.sub a 0 6);
  Array.fill a 1 3 8; show a;
  Array.fill a 6 0 1; show a;
  let c = [|0;1;2;3;4|] in Array.blit c 0 c 2 3; show c;
  let c = [|0;1;2;3;4|] in Array.blit c 2 c 0 3; show c;
  let d = Array.make 5 0 in Array.blit [|7;8;9|] 1 d 3 2; show d;
  show (Array.append [|1;2|] [|3|]);
  show (Array.append [||] [|3|]); show (Array.append [|3|] [||]);
  print_int (if Array.append [||] a == a || Array.append a [||] == a then 1 else 0);
  print_newline ();
  show (Array.concat [[|1|]; [||]; [|2;3|]; [|4|]]);
  print_int (if Array.concat [a] == a then 1 else 0); print_newline ();
  (* matrix: rows never share, except the shared empty row *)
  let m = Array.make_matrix 3 4 0 in
  for i = 0 to 2 do for j = 0 to 3 do m.(i).(j) <- i * 10 + j done done;
  show m.(0); show m.(2);
  print_int (if m.(0) == m.(1) then 1 else 0); print_newline ();
  print_int (Array.length (Array.make_matrix 0 (-1) 0)); print_newline ();
  let m0 = Array.make_matrix 2 0 0 in
  print_int (if m0.(0) == m0.(1) then 1 else 0); print_newline ();
  (* init exceptions travel, and the function ran left to right *)
  let seen = ref [] in
  (try ignore (Array.init 5 (fun i -> seen := i :: !seen; if i = 2 then failwith "x" else i))
   with Failure s -> print_endline s);
  print_int (match !seen with [2;1;0] -> 210 | _ -> 0); print_newline ()
