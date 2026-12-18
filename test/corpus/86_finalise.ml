(* Finalisers and alarms. Cross-object order is not something stock
   promises, so nothing here depends on it; what it does promise --
   a finaliser sees its value, resurrection works, finalise_last
   really is last, an exception surfaces from the Gc call, and a
   weak pointer to a resurrected value survives -- is all checked.
   Dead values are made in helpers, for the reason 85_weak says. *)
let reg c = let x = String.make 10 'x' in Gc.finalise (fun v -> c := String.length v) x

let () =
  let c = ref 0 in
  reg c;
  Printf.printf "before %d\n" !c;
  Gc.full_major ();
  Printf.printf "finalise saw %d\n" !c;
  Gc.full_major ();
  Printf.printf "once %d\n" !c;
  (* A live value is not finalised. *)
  let live = String.make 3 'l' in
  let c2 = ref 0 in
  Gc.finalise (fun _ -> incr c2) live;
  Gc.full_major ();
  Printf.printf "live %d %s\n" !c2 live;
  (* Resurrection, and the weak pointer that has to survive it. *)
  let keep = ref None in
  let w = Weak.create 1 in
  let reg2 () =
    let x = String.make 3 'z' in
    Weak.set w 0 (Some x);
    Gc.finalise (fun v -> keep := Some v) x
  in
  reg2 ();
  Gc.full_major ();
  Printf.printf "resurrected %s weak %b\n"
    (match !keep with Some s -> s | None -> "none") (Weak.check w 0);
  (* finalise_last waits for the ordinary finalisers. *)
  let log = ref [] in
  let reg3 () =
    let x = String.make 3 'a' in
    Gc.finalise (fun _ -> log := "f" :: !log) x;
    Gc.finalise_last (fun () -> log := "last" :: !log) x
  in
  reg3 ();
  Gc.full_major ();
  Printf.printf "last round one %s\n" (String.concat "," (List.rev !log));
  Gc.full_major ();
  Printf.printf "last round two %s\n" (String.concat "," (List.rev !log));
  (* finalise_last on its own runs in the first cycle. *)
  let c3 = ref 0 in
  let reg4 () =
    let x = List.init 3 (fun i -> i) in
    Gc.finalise_last (fun () -> incr c3) x
  in
  reg4 ();
  Gc.full_major ();
  Printf.printf "last alone %d\n" !c3;
  (* Several finalisers on one value all run. *)
  let n = ref 0 in
  let reg5 () =
    let x = String.make 4 'm' in
    Gc.finalise (fun _ -> incr n) x;
    Gc.finalise (fun _ -> incr n) x;
    Gc.finalise (fun _ -> incr n) x
  in
  reg5 ();
  Gc.full_major ();
  Printf.printf "three finalisers %d\n" !n;
  (* An exception in a finaliser comes out of the Gc call. *)
  let reg6 () =
    let x = String.make 3 'q' in
    Gc.finalise (fun _ -> failwith "boom") x
  in
  reg6 ();
  (try Gc.full_major (); print_endline "no exception"
   with Failure s -> Printf.printf "finaliser raised %s\n" s);
  print_endline "still running";
  (* A finaliser that allocates and collects. *)
  let c4 = ref 0 in
  let reg7 () =
    let x = String.make 3 'c' in
    Gc.finalise
      (fun _ -> incr c4; ignore (List.init 1000 (fun i -> i)); Gc.full_major ())
      x
  in
  reg7 ();
  Gc.full_major ();
  Printf.printf "finaliser collects %d\n" !c4;
  (* Immediates and atoms refuse. *)
  (try Gc.finalise (fun _ -> ()) 42; print_endline "int ok"
   with Invalid_argument s -> Printf.printf "int %S\n" s);
  (try Gc.finalise (fun _ -> ()) [||]; print_endline "atom ok"
   with Invalid_argument s -> Printf.printf "atom %S\n" s);
  (* Alarms. *)
  let c5 = ref 0 in
  let al = Gc.create_alarm (fun () -> incr c5) in
  Gc.full_major ();
  let first = !c5 > 0 in
  Gc.delete_alarm al;
  let at = !c5 in
  Gc.full_major ();
  Printf.printf "alarm ran %b stopped %b\n" first (!c5 = at);
  Gc.finalise_release ();
  print_endline "release ok";
