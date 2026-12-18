(* The integration case, shaped like ococ rather than like a textbook:
   a worker pool behind a Mutex/Condition queue, a cache table, a
   subprocess spoken to over pipes (their sqlite3 pattern, here cat),
   timers, and a TUI-ish ticker selecting on a pipe. Exact totals. *)
let scale = if Array.length Sys.argv > 1 then int_of_string Sys.argv.(1) else 1
let () =
  (* work queue *)
  let q = Queue.create () and qm = Mutex.create () and qc = Condition.create () in
  let closed = ref false in
  let submit x =
    Mutex.lock qm; Queue.add x q; Condition.signal qc; Mutex.unlock qm in
  let take () =
    Mutex.lock qm;
    while Queue.is_empty q && not !closed do Condition.wait qc qm done;
    let r = if Queue.is_empty q then None else Some (Queue.take q) in
    Mutex.unlock qm; r in
  (* subprocess: one long-lived cat, requests serialized by a mutex *)
  (* cloexec, or the child inherits the write end of its own stdin
     and never sees EOF -- the first version hung on exactly this,
     under stock, which is the corpus doing its job early *)
  let (cat_in_r, cat_in_w) = Unix.pipe ~cloexec:true () in
  let (cat_out_r, cat_out_w) = Unix.pipe ~cloexec:true () in
  let pid = Unix.create_process "cat" [|"cat"|] cat_in_r cat_out_w Unix.stderr in
  Unix.close cat_in_r; Unix.close cat_out_w;
  let cat_oc = Unix.out_channel_of_descr cat_in_w in
  let cat_ic = Unix.in_channel_of_descr cat_out_r in
  let cat_m = Mutex.create () in
  let ask s =
    Mutex.lock cat_m;
    Printf.fprintf cat_oc "%s\n%!" s;
    let r = input_line cat_ic in
    Mutex.unlock cat_m; r in
  (* cache *)
  let cache = Hashtbl.create 256 and cm = Mutex.create () and hits = ref 0 in
  let cached k =
    Mutex.lock cm;
    let found = Hashtbl.find_opt cache k in
    (match found with Some _ -> incr hits | None -> ());
    Mutex.unlock cm;
    match found with
    | Some v -> v
    | None ->
      let v = ask (Printf.sprintf "value-%d" k) in
      Mutex.lock cm; Hashtbl.replace cache k v; Mutex.unlock cm; v in
  (* ticker selecting on a quiet pipe, the TUI loop's skeleton *)
  let (tick_r, tick_w) = Unix.pipe () in
  let ticks = ref 0 and stop = ref false in
  let ticker = Thread.create (fun () ->
    while not !stop do
      let (r, _, _) = Unix.select [tick_r] [] [] 0.01 in
      if r = [] then incr ticks
    done) () in
  let n = 400 * scale in
  let results = Array.make n "" in
  let workers = List.init 5 (fun _ -> Thread.create (fun () ->
    let rec go () = match take () with
      | None -> ()
      | Some i ->
        results.(i) <- cached (i mod 40);
        if i mod 17 = 0 then Thread.delay 0.001;
        go ()
    in go ()) ()) in
  for i = 0 to n - 1 do submit i done;
  Mutex.lock qm; closed := true; Condition.broadcast qc; Mutex.unlock qm;
  List.iter Thread.join workers;
  stop := true; Thread.join ticker;
  close_out cat_oc;
  let (_, status) = Unix.waitpid [] pid in
  let ok = ref true in
  Array.iteri (fun i v ->
    if v <> Printf.sprintf "value-%d" (i mod 40) then ok := false) results;
  Printf.printf "jobs=%d ok=%b cache_size=%d hits_positive=%b ticker_ran=%b cat=%s\n"
    n !ok (Hashtbl.length cache) (!hits > 0) (!ticks > 0)
    (match status with Unix.WEXITED 0 -> "exited 0" | _ -> "other");
  ignore tick_w
