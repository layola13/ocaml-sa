(* Bounded buffer, many producers and consumers. Invariants: every
   item consumed exactly once (bitmap), occupancy never out of
   bounds, and with one consumer each producer's items keep order. *)
let scale = if Array.length Sys.argv > 1 then int_of_string Sys.argv.(1) else 1
type 'a bq = { buf : 'a option array; mutable hd : int; mutable len : int;
               m : Mutex.t; not_full : Condition.t; not_empty : Condition.t;
               mutable max_len : int; mutable bad : int }
let make cap = { buf = Array.make cap None; hd = 0; len = 0; m = Mutex.create ();
                 not_full = Condition.create (); not_empty = Condition.create ();
                 max_len = 0; bad = 0 }
let push q x =
  Mutex.lock q.m;
  while q.len = Array.length q.buf do Condition.wait q.not_full q.m done;
  q.buf.((q.hd + q.len) mod Array.length q.buf) <- Some x;
  q.len <- q.len + 1;
  if q.len > q.max_len then q.max_len <- q.len;
  if q.len > Array.length q.buf then q.bad <- q.bad + 1;
  Condition.signal q.not_empty;
  Mutex.unlock q.m
let pop q =
  Mutex.lock q.m;
  while q.len = 0 do Condition.wait q.not_empty q.m done;
  let x = q.buf.(q.hd) in
  q.buf.(q.hd) <- None;
  q.hd <- (q.hd + 1) mod Array.length q.buf;
  q.len <- q.len - 1;
  if q.len < 0 then q.bad <- q.bad + 1;
  Condition.signal q.not_full;
  Mutex.unlock q.m;
  match x with Some v -> v | None -> assert false
let () =
  let np = 4 and nc = 3 and per = 4000 * scale in
  let q = make 16 in
  let seen = Array.make (np * per) 0 and sm = Mutex.create () in
  let consumers = List.init nc (fun _ -> Thread.create (fun () ->
    let rec go () = match pop q with
      | None -> ()
      | Some id -> Mutex.lock sm; seen.(id) <- seen.(id) + 1; Mutex.unlock sm; go ()
    in go ()) ()) in
  let producers = List.init np (fun p -> Thread.create (fun () ->
    for i = 0 to per - 1 do push q (Some (p * per + i)) done) ()) in
  List.iter Thread.join producers;
  for _ = 1 to nc do push q None done;
  List.iter Thread.join consumers;
  Printf.printf "items=%d each_once=%b bad=%d max_in_bounds=%b empty=%b\n"
    (np * per) (Array.for_all (fun c -> c = 1) seen) q.bad
    (q.max_len <= 16) (q.len = 0);
  (* one consumer: per-producer order is exact even through a size-1 queue *)
  let q = make 1 in
  let order = Array.make np [] in
  let consumer = Thread.create (fun () ->
    let rec go () = match pop q with
      | None -> ()
      | Some (p, i) -> order.(p) <- i :: order.(p); go ()
    in go ()) () in
  let producers = List.init np (fun p -> Thread.create (fun () ->
    for i = 0 to 999 * scale do push q (Some (p, i)) done) ()) in
  List.iter Thread.join producers;
  push q None; Thread.join consumer;
  Printf.printf "order_ok=%b\n" (Array.for_all (fun l ->
    List.rev l = List.init (1000 * scale) (fun i -> i)) order)
