(* Exception channels are per-thread: a pending exception in one
   thread must never surface in another. Uncaught exceptions go to
   the handler with stock's shape, Exit and Thread.exit differ on
   finally (probed), and the default handler's stderr line is part
   of the surface. *)
let log = ref [] and m = Mutex.create ()
let note s = Mutex.lock m; log := s :: !log; Mutex.unlock m
let () =
  (* concurrent raising and catching, payloads checked per thread *)
  let n = 6 and bad = ref 0 in
  let ts = List.init n (fun t -> Thread.create (fun () ->
    for i = 1 to 4000 do
      let r = try
          if i mod 3 = 0 then raise (Failure (Printf.sprintf "t%d-%d" t i));
          if i mod 3 = 1 then raise Not_found;
          "none"
        with
        | Failure s -> s
        | Not_found -> "nf" in
      let want = if i mod 3 = 0 then Printf.sprintf "t%d-%d" t i
                 else if i mod 3 = 1 then "nf" else "none" in
      if r <> want then (Mutex.lock m; incr bad; Mutex.unlock m)
    done) ()) in
  List.iter Thread.join ts;
  Printf.printf "payload_mismatches=%d\n" !bad;
  (* finally: Exit runs it, Thread.exit does not *)
  let t = Thread.create (fun () ->
    Fun.protect ~finally:(fun () -> note "finally-Exit")
      (fun () -> raise Thread.Exit)) () in
  Thread.join t;
  let t = Thread.create (fun () ->
    Fun.protect ~finally:(fun () -> note "finally-exit")
      (fun () -> Thread.exit ())) () in
  Thread.join t;
  Printf.printf "log=%s\n" (String.concat "," (List.rev !log));
  (* a mutex released by finally when the section raises *)
  let m2 = Mutex.create () in
  let t = Thread.create (fun () ->
    (try Fun.protect ~finally:(fun () -> Mutex.unlock m2)
           (fun () -> Mutex.lock m2; failwith "inside")
     with Failure _ -> ())) () in
  Thread.join t;
  Printf.printf "mutex_free_after_raise=%b\n" (Mutex.try_lock m2);
  Mutex.unlock m2;
  (* custom uncaught handler runs in the dying thread *)
  Thread.set_uncaught_exception_handler (fun e ->
    note (Printf.sprintf "uncaught %s in %d" (Printexc.to_string e)
            (Thread.id (Thread.self ()))));
  let t = Thread.create (fun () -> failwith "boom") () in
  Thread.join t;
  Printf.printf "handler: %s (thread was %d)\n" (List.hd !log) (Thread.id t);
  (* a handler that raises falls back to the default, on stderr *)
  Thread.set_uncaught_exception_handler (fun _ -> failwith "handlerboom");
  let t = Thread.create (fun () -> failwith "boom2") () in
  Thread.join t;
  (* and the plain default *)
  Thread.set_uncaught_exception_handler Thread.default_uncaught_exception_handler;
  let t = Thread.create (fun () -> raise (Invalid_argument "plain")) () in
  Thread.join t;
  print_endline "done"
