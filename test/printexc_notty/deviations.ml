(* One honest gap and one landed capability, pinned as ours. This
   program is not differential on the backtrace half: stock records
   a real backtrace once record_backtrace true runs, we record
   none, and pretending otherwise would be worse than saying so.
   Term.create is the opposite pin: it waited on the backend
   signal exit, that exit is default-on since 0.1.10, and the
   harness expects it to succeed, so a regression there fails
   loudly here. The day call-site instrumentation lands, the
   backtrace half fails loudly and somebody gets to delete it. *)
let () =
  Printexc.record_backtrace true;
  let bt =
    try
      let rec deep n = if n = 0 then failwith "deep" else deep (n - 1) in
      deep 20
    with _ -> Printexc.get_raw_backtrace ()
  in
  Printf.printf "status=%b len=%d str=[%s] callstack=%d\n"
    (Printexc.backtrace_status ())
    (Printexc.raw_backtrace_length bt)
    (Printexc.get_backtrace ())
    (Printexc.raw_backtrace_length (Printexc.get_callstack 10));
  (try
     let t = Notty_unix.Term.create () in
     Notty_unix.Term.release t;
     print_endline "Term.create ok"
   with Failure msg ->
     Printf.printf "Term.create refused: %b\n"
       (let needle = "does not deliver handlers" in
        let n = String.length needle and m = String.length msg in
        let rec go i = i + n <= m && (String.sub msg i n = needle || go (i + 1)) in
        go 0))
