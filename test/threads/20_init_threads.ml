(* Threads born during module initialization, before later top-level
   values exist. The worker must see globals initialized after it
   started once it looks, which is the case that kills any design
   that clones the shared buffer per thread at creation. *)
let ready = ref false
let m = Mutex.create ()
let c = Condition.create ()
let seen = ref "?"
let later_table = Hashtbl.create 16
let worker = Thread.create (fun () ->
  Mutex.lock m;
  while not !ready do Condition.wait c m done;
  Mutex.unlock m;
  seen := Hashtbl.find later_table "answer") ()
(* initialization continues while the worker is parked *)
let () =
  for i = 1 to 1000 do
    ignore (Sys.opaque_identity (List.init 100 (fun j -> (i, j, string_of_int j))))
  done;
  Hashtbl.replace later_table "answer" "forty-two"
let later_value = String.concat "-" ["made"; "after"; "the"; "thread"]
let () =
  Mutex.lock m; ready := true; Condition.signal c; Mutex.unlock m;
  Thread.join worker;
  Printf.printf "worker saw=%s later=%s\n" !seen later_value;
  (* an exception identifier created after a thread started, raised
     in that thread, caught in main by identity *)
  let module M = struct exception Local of int end in
  let caught = ref 0 in
  let t = Thread.create (fun () ->
    (try raise (M.Local 7) with M.Local n -> caught := n)) () in
  Thread.join t;
  Printf.printf "local exception=%d\n" !caught
