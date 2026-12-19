(* Unix.write on a nonblocking pipe: an error after a partial write
   answers the count that landed, and only an error with nothing
   written raises. The ordinary caller shape -- catch EAGAIN, select,
   retry from its own offset -- depends on the count, because raising
   after a partial write makes that caller send the prefix twice.
   ococ's sqrequest host frame hit exactly this at 64KB. *)
let () =
  let r, w = Unix.pipe ~cloexec:true () in
  Unix.set_nonblock w;
  let buf = Bytes.make 200000 'x' in
  let n = Unix.write w buf 0 (Bytes.length buf) in
  Printf.printf "first write landed some but not all: %b\n"
    (n > 0 && n < Bytes.length buf);
  (match Unix.write w buf n (Bytes.length buf - n) with
   | m -> Printf.printf "full pipe wrote %d more\n" m
   | exception Unix.Unix_error (Unix.EAGAIN, _, _) ->
       print_endline "full pipe raises EAGAIN with nothing written");
  (* Drain everything and count: the bytes in the pipe are the bytes
     the first write claimed, no prefix twice. *)
  Unix.set_nonblock r;
  let total = ref 0 in
  let chunk = Bytes.create 65536 in
  (try
     while true do
       let k = Unix.read r chunk 0 (Bytes.length chunk) in
       if k = 0 then raise Exit;
       total := !total + k
     done
   with Exit | Unix.Unix_error (Unix.EAGAIN, _, _) -> ());
  Printf.printf "drained equals claimed: %b\n" (!total = n);
  Unix.close r;
  Unix.close w
