(* Stock Unix.write/write_substring is ONE write(2): on a
   nonblocking pipe larger than the pipe capacity it returns the
   partial count, it does not loop and then raise EAGAIN with the
   progress lost. Looping here spliced a second copy of the frame
   head into provider request bodies over 64KiB (the resident
   sqrequest host frame), and the gateway answered 400. *)
let () =
  let r, w = Unix.pipe () in
  Unix.set_nonblock w;
  let total = 200_000 in
  let s = String.init total (fun i -> Char.chr (33 + (i mod 90))) in
  let n = Unix.write_substring w s 0 total in
  Printf.printf "partial %b\n" (n > 0 && n < total);
  (* Caller advances by the returned count, drains, retries on
     EAGAIN: the byte stream must come out exact, no splice. *)
  Unix.set_nonblock r;
  let buf = Buffer.create total in
  let chunk = Bytes.create 65536 in
  let pos = ref n in
  let deadline = Unix.gettimeofday () +. 10.0 in
  while Buffer.length buf < total && Unix.gettimeofday () < deadline do
    (match Unix.read r chunk 0 (Bytes.length chunk) with
     | 0 -> ()
     | m -> Buffer.add_subbytes buf chunk 0 m
     | exception Unix.Unix_error (Unix.EAGAIN, _, _) -> ());
    if !pos < total then
      match Unix.write_substring w s !pos (total - !pos) with
      | m -> pos := !pos + m
      | exception Unix.Unix_error (Unix.EAGAIN, _, _) -> ()
  done;
  Printf.printf "exact %b len %d\n" (Buffer.contents buf = s)
    (Buffer.length buf);
  (* A full pipe raises EAGAIN only when nothing could be written. *)
  let rec fill () =
    let m = Unix.write_substring w s 0 total in
    if m > 0 then fill ()
  in
  (try
     fill ();
     print_endline "full no-raise"
   with Unix.Unix_error (e, fn, _) ->
     Printf.printf "full %s %b\n" fn (e = Unix.EAGAIN))
