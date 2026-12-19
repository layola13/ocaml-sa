(* Deferred exception checks, locked against stock. DCE now drops
   a pending-flag check when every path out of it reaches a kept
   check with the same destination, or the return, before anything
   that could tell the difference, so the cases here are the shapes
   where telling the difference is the whole program: a dummy
   result stored into a fresh block and returned with the flag
   still set, a handler that has to run in its own frame, a
   mutation after a raising call that must not happen, a field
   read off a raising call that must not dereference the dummy, a
   bounds failure and a division that must not overwrite the
   exception already on its way, nested handlers with different
   destinations, a mutual bounce that raises, lazy forcing,
   partial and over-application, and enough allocation churn that
   the collector meets the half-built blocks the deferred region
   leaves behind. *)
exception Boom of int
let churn n =
  let s = ref 0 in
  for i = 1 to n do
    let a = (i, string_of_int i, [ i; i + 1 ]) in
    let (x, _, ys) = a in
    s := !s + x + List.length ys
  done;
  !s
let boom n = if n < 0 then raise (Boom n) else (n, string_of_int n)
(* The dummy travels through fresh blocks to the return. *)
let wrapped n = Some (boom n, [ boom (n + 1) ], (n, n + 2))
let nested n = (wrapped n, wrapped (n + 10))
let () =
  List.iter
    (fun n ->
      match (try `Ok (nested n) with Boom k -> `Boom k) with
      | `Ok (Some ((a, _), _, (b, _)), _) -> Printf.printf "wrap %d %d\n" a b
      | `Ok _ -> print_endline "wrap ?"
      | `Boom k -> Printf.printf "wrap boom %d\n" k)
    [ 1; -1; -11 ]
(* A handler check never defers to a return, and the handler sees
   the state from before the raising call. *)
let () =
  let r = ref 0 in
  let f n =
    try
      let x = boom n in
      r := 99;
      x
    with Boom k -> (k, string_of_int !r)
  in
  let (a, s) = f (-3) in
  Printf.printf "handler %d %s %d\n" a s !r;
  let (b, _) = f 4 in
  Printf.printf "handler ok %d %d\n" b !r
(* Dereferencing the result keeps the check in front of the load. *)
type cell = { v : int; w : string }
let cell n = if n < 0 then raise (Boom n) else { v = n; w = "c" }
let () =
  List.iter
    (fun n ->
      Printf.printf "cell %s\n"
        (try string_of_int (cell n).v with Boom k -> "boom" ^ string_of_int k))
    [ 5; -5 ]
(* The original exception wins over a later bounds failure or
   division, because those raises write the channel. *)
let () =
  let a = [| 10; 20 |] in
  let show f =
    try string_of_int (f ())
    with
    | Boom k -> "boom" ^ string_of_int k
    | Invalid_argument _ -> "invalid"
    | Division_by_zero -> "div"
  in
  Printf.printf "bounds %s %s\n"
    (show (fun () -> let (x, _) = boom (-1) in a.(x + 99)))
    (show (fun () -> let (x, _) = boom 1 in a.(x + 99)));
  Printf.printf "div %s %s\n"
    (show (fun () -> let (x, _) = boom (-2) in 100 / (x - x)))
    (show (fun () -> let (x, _) = boom 2 in 100 / (x - x)))
(* Nested handlers: the inner destination is not the outer one. *)
let () =
  let f n =
    try
      (try Some (boom n) with Boom k when k = -1 -> None)
    with Boom k -> Some (k * 100, "outer")
  in
  List.iter
    (fun n ->
      match f n with
      | Some (a, s) -> Printf.printf "nest %d %s\n" a s
      | None -> print_endline "nest none")
    [ 1; -1; -2 ]
(* A mutual bounce that raises, with fresh blocks on the way back. *)
let rec ping n = if n = 0 then raise (Boom 7) else pong (n - 1)
and pong n = if n = 0 then (0, "pong") else ping (n - 1)
let () =
  Printf.printf "bounce %s\n"
    (try
       let (a, s) = (Some (ping 10000), "x") |> fun (o, _) ->
         match o with Some p -> p | None -> (0, "") in
       string_of_int a ^ s
     with Boom k -> "boom" ^ string_of_int k)
(* Lazy, partial and over-application, each raising inside. *)
let () =
  let lz = lazy (boom (-4)) in
  Printf.printf "lazy %s %s\n"
    (try let (a, _) = Lazy.force lz in string_of_int a
     with Boom k -> "boom" ^ string_of_int k)
    (try let (a, _) = Lazy.force lz in string_of_int a
     with Boom k -> "again" ^ string_of_int k);
  let add3 a b c = (a + b + c, "sum") in
  let p = add3 (fst (boom 1)) in
  Printf.printf "partial %s\n"
    (try let (a, _) = p (fst (boom (-1))) 3 in string_of_int a
     with Boom k -> "boom" ^ string_of_int k);
  let mk n = fun m -> if m < 0 then raise (Boom m) else (n + m, "mk") in
  Printf.printf "over %s %s\n"
    (try let (a, _) = mk 1 2 in string_of_int a with Boom k -> "b" ^ string_of_int k)
    (try let (a, _) = mk 1 (-2) in string_of_int a with Boom k -> "b" ^ string_of_int k)
(* Lists and records built around raising calls, under churn, so a
   half-built private block meets the collector with the flag set. *)
let () =
  let rec go i acc =
    if i = 0 then acc
    else begin
      ignore (churn 300);
      go (i - 1) ((boom (if i = 13 then -13 else i)) :: acc)
    end
  in
  Printf.printf "list %s\n"
    (try string_of_int (List.length (go 40 []))
     with Boom k -> "boom" ^ string_of_int k);
  let base = { v = 1; w = "base" } in
  Printf.printf "record %s %d\n"
    (try
       let c = { base with v = fst (boom (-6)) } in
       string_of_int c.v
     with Boom k -> "boom" ^ string_of_int k)
    base.v
(* Exception identity survives the deferral, and a finaliser-style
   explicit collection between blocks changes nothing. *)
let () =
  let e = Boom 42 in
  let raise_it () = raise e in
  Printf.printf "ident %b\n"
    (try ignore (Some (raise_it (), (1, 2, 3))); false
     with e' -> e' == e);
  let f n =
    let a = (n, [ n; n + 1 ]) in
    Gc.minor ();
    let b = boom n in
    (a, b, Some (n * 2))
  in
  Printf.printf "gc %s\n"
    (try let ((a, _), (b, _), _) = f 3 in string_of_int (a + b)
     with Boom k -> "boom" ^ string_of_int k);
  Printf.printf "gc %s\n"
    (try let ((a, _), (b, _), _) = f (-3) in string_of_int (a + b)
     with Boom k -> "boom" ^ string_of_int k)
(* A loop that only allocates still hears its exceptions: the raise
   comes from a call in the loop, and the back edge keeps a check
   in every turn. *)
let () =
  let count = ref 0 in
  (try
     for i = 1 to 100000 do
       let _ = (i, string_of_int i, [ i; i + 1; i + 2 ]) in
       if i = 5000 then ignore (boom (-5000));
       count := i
     done
   with Boom k -> Printf.printf "loop boom %d at %d\n" k !count)
