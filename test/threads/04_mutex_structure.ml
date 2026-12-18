(* A shared Hashtbl and a shared sorted-insert list under one mutex:
   the final contents are exact, whatever the schedule was. This is
   ococ's dominant shape (Mutex 753 sites around tables). *)
let scale = if Array.length Sys.argv > 1 then int_of_string Sys.argv.(1) else 1
let () =
  let per = 3000 * scale in
  let tbl = Hashtbl.create 1024 and m = Mutex.create () in
  let ts = List.init 6 (fun t -> Thread.create (fun () ->
    for i = 0 to per - 1 do
      let k = t * per + i in
      Mutex.lock m;
      Hashtbl.replace tbl k (string_of_int k);
      (* read-modify-write a hot key in the same section *)
      let hot = try Hashtbl.find tbl (-1) with Not_found -> "0" in
      Hashtbl.replace tbl (-1) (string_of_int (int_of_string hot + 1));
      Mutex.unlock m
    done) ()) in
  List.iter Thread.join ts;
  let ok = ref true and total = ref 0 in
  Hashtbl.iter (fun k v -> if k >= 0 then begin
    total := !total + k;
    if v <> string_of_int k then ok := false
  end) tbl;
  Printf.printf "size=%d hot=%s sum=%d ok=%b\n" (Hashtbl.length tbl)
    (Hashtbl.find tbl (-1)) !total !ok;
  (* two mutexes, consistent order, transfers keep the total *)
  let a = ref 100000 and b = ref 0 in
  let ma = Mutex.create () and mb = Mutex.create () in
  let move dir n =
    for _ = 1 to n do
      Mutex.lock ma; Mutex.lock mb;
      if dir then (decr a; incr b) else (incr a; decr b);
      Mutex.unlock mb; Mutex.unlock ma
    done in
  let ts = [Thread.create (move true) (20000 * scale);
            Thread.create (move true) (20000 * scale);
            Thread.create (move false) (15000 * scale)] in
  List.iter Thread.join ts;
  Printf.printf "a=%d b=%d total=%d\n" !a !b (!a + !b)
