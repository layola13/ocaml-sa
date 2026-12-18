(* Finalisers and weak pointers while other threads run. Stock runs
   a finaliser in whichever thread collected (probed); we keep that,
   so this only pins counts, and a finaliser that takes a mutex and
   allocates must not wedge the collector. *)
let () =
  let m = Mutex.create () and ran = ref 0 in
  let stop = ref false in
  let bg = List.init 3 (fun _ -> Thread.create (fun () ->
    while not !stop do
      let junk = List.init 500 (fun i -> (i, string_of_int i)) in
      ignore (Sys.opaque_identity junk)
    done) ()) in
  let n = 2000 in
  (let keep = Array.init n (fun i ->
     let x = ref i in
     Gc.finalise (fun _ ->
       Mutex.lock m; incr ran; Mutex.unlock m;
       ignore (Sys.opaque_identity (List.init 10 (fun j -> j)))) x;
     x) in
   ignore (Sys.opaque_identity keep));
  Gc.full_major ();
  (* a collection in another thread may be the one that runs them *)
  let t = Thread.create (fun () -> Gc.full_major ()) () in
  Thread.join t;
  Gc.full_major ();
  stop := true; List.iter Thread.join bg;
  Printf.printf "finalisers ran=%d of %d\n" !ran n;
  (* weak: keys held by one thread survive collections from another *)
  let w = Weak.create 100 in
  let held = ref [] in
  let t = Thread.create (fun () ->
    for i = 0 to 99 do
      let s = Printf.sprintf "key-%d" i in
      Weak.set w i (Some s);
      if i mod 2 = 0 then held := s :: !held
    done;
    Thread.delay 0.2) () in
  Thread.delay 0.05;
  Gc.full_major ();
  let alive = ref 0 in
  for i = 0 to 99 do if Weak.check w i then incr alive done;
  Thread.join t;
  Printf.printf "weak even_keys_alive=%b alive_at_least_50=%b held=%d\n"
    (List.for_all (fun i -> Weak.check w i) (List.init 50 (fun i -> i * 2)))
    (!alive >= 50) (List.length !held)
