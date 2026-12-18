(* Signal delivery, driven from outside by run.py so the same
   program runs under stock 4.14.1 and under us: READY lines tell
   the driver which signal to send, and everything printed is a
   reading the two sides have to agree on. *)

let ready s = Printf.printf "READY %s\n%!" s
let show s l =
  Printf.printf "%s [%s]\n%!" s (String.concat ";" (List.map string_of_int l))

let () =
  (* SIGALRM in a compute loop that only allocates. This is cli_wire's
     goal timer in miniature, and it is why the poll lives in
     allocation rather than only around IO. *)
  let got = ref [] in
  Sys.set_signal Sys.sigalrm
    (Sys.Signal_handle (fun n -> got := n :: !got));
  Printf.printf "alarm arm=%d\n%!" (Unix.alarm 1);
  let t0 = Unix.gettimeofday () in
  while !got = [] && Unix.gettimeofday () -. t0 < 4.0 do
    ignore (Sys.opaque_identity (Array.make 10 1))
  done;
  Printf.printf "alrm arg=%s\n%!"
    (String.concat ";" (List.map string_of_int !got));
  (* A handler that raises leaves through the allocation. *)
  Sys.set_signal Sys.sigalrm
    (Sys.Signal_handle (fun _ -> raise (Failure "boom")));
  ignore (Unix.alarm 1);
  (try
     let t0 = Unix.gettimeofday () in
     while Unix.gettimeofday () -. t0 < 4.0 do
       ignore (Sys.opaque_identity (1, 2, 3))
     done;
     print_endline "no raise"
   with Failure s -> Printf.printf "raised in alloc loop: %s\n%!" s);
  Sys.set_signal Sys.sigalrm Sys.Signal_default;
  (* Blocking read, interrupted by SIGWINCH the way notty's
     Term.event expects: the handler has already run when EINTR
     arrives. *)
  let hit = ref 0 in
  Sys.set_signal 28 (Sys.Signal_handle (fun n -> hit := n));
  let buf = Bytes.create 10 in
  ready "read";
  (try
     let n = Unix.read Unix.stdin buf 0 10 in
     Printf.printf "read n=%d hit=%d\n%!" n !hit
   with Unix.Unix_error (Unix.EINTR, f, _) ->
     Printf.printf "read EINTR %s hit=%d\n%!" f !hit);
  ready "read2";
  let n = Unix.read Unix.stdin buf 0 10 in
  Printf.printf "read2 %s\n%!" (Bytes.sub_string buf 0 n);
  (* Select, same shape. *)
  hit := 0;
  ready "select";
  (try
     let a, _, _ = Unix.select [ Unix.stdin ] [] [] 5.0 in
     Printf.printf "select ready=%d hit=%d\n%!" (List.length a) !hit
   with Unix.Unix_error (Unix.EINTR, f, _) ->
     Printf.printf "select EINTR %s hit=%d\n%!" f !hit);
  (* Sleep runs the handler and still sleeps the whole time. *)
  hit := 0;
  ready "sleep";
  let t0 = Unix.gettimeofday () in
  Unix.sleepf 0.8;
  let dt = Unix.gettimeofday () -. t0 in
  Printf.printf "sleep hit=%d full=%b\n%!" !hit (dt >= 0.75 && dt < 1.6);
  (* Masks: a blocked signal waits in the kernel, shows in
     sigpending, and its handler runs on unblock. *)
  let usr = ref 0 in
  Sys.set_signal Sys.sigusr1 (Sys.Signal_handle (fun _ -> incr usr));
  show "mask initial" (Unix.sigprocmask Unix.SIG_BLOCK []);
  show "block prev" (Unix.sigprocmask Unix.SIG_BLOCK [ Sys.sigusr1; 28 ]);
  show "mask now" (Unix.sigprocmask Unix.SIG_BLOCK []);
  ready "blocked";
  Unix.sleepf 0.3;
  Printf.printf "blocked usr=%d\n%!" !usr;
  show "pending" (Unix.sigpending ());
  show "unblock prev" (Unix.sigprocmask Unix.SIG_SETMASK []);
  Printf.printf "after unblock usr=%d\n%!" !usr;
  (* Ignore really ignores, and the previous disposition is true
     under either spelling of the number. *)
  Sys.set_signal Sys.sigusr2 Sys.Signal_ignore;
  ready "ignore";
  Unix.sleepf 0.3;
  print_endline "usr2 ignored, alive";
  let name = function
    | Sys.Signal_default -> "default"
    | Sys.Signal_ignore -> "ignore"
    | Sys.Signal_handle _ -> "handle"
  in
  Sys.set_signal 14 (Sys.Signal_handle (fun _ -> ()));
  Printf.printf "prev alrm via abstract=%s\n%!"
    (name (Sys.signal Sys.sigalrm Sys.Signal_default));
  Printf.printf "prev winch=%s\n%!" (name (Sys.signal 28 Sys.Signal_ignore));
  Printf.printf "prev winch2=%s\n%!" (name (Sys.signal 28 Sys.Signal_default));
  (* Pause returns once a handler has run. *)
  Sys.set_signal 28 (Sys.Signal_handle (fun _ -> print_endline "pause handler"));
  ready "pause";
  Unix.pause ();
  print_endline "pause returned";
  (* Sigsuspend with everything unblocked. *)
  ready "sigsuspend";
  Unix.sigsuspend [];
  print_endline "sigsuspend returned";
  (* Sys.Break interrupts a blocked channel read. *)
  Sys.catch_break true;
  ready "break";
  (try
     let _ = read_line () in
     print_endline "no break"
   with Sys.Break -> print_endline "Break caught");
  Sys.catch_break false;
  (* Timers and their rounding. *)
  let s = Unix.setitimer Unix.ITIMER_REAL { Unix.it_interval = 0.0; it_value = 5.0 } in
  Printf.printf "setitimer prev=%.1f\n%!" s.Unix.it_value;
  let g = Unix.getitimer Unix.ITIMER_REAL in
  Printf.printf "getitimer ceil=%d\n%!" (int_of_float (ceil g.Unix.it_value));
  ignore (Unix.setitimer Unix.ITIMER_REAL { Unix.it_interval = 0.0; it_value = 0.2 });
  Printf.printf "alarm0 of 0.2=%d alarm-1=%d\n%!" (Unix.alarm 0) (Unix.alarm (-1));
  Printf.printf "alarm5=%d\n%!" (Unix.alarm 5);
  Unix.sleepf 1.2;
  Printf.printf "alarm0 after 1.2=%d\n%!" (Unix.alarm 0);
  (* Stock's refusals, by name. *)
  let t n f =
    try f (); Printf.printf "%s ok\n%!" n
    with
    | Sys_error m -> Printf.printf "%s Sys_error(%s)\n%!" n m
    | Invalid_argument m -> Printf.printf "%s Invalid_argument(%s)\n%!" n m
    | Unix.Unix_error (e, f, _) ->
        Printf.printf "%s Unix_error(%s,%s)\n%!" n (Unix.error_message e) f
    | Failure m -> Printf.printf "%s Failure(%s)\n%!" n m
  in
  t "signal 0" (fun () -> Sys.set_signal 0 Sys.Signal_ignore);
  t "signal 65" (fun () -> Sys.set_signal 65 Sys.Signal_ignore);
  t "signal -999" (fun () -> Sys.set_signal (-999) Sys.Signal_ignore);
  t "sigkill handle"
    (fun () -> Sys.set_signal Sys.sigkill (Sys.Signal_handle (fun _ -> ())));
  t "sigkill ignore" (fun () -> Sys.set_signal Sys.sigkill Sys.Signal_ignore);
  t "sigstop handle"
    (fun () -> Sys.set_signal Sys.sigstop (Sys.Signal_handle (fun _ -> ())));
  t "setitimer neg"
    (fun () ->
       ignore (Unix.setitimer Unix.ITIMER_REAL
                 { Unix.it_interval = 0.0; it_value = -1.0 }));
  t "block 999+kill"
    (fun () -> show " mask" (Unix.sigprocmask Unix.SIG_BLOCK [ 999; Sys.sigkill ]));
  ignore (Unix.sigprocmask Unix.SIG_SETMASK []);
  (* The handler closure is a GC root: it captures heap nobody else
     references, collections run, and the signal still finds it
     whole. Finalisers share the queue, so one rides along. *)
  let fin = ref 0 in
  (* Made in a helper, for the reason 85_weak says: a shadow frame
     mirrors every register its function touched, so a value made
     here could sit in a slot through both collections below and
     the finaliser would be waiting on register reuse, not on the
     collector. It did exactly that once Printf stopped reusing
     the register on the way past. *)
  let reg_fin () = Gc.finalise (fun _ -> incr fin) (ref 1) in
  reg_fin ();
  let captured = Array.init 100 (fun i -> "v" ^ string_of_int i) in
  Sys.set_signal 28
    (Sys.Signal_handle
       (fun _ -> Printf.printf "gc handler sees %s %s\n%!" captured.(0) captured.(99)));
  Gc.full_major ();
  Gc.full_major ();
  ready "gc";
  Unix.sleepf 0.4;
  Printf.printf "finaliser ran=%b\n%!" (!fin = 1);
  print_endline "done"
