(* Error shapes probed from stock 4.14.1: the Sys_error messages are
   part of the surface, so this prints them verbatim. *)
let show name f =
  match f () with
  | () -> Printf.printf "%s: ok\n" name
  | exception e -> Printf.printf "%s: %s\n" name (Printexc.to_string e)
let () =
  let m = Mutex.create () in
  show "unlock unlocked" (fun () -> Mutex.unlock m);
  Mutex.lock m;
  show "recursive lock" (fun () -> Mutex.lock m);
  Printf.printf "try_lock own=%b\n" (Mutex.try_lock m);
  let other = ref "" in
  let t = Thread.create (fun () ->
    other := (try Mutex.unlock m; "ok" with e -> Printexc.to_string e);
    Printf.printf "try_lock other=%b\n%!" (Mutex.try_lock m)) () in
  Thread.join t;
  Printf.printf "unlock other's: %s\n" !other;
  Mutex.unlock m;
  show "unlock again" (fun () -> Mutex.unlock m);
  let c = Condition.create () in
  show "condition wait without mutex" (fun () -> Condition.wait c m);
  show "signal no waiters" (fun () -> Condition.signal c);
  show "broadcast no waiters" (fun () -> Condition.broadcast c);
  show "kill" (fun () -> Thread.kill (Thread.self ()));
  show "marshal mutex" (fun () -> ignore (Marshal.to_string m []));
  show "marshal thread" (fun () -> ignore (Marshal.to_string (Thread.self ()) []));
  show "marshal condition" (fun () -> ignore (Marshal.to_string c []));
  Printf.printf "mutex eq self=%b distinct=%b\n" (m == m) (Mutex.create () != m)
