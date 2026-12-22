(* Regression: with at least 16 threads parked in Unix.select, the
   backend epoll primitive answered a further select with an
   immediate empty result instead of waiting (found 2026-12-22
   through ococ's build_data.light: 20 MCP connect threads parked
   in select, and the sqlite pump on the main thread spun a whole
   core holding the sqlite mutex for as long as the waiters stayed
   parked). Stock blocks; the pump loop below therefore iterates
   twice, not hundreds of thousands of times. The shapes after the
   pump pin the rest of select under the same load: readiness
   arriving mid-wait, an infinite timeout, a refused descriptor
   (/dev/null counts ready at once), a closed descriptor (EBADF),
   and a signal interrupting the wait. *)

let elapsed_since t0 = Unix.gettimeofday () -. t0

let () =
  let wake = ref None in
  let waiters =
    List.init 20 (fun _ ->
        let r, w = Unix.pipe () in
        let t =
          Thread.create
            (fun () ->
              let rec park () =
                match
                  (try `Done (Unix.select [ r ] [] [] 10.0)
                   with Unix.Unix_error (Unix.EINTR, _, _) -> `Intr)
                with
                | `Done _ -> ()
                | `Intr ->
                    (match !wake with
                     | Some fd ->
                         ignore (Unix.write_substring fd "s" 0 1)
                     | None -> ());
                    park ()
              in
              park ())
            ()
        in
        (r, w, t))
  in
  Thread.delay 0.2;
  (* The sqlite-pump shape: write once, then select for the reply
     until a deadline, looping while nothing is readable. *)
  let r2, _child_w = Unix.pipe () in
  let _child_r, w2 = Unix.pipe () in
  Unix.set_nonblock r2;
  Unix.set_nonblock w2;
  let payload = "hello\n" in
  let written = ref 0 in
  let iters = ref 0 in
  let cpu0 =
    let t = Unix.times () in
    t.Unix.tms_utime +. t.Unix.tms_stime
  in
  let t0 = Unix.gettimeofday () in
  let deadline = t0 +. 0.8 in
  let rec pump () =
    incr iters;
    let remaining = deadline -. Unix.gettimeofday () in
    if remaining > 0. then begin
      let want_write = !written < String.length payload in
      let readable, writable, _ =
        Unix.select [ r2 ] (if want_write then [ w2 ] else []) [] remaining
      in
      if writable <> [] then
        written :=
          !written
          + Unix.write w2 (Bytes.of_string payload) !written
              (String.length payload - !written);
      if readable = [] then pump ()
    end
  in
  pump ();
  let cpu1 =
    let t = Unix.times () in
    t.Unix.tms_utime +. t.Unix.tms_stime
  in
  Printf.printf "pump iters_small %b waited %b cpu_small %b\n%!"
    (!iters < 100)
    (elapsed_since t0 >= 0.7 && elapsed_since t0 < 2.0)
    (cpu1 -. cpu0 < 0.4);
  (* Readiness arriving mid-wait, finite timeout. *)
  let r3, w3 = Unix.pipe () in
  ignore
    (Thread.create
       (fun () ->
         Thread.delay 0.3;
         ignore (Unix.write_substring w3 "x" 0 1))
       ());
  let t0 = Unix.gettimeofday () in
  let a, _, _ = Unix.select [ r3 ] [] [] 2.0 in
  Printf.printf "ready_under_load %b timely %b\n%!" (a = [ r3 ])
    (elapsed_since t0 >= 0.2 && elapsed_since t0 < 1.5);
  (* Readiness arriving mid-wait, infinite timeout. *)
  let r4, w4 = Unix.pipe () in
  ignore
    (Thread.create
       (fun () ->
         Thread.delay 0.3;
         ignore (Unix.write_substring w4 "y" 0 1))
       ());
  let t0 = Unix.gettimeofday () in
  let a, _, _ = Unix.select [ r4 ] [] [] (-1.0) in
  Printf.printf "infinite_under_load %b timely %b\n%!" (a = [ r4 ])
    (elapsed_since t0 >= 0.2 && elapsed_since t0 < 1.5);
  (* A refused descriptor is ready at once, load or not. *)
  let fd = Unix.openfile "/dev/null" [ Unix.O_RDONLY ] 0 in
  let t0 = Unix.gettimeofday () in
  let a, _, _ = Unix.select [ fd ] [] [] 5.0 in
  Printf.printf "refused_under_load %b fast %b\n%!" (a = [ fd ])
    (elapsed_since t0 < 1.0);
  Unix.close fd;
  (* A closed descriptor is EBADF, load or not. *)
  let dead = Unix.openfile "/dev/null" [ Unix.O_RDONLY ] 0 in
  Unix.close dead;
  (try
     ignore (Unix.select [ dead ] [] [] 0.0);
     print_endline "bad_under_load ok"
   with Unix.Unix_error (e, fn, _) ->
     Printf.printf "bad_under_load %s %b\n%!" fn (e = Unix.EBADF));
  (* A signal during the wait: the handler runs and the wait ends
     promptly, by EINTR here or by a waiter that took the EINTR
     writing the wake byte. Either shape is stock-compatible; a
     hang or a swallowed handler is not. *)
  let got = ref false in
  Sys.set_signal Sys.sigusr1 (Sys.Signal_handle (fun _ -> got := true));
  let r5, w5 = Unix.pipe () in
  wake := Some w5;
  ignore
    (Thread.create
       (fun () ->
         Thread.delay 0.3;
         Unix.kill (Unix.getpid ()) Sys.sigusr1)
       ());
  let t0 = Unix.gettimeofday () in
  let woke =
    try
      let a, _, _ = Unix.select [ r5 ] [] [] 2.0 in
      a = [ r5 ]
    with Unix.Unix_error (Unix.EINTR, _, _) -> true
  in
  Thread.delay 0.05;
  wake := None;
  Printf.printf "signal_under_load woke %b timely %b got %b\n%!" woke
    (elapsed_since t0 < 1.5) !got;
  (* Closing the write ends wakes every waiter with hangup. *)
  let t0 = Unix.gettimeofday () in
  List.iter (fun (_, w, _) -> Unix.close w) waiters;
  List.iter (fun (_, _, t) -> Thread.join t) waiters;
  Printf.printf "waiters_joined %b\n%!" (elapsed_since t0 < 2.0);
  (* One waiter, no load: EINTR itself, exactly as stock. *)
  got := false;
  let r6, _w6 = Unix.pipe () in
  ignore
    (Thread.create
       (fun () ->
         Thread.delay 0.3;
         Unix.kill (Unix.getpid ()) Sys.sigusr1)
       ());
  let t0 = Unix.gettimeofday () in
  let eintr =
    try
      ignore (Unix.select [ r6 ] [] [] 2.0);
      false
    with Unix.Unix_error (Unix.EINTR, _, _) -> true
  in
  Thread.delay 0.05;
  Printf.printf "eintr eintr %b timely %b got %b\n%!" eintr
    (elapsed_since t0 < 1.5) !got
