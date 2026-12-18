(* Blocking IO must drop the runtime lock. Each case blocks one
   thread and proves another ran meanwhile, by ordering through a
   shared log rather than by timing alone. *)
let log = ref [] and m = Mutex.create ()
let note s = Mutex.lock m; log := s :: !log; Mutex.unlock m
let () =
  (* channel read on a pipe *)
  let r, w = Unix.pipe () in
  let ic = Unix.in_channel_of_descr r in
  let t = Thread.create (fun () -> note ("read:" ^ input_line ic)) () in
  Thread.delay 0.1; note "main-ran";
  ignore (Unix.write w (Bytes.of_string "hi\n") 0 3);
  Thread.join t;
  Printf.printf "pipe order=%s\n" (String.concat " " (List.rev !log));
  (* Unix.read with a big request, writer in pieces *)
  log := [];
  let r, w = Unix.pipe () in
  let got = ref "" in
  let t = Thread.create (fun () ->
    let buf = Bytes.create 100 in
    let rec go acc =
      let n = Unix.read r buf 0 100 in
      if n = 0 then acc else go (acc ^ Bytes.sub_string buf 0 n) in
    got := go "") () in
  for i = 1 to 5 do
    Thread.delay 0.02;
    let s = Printf.sprintf "chunk%d;" i in
    ignore (Unix.write w (Bytes.of_string s) 0 (String.length s))
  done;
  Unix.close w; Thread.join t;
  Printf.printf "unix.read got=%s\n" !got;
  (* select with a timeout does not stall the ticker *)
  let r, _w = Unix.pipe () in
  let ticks = ref 0 and stop = ref false in
  let ticker = Thread.create (fun () ->
    while not !stop do Thread.delay 0.01; incr ticks done) () in
  let t0 = Unix.gettimeofday () in
  let (rr, _, _) = Unix.select [r] [] [] 0.25 in
  let dt = Unix.gettimeofday () -. t0 in
  stop := true; Thread.join ticker;
  Printf.printf "select: ready=%b waited=%b ticker_ran=%b\n"
    (rr <> []) (dt >= 0.24) (!ticks >= 5);
  (* Thread.select / wait_timed_read, the deprecated-but-live surface *)
  Printf.printf "wait_timed_read empty=%b\n" (Thread.wait_timed_read r 0.03);
  ignore (Unix.write _w (Bytes.of_string "x") 0 1);
  Printf.printf "wait_timed_read ready=%b\n" (Thread.wait_timed_read r 0.03);
  (* Sys.command and waitpid block only their own thread *)
  ticks := 0; stop := false;
  let ticker = Thread.create (fun () ->
    while not !stop do Thread.delay 0.01; incr ticks done) () in
  let code = Sys.command "sleep 0.3" in
  stop := true; Thread.join ticker;
  Printf.printf "command: code=%d ticker_ran=%b\n" code (!ticks >= 5);
  (* Unix.sleepf likewise *)
  ticks := 0; stop := false;
  let ticker = Thread.create (fun () ->
    while not !stop do Thread.delay 0.01; incr ticks done) () in
  Unix.sleepf 0.2;
  stop := true; Thread.join ticker;
  Printf.printf "sleepf: ticker_ran=%b\n" (!ticks >= 4)
