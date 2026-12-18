(* Neighbours that threads expose. Atomic must be exact; Lazy in
   4.14 has no lock, so a second forcer during the computation sees
   Undefined (probed) -- the case pins that rather than asking for
   something better than stock. *)
let () =
  let a = Atomic.make 0 in
  let ts = List.init 6 (fun _ -> Thread.create (fun () ->
    for _ = 1 to 20000 do Atomic.incr a done) ()) in
  List.iter Thread.join ts;
  Printf.printf "atomic incr=%d\n" (Atomic.get a);
  let a = Atomic.make 0 in
  let ts = List.init 6 (fun _ -> Thread.create (fun () ->
    for _ = 1 to 5000 do
      let rec cas () =
        let v = Atomic.get a in
        if not (Atomic.compare_and_set a v (v + 1)) then cas () in
      cas ()
    done) ()) in
  List.iter Thread.join ts;
  Printf.printf "atomic cas=%d fetch_and_add=%d now=%d exchange=%d\n"
    (Atomic.get a) (Atomic.fetch_and_add a 10) (Atomic.get a)
    (Atomic.exchange a (-1));
  (* lazy: computed once when uncontended *)
  let runs = ref 0 in
  let l = lazy (incr runs; 42) in
  let ts = List.init 5 (fun _ -> Thread.create (fun () ->
    ignore (Lazy.force l)) ()) in
  (* note: uncontended only because the body does not block; a tick
     cannot land between blackholing and the result store unless
     the body allocates enough, and this one does not *)
  List.iter Thread.join ts;
  Printf.printf "lazy runs=%d value=%d\n" !runs (Lazy.force l);
  (* lazy with a blocking body: the second forcer sees Undefined *)
  let l = lazy (Thread.delay 0.3; 42) in
  let r = Array.make 2 "?" in
  let f i = Thread.create (fun () ->
    r.(i) <- (try string_of_int (Lazy.force l)
              with Lazy.Undefined -> "Undefined")) () in
  let a = f 0 in Thread.delay 0.05; let b = f 1 in
  Thread.join a; Thread.join b;
  Printf.printf "lazy race: first=%s second=%s final=%d\n" r.(0) r.(1) (Lazy.force l)
