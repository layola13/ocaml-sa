(* Shadow-mirror liveness, locked against stock under collection
   pressure. DCE now drops the mirror of a register when the
   control-flow graph proves no call can meet the value still
   mattering, so the cases here pair the shapes that lose their
   mirrors with the shapes that must keep them, and they run with
   enough churn that a wrongly dropped root is collected and read
   back as garbage rather than surviving by luck: field loads and
   match temporaries that die before the next call, a loop-carried
   accumulator whose value crosses a call on the back edge, a value
   an exception handler reads after the call that raised, partial
   and over-application where ocaml_apply allocates while the
   arguments sit in the stack buffer, closures whose captures are
   built and called in one breath, a block filled and then carried
   past a call (the contents ride on the block's own mirror), self
   tail recursion and a mutual bounce, and a branch that calls on
   one side only. *)
let churn n =
  let s = ref 0 in
  for i = 1 to n do
    let a = (i, string_of_int i, [ i; i + 1; i + 2 ]) in
    let (x, _, ys) = a in
    s := !s + x + List.length ys
  done;
  !s
type tree = Leaf of int | Node of tree * int * tree
let rec build d n =
  if d = 0 then Leaf n
  else Node (build (d - 1) (2 * n), n, build (d - 1) (2 * n + 1))
let rec sum t =
  match t with
  | Leaf n -> n
  | Node (l, n, r) ->
      let a = sum l in
      ignore (churn 30);
      a + n + sum r
let peek t =
  (* Loads that die in comparisons and arithmetic, call after. *)
  let a = match t with Node (_, n, _) -> n | Leaf n -> n in
  let b = match t with Node (Node (_, m, _), _, _) -> m | _ -> 0 in
  let c = (a + 1, b + 2, string_of_int (a * b)) in
  let (x, y, _) = c in
  x * 100 + y + churn 10 mod 7
let () =
  let t = build 10 1 in
  Printf.printf "%d %d\n" (sum t) (peek t)
let carry n =
  (* The accumulator is live across churn on every turn of the
     back edge, and the handler reads what the loop had built. *)
  let rec go i acc =
    if i = 0 then acc
    else if i = 37 then raise (Failure "stop")
    else begin
      ignore (churn 200);
      go (i - 1) ((i, string_of_int i) :: acc)
    end
  in
  try go n [] with Failure _ -> [ (-1, "caught") ]
let guarded n =
  let before = (n, [ n; n + 1; n + 2 ], string_of_int (n * 3)) in
  try
    ignore (churn 500);
    if n mod 2 = 0 then raise (Failure "even");
    before
  with Failure _ ->
    let (a, ys, s) = before in
    (a + 1000, ys, s ^ "!")
let () =
  let xs = carry 300 in
  Printf.printf "%d %s\n" (List.length xs)
    (match xs with (_, s) :: _ -> s | [] -> "-");
  List.iter
    (fun n ->
      let (a, ys, s) = guarded n in
      Printf.printf "%d %d %s\n" a (List.fold_left ( + ) 0 ys) s)
    [ 4; 5; 6; 7 ]
let many a b c d e =
  ignore (churn 300);
  let (x, _) = a and (y, _) = b and (z, _) = c in
  (x + y + z + d, e)
let () =
  (* Partial application allocates inside ocaml_apply while a, b
     and c are only in the caller's argument buffer; the finished
     call then churns before reading them. *)
  let total = ref 0 in
  for i = 1 to 200 do
    let f = many (i, string_of_int i) (i * 2, [ i ]) (i * 3, (i, i)) in
    ignore (churn 100);
    let (v, s) = f i (string_of_int (i * 10)) in
    total := !total + v + String.length s
  done;
  Printf.printf "%d\n" !total;
  (* Over-application and a closure returned through the bounce. *)
  let add3 a b c = (a, b) :: c in
  let g = fun x -> add3 x in
  let r = g (1, "a") (2, "b") [ ((3, "c"), (4, "d")) ] in
  Printf.printf "%d\n" (List.length r)
let filled n =
  (* Contents stored into a fresh block, then only the block
     crosses the call. *)
  let cell = Array.make 4 (0, "") in
  for i = 0 to 3 do
    cell.(i) <- (n + i, string_of_int (n * (i + 1)))
  done;
  ignore (churn 400);
  Gc.full_major ();
  Array.fold_left (fun a (x, s) -> a + x + String.length s) 0 cell
let closures n =
  let fs =
    List.init n (fun i ->
        let cap = (i, [ i; i * i ], string_of_int i) in
        fun () ->
          ignore (churn 50);
          let (a, ys, s) = cap in
          a + List.fold_left ( + ) 0 ys + String.length s)
  in
  ignore (churn 500);
  List.fold_left (fun a f -> a + f ()) 0 fs
let () = Printf.printf "%d %d\n" (filled 17) (closures 60)
let rec even n acc =
  if n = 0 then acc
  else odd (n - 1) ((n, string_of_int n) :: acc)
and odd n acc =
  if n = 0 then acc
  else begin
    if n mod 5000 = 0 then ignore (churn 200);
    even (n - 1) acc
  end
let rec tail n acc =
  if n = 0 then acc
  else
    let step = (n mod 97, [ n; n + 1 ]) in
    let (a, _) = step in
    tail (n - 1) (acc + a)
let branch b n =
  let v = (n, string_of_int (n * 7), [ n; n + 1; n + 2; n + 3 ]) in
  let (a, s, ys) = v in
  if b then begin
    ignore (churn 400);
    a + String.length s + List.length ys
  end
  else a + List.length ys
let () =
  let xs = even 60000 [] in
  Gc.full_major ();
  Printf.printf "%d %d %d %d %d\n" (List.length xs)
    (List.fold_left (fun a (n, s) -> a + n + String.length s) 0 xs)
    (tail 200000 0) (branch true 11) (branch false 11)
let () =
  (* Top-level and init shapes: a table built by calls, read after
     a collection. *)
  let tbl = Hashtbl.create 64 in
  for i = 1 to 500 do
    Hashtbl.replace tbl (string_of_int i) (i, [ i; i * 2 ])
  done;
  ignore (churn 1000);
  Gc.full_major ();
  let s = ref 0 in
  Hashtbl.iter (fun _ (a, ys) -> s := !s + a + List.length ys) tbl;
  Printf.printf "%d %d\n" !s (Hashtbl.length tbl)
