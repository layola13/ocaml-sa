(* The root test that matters most. A thread blocks -- in a pipe
   read, on a condition, on a mutex -- while its only reference to a
   deep structure sits in its own locals. The other threads churn
   and force collections with poison on. If the collector does not
   scan a blocked thread's shadow stack, the structure comes back
   poisoned or wrong. *)
let scale = if Array.length Sys.argv > 1 then int_of_string Sys.argv.(1) else 1
let deep n =
  let rec go i acc =
    if i = 0 then acc
    else go (i - 1) ((i, Printf.sprintf "value-%d" i, [| i; i * 2; i * 3 |]) :: acc)
  in go n []
let check l n =
  List.length l = n &&
  List.for_all (fun (i, s, a) -> s = Printf.sprintf "value-%d" i && a.(2) = i * 3) l
let churn rounds =
  for r = 1 to rounds do
    let junk = List.init 2000 (fun i -> (i, String.make 32 'j', [| i; r |])) in
    ignore (Sys.opaque_identity junk);
    Gc.full_major ()
  done
let () =
  let n = 3000 in
  (* blocked in a channel read, structure only in locals *)
  let r, w = Unix.pipe () in
  let ic = Unix.in_channel_of_descr r in
  let verdict = ref "?" in
  let t = Thread.create (fun () ->
    let held = deep n in
    let line = input_line ic in
    verdict := Printf.sprintf "%s held_ok=%b" line (check held n)) () in
  Thread.delay 0.05;
  churn (10 * scale);
  ignore (Unix.write w (Bytes.of_string "wake\n") 0 5);
  Thread.join t;
  Printf.printf "pipe: %s\n" !verdict;
  (* parked on a condition *)
  let m = Mutex.create () and c = Condition.create () and go = ref false in
  let t = Thread.create (fun () ->
    let held = deep n in
    Mutex.lock m;
    while not !go do Condition.wait c m done;
    Mutex.unlock m;
    verdict := Printf.sprintf "held_ok=%b" (check held n)) () in
  Thread.delay 0.05;
  churn (10 * scale);
  Mutex.lock m; go := true; Condition.signal c; Mutex.unlock m;
  Thread.join t;
  Printf.printf "condition: %s\n" !verdict;
  (* parked on a mutex another thread holds through the churn *)
  Mutex.lock m;
  let t = Thread.create (fun () ->
    let held = deep n in
    Mutex.lock m;
    verdict := Printf.sprintf "held_ok=%b" (check held n);
    Mutex.unlock m) () in
  Thread.delay 0.05;
  churn (10 * scale);
  Mutex.unlock m;
  Thread.join t;
  Printf.printf "mutex: %s\n" !verdict;
  (* deep non-tail recursion parked at the bottom: many shadow frames *)
  let go2 = ref false in
  let rec descend d =
    let mine = (d, String.make 16 'd', [| d |]) in
    if d = 0 then begin
      Mutex.lock m;
      while not !go2 do Condition.wait c m done;
      Mutex.unlock m;
      0
    end else begin
      let below = descend (d - 1) in
      let (i, s, a) = mine in
      if s <> String.make 16 'd' || a.(0) <> i then -1000000 else below + i
    end in
  let result = ref 0 in
  let t = Thread.create (fun () -> result := descend 2000) () in
  Thread.delay 0.05;
  churn (10 * scale);
  Mutex.lock m; go2 := true; Condition.broadcast c; Mutex.unlock m;
  Thread.join t;
  Printf.printf "deep_frames sum=%d expected=%d\n" !result (2000 * 2001 / 2)
