(* Concurrent create_process, in the shape that broke ococ in
   public: every thread runs ai_core's gzip capture -- cloexec pipes
   for stdin and stdout, stderr inherited -- with its own payload,
   and the round trip has to return that payload and nothing else.
   When the parent swapped its own 0, 1 and 2 around the fork, this
   program lost or crossed nearly every round trip, wrote gzip's
   "compressed data not written to a terminal" across the TUI when
   a restore landed the terminal back on 1 inside another thread's
   window, and then hung; with the window gone it still hung two
   runs in five until the close-on-exec registry stopped losing
   concurrent updates. The open_process phase covers the channel
   routes, which share the same spawn. Only the summary prints, so
   any byte a child leaks into the real stdout is a diff. *)
let () = Sys.set_signal Sys.sigpipe Sys.Signal_ignore

let run_capture program args input =
  let in_r, in_w = Unix.pipe ~cloexec:true () in
  let out_r, out_w = Unix.pipe ~cloexec:true () in
  Unix.set_close_on_exec in_w;
  Unix.set_close_on_exec out_r;
  let pid =
    Unix.create_process program (Array.of_list (program :: args)) in_r out_w
      Unix.stderr
  in
  Unix.close in_r;
  Unix.close out_w;
  let rec wloop off =
    if off < String.length input then
      wloop
        (off + Unix.write_substring in_w input off (String.length input - off))
  in
  (try wloop 0 with Unix.Unix_error _ -> ());
  (try Unix.close in_w with Unix.Unix_error _ -> ());
  let buf = Buffer.create 4096 in
  let chunk = Bytes.create 8192 in
  let rec rloop () =
    let n = Unix.read out_r chunk 0 (Bytes.length chunk) in
    if n > 0 then (Buffer.add_subbytes buf chunk 0 n; rloop ())
  in
  rloop ();
  Unix.close out_r;
  let _, st = Unix.waitpid [] pid in
  (st, Buffer.contents buf)

let parallel nthreads iters one =
  let results = Array.make nthreads 0 in
  let threads =
    List.init nthreads (fun t ->
        Thread.create
          (fun () ->
            let ok = ref 0 in
            for i = 1 to iters do
              if (try one t i with _ -> false) then incr ok
            done;
            results.(t) <- !ok)
          ())
  in
  List.iter Thread.join threads;
  (Array.fold_left ( + ) 0 results, nthreads * iters)

let () =
  let ok, total =
    parallel 8 20 (fun tid iter ->
        let tag = Printf.sprintf "T%dI%d" tid iter in
        let payload =
          String.concat ""
            (List.init (60 + tid * 17 + iter) (fun i ->
                 Printf.sprintf "%s-%d-xyzzy\n" tag i))
        in
        let st, gz = run_capture "gzip" [ "-cn" ] payload in
        if st <> Unix.WEXITED 0 || String.length gz < 20 then false
        else
          let st2, back = run_capture "gzip" [ "-dc" ] gz in
          st2 = Unix.WEXITED 0 && back = payload)
  in
  Printf.printf "gzip ok %d/%d\n" ok total;
  let ok, total =
    parallel 6 12 (fun tid iter ->
        let tag = Printf.sprintf "P%dI%d" tid iter in
        let ic, oc, ec =
          Unix.open_process_args_full "/bin/sh"
            [| "/bin/sh"; "-c"; "cat; echo " ^ tag ^ "-err >&2" |]
            (Unix.environment ())
        in
        output_string oc (tag ^ "\n");
        close_out oc;
        let line = input_line ic in
        let eline = input_line ec in
        close_in ic;
        close_in ec;
        line = tag && eline = tag ^ "-err")
  in
  Printf.printf "open_process ok %d/%d\n" ok total
  ;
  let ok, total =
    parallel 6 12 (fun _ _ ->
        Unix.system "exit 3" = Unix.WEXITED 3 && Sys.command "true" = 0)
  in
  Printf.printf "system ok %d/%d\n" ok total
