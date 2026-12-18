(* ococ's sqlite store shape, with cat standing in for sqlite3: a
   long-lived child on two pipes, nonblocking ends, select with a
   deadline, a sentinel line, then a kill and a reap. The real store
   forks and execs, which is the missing exit; create_process with
   redirected descriptors is the same plumbing. *)
let () =
  let in_r, in_w = Unix.pipe ~cloexec:true () in
  let out_r, out_w = Unix.pipe ~cloexec:true () in
  let pid = Unix.create_process "/bin/cat" [|"/bin/cat"|] in_r out_w out_w in
  Unix.close in_r; Unix.close out_w;
  Unix.set_nonblock in_w; Unix.set_nonblock out_r;
  let ask q =
    let payload = q ^ "\n__done__\n" in
    ignore (Unix.write_substring in_w payload 0 (String.length payload));
    let buf = Buffer.create 256 in
    let chunk = Bytes.create 8192 in
    let deadline = Unix.gettimeofday () +. 5. in
    let rec pump () =
      if String.contains (Buffer.contents buf) '_' &&
         (let s = Buffer.contents buf in String.length s >= 9 && String.sub s (String.length s - 9) 9 = "__done__\n")
      then ()
      else if Unix.gettimeofday () > deadline then failwith "deadline"
      else begin
        let r, _, _ = Unix.select [out_r] [] [] 0.5 in
        if r <> [] then begin
          match Unix.read out_r chunk 0 8192 with
          | 0 -> failwith "eof"
          | n -> Buffer.add_subbytes buf chunk 0 n
          | exception Unix.Unix_error (Unix.EAGAIN, _, _) -> ()
        end;
        pump ()
      end in
    pump ();
    Buffer.contents buf in
  Printf.printf "q1 %S\n" (ask "SELECT 1;");
  Printf.printf "q2 %S\n" (ask "SELECT 'x';");
  Unix.close in_w;
  (match Unix.waitpid [] pid with _, Unix.WEXITED c -> Printf.printf "cat exited %d\n" c | _ -> print_endline "sig");
  Unix.close out_r
