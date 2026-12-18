(* Deterministic: everything prints after joins. Pins ids (main 0,
   then monotonic and never reused, probed), self identity, argument
   passing, discarded results, join-twice, nested creation. *)
let scale = if Array.length Sys.argv > 1 then int_of_string Sys.argv.(1) else 1
let () =
  Printf.printf "main=%d self_eq=%b\n" (Thread.id (Thread.self ()))
    (Thread.self () == Thread.self ());
  let n = 8 * scale in
  let results = Array.make n (-1) in
  let self_ids = Array.make n (-1) in
  let ts = Array.init n (fun i ->
    Thread.create (fun x ->
      self_ids.(i) <- Thread.id (Thread.self ());
      results.(i) <- x * x + 1;
      x (* discarded *)) i) in
  Array.iter Thread.join ts;
  let ids = Array.map Thread.id ts in
  let monotonic = ref true in
  for i = 1 to n - 1 do if ids.(i) <> ids.(i-1) + 1 then monotonic := false done;
  Printf.printf "n=%d first=%d monotonic=%b self_match=%b sum=%d\n" n ids.(0)
    !monotonic (ids = self_ids) (Array.fold_left (+) 0 results);
  Thread.join ts.(0);
  print_endline "join twice ok";
  (* ids are not reused after death *)
  let t = Thread.create (fun () -> ()) () in Thread.join t;
  Printf.printf "next_id_after_deaths=%d\n" (Thread.id t - ids.(n-1));
  (* nested: threads creating threads, tree of 1+3+9 *)
  let count = ref 0 in
  let m = Mutex.create () in
  let rec spawn depth =
    Mutex.lock m; incr count; Mutex.unlock m;
    if depth > 0 then begin
      let kids = List.init 3 (fun _ -> Thread.create spawn (depth - 1)) in
      List.iter Thread.join kids
    end in
  Thread.join (Thread.create spawn 2);
  Printf.printf "tree=%d\n" !count;
  (* closure capture is by value for bindings, by pointer for refs *)
  let shared = ref [] in
  let fns = List.init 4 (fun i -> fun () ->
    Mutex.lock m; shared := i :: !shared; Mutex.unlock m) in
  List.iter Thread.join (List.map (fun f -> Thread.create f ()) fns);
  Printf.printf "captured=%s\n"
    (String.concat "," (List.map string_of_int (List.sort compare !shared)))
