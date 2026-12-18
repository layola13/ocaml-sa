(* Counting and binary semaphores. Stock's Counting is unbounded
   above (release past the initial value works, probed) and Binary
   saturates; both print here because both are easy to get wrong. *)
let () =
  let s = Semaphore.Counting.make 2 in
  Printf.printf "v=%d\n" (Semaphore.Counting.get_value s);
  (* sequenced by hand: Printf arguments evaluate right to left *)
  let a = Semaphore.Counting.try_acquire s in
  let b = Semaphore.Counting.try_acquire s in
  let c = Semaphore.Counting.try_acquire s in
  Printf.printf "tries=%b,%b,%b v=%d\n" a b c (Semaphore.Counting.get_value s);
  Semaphore.Counting.release s; Semaphore.Counting.release s;
  Semaphore.Counting.release s;
  Printf.printf "after 3 releases v=%d\n" (Semaphore.Counting.get_value s);
  (try ignore (Semaphore.Counting.make (-1)); print_endline "neg ok"
   with e -> Printf.printf "neg: %s\n" (Printexc.to_string e));
  let b = Semaphore.Binary.make true in
  let a = Semaphore.Binary.try_acquire b in
  let c = Semaphore.Binary.try_acquire b in
  Semaphore.Binary.release b; Semaphore.Binary.release b;
  let d = Semaphore.Binary.try_acquire b in
  let e = Semaphore.Binary.try_acquire b in
  Printf.printf "binary=%b,%b,%b,%b\n" a c d e;
  (* bounded concurrency: never more than 3 inside, everyone served *)
  let sem = Semaphore.Counting.make 3 in
  let inside = ref 0 and peak = ref 0 and done_ = ref 0 and m = Mutex.create () in
  let ts = List.init 12 (fun _ -> Thread.create (fun () ->
    for _ = 1 to 30 do
      Semaphore.Counting.acquire sem;
      Mutex.lock m; incr inside;
      if !inside > !peak then peak := !inside;
      Mutex.unlock m;
      Thread.delay 0.001;
      Mutex.lock m; decr inside; incr done_; Mutex.unlock m;
      Semaphore.Counting.release sem
    done) ()) in
  List.iter Thread.join ts;
  Printf.printf "peak_at_most_3=%b peak_at_least_1=%b done=%d\n"
    (!peak <= 3) (!peak >= 1) !done_
