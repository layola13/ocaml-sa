(* Event is pure OCaml over Mutex/Condition in stock, and it should
   be here too -- which makes this as much a test of the condition
   core as of Event. Rendezvous, choose, poll, wrap_abort, guard. *)
let scale = if Array.length Sys.argv > 1 then int_of_string Sys.argv.(1) else 1
let () =
  let ch = Event.new_channel () in
  Printf.printf "poll empty=%b poll always=%d\n"
    (Event.poll (Event.receive ch) = None)
    (match Event.poll (Event.always 7) with Some n -> n | None -> -1);
  (try ignore (Event.poll (Event.choose [])); print_endline "choose [] ok"
   with e -> Printf.printf "choose []: %s\n" (Printexc.to_string e));
  (* rendezvous is synchronous: the sender cannot finish first *)
  let order = ref [] and m = Mutex.create () in
  let note s = Mutex.lock m; order := s :: !order; Mutex.unlock m in
  let t = Thread.create (fun () ->
    Event.sync (Event.send ch 99); note "sender-done") () in
  Thread.delay 0.1;
  note "before-recv";
  let v = Event.sync (Event.receive ch) in
  Thread.join t;
  Printf.printf "v=%d order=%s\n" v (String.concat " " (List.rev !order));
  (* a pipeline: 3 stages, exact values out the end *)
  let c1 = Event.new_channel () and c2 = Event.new_channel () in
  let n = 500 * scale in
  let stage inp outp f =
    Thread.create (fun () ->
      for _ = 1 to n do
        let x = Event.sync (Event.receive inp) in
        Event.sync (Event.send outp (f x))
      done) () in
  let a = stage c1 c2 (fun x -> x * 2) in
  let producer = Thread.create (fun () ->
    for i = 1 to n do Event.sync (Event.send c1 i) done) () in
  let sum = ref 0 in
  for _ = 1 to n do sum := !sum + Event.sync (Event.receive c2) done;
  Thread.join a; Thread.join producer;
  Printf.printf "pipeline sum=%d expected=%d\n" !sum (n * (n + 1));
  (* choose between two channels, whichever the sender picks *)
  let ca = Event.new_channel () and cb = Event.new_channel () in
  let got = ref [] in
  let consumer = Thread.create (fun () ->
    for _ = 1 to 20 do
      let v = Event.select [Event.wrap (Event.receive ca) (fun x -> ("a", x));
                            Event.wrap (Event.receive cb) (fun x -> ("b", x))] in
      got := v :: !got
    done) () in
  let pa = Thread.create (fun () ->
    for i = 1 to 10 do Event.sync (Event.send ca i) done) () in
  let pb = Thread.create (fun () ->
    for i = 1 to 10 do Event.sync (Event.send cb i) done) () in
  Thread.join consumer; Thread.join pa; Thread.join pb;
  let from tag = List.sort compare
    (List.filter_map (fun (t, x) -> if t = tag then Some x else None) !got) in
  Printf.printf "choose: a_ok=%b b_ok=%b\n"
    (from "a" = List.init 10 (fun i -> i + 1))
    (from "b" = List.init 10 (fun i -> i + 1));
  (* wrap_abort fires for the branch not taken *)
  let aborted = ref false in
  let t = Thread.create (fun () ->
    Thread.delay 0.05; Event.sync (Event.send cb 5)) () in
  let v = Event.select
    [Event.wrap_abort (Event.receive ca) (fun () -> aborted := true);
     Event.receive cb] in
  Thread.join t;
  Printf.printf "abort: v=%d aborted=%b\n" v !aborted;
  Printf.printf "guard=%d wrap=%d\n"
    (Event.sync (Event.guard (fun () -> Event.always 3)))
    (Event.sync (Event.wrap (Event.always 4) (fun x -> x * 10)));
  (* send and receive on one channel do not meet themselves *)
  Printf.printf "self rendezvous poll=%b\n"
    (Event.poll (Event.choose [Event.wrap (Event.send ch 1) (fun () -> "s");
                               Event.wrap (Event.receive ch) (fun _ -> "r")]) = None)
