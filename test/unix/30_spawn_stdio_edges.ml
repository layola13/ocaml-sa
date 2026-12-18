(* The stdio edges of create_process, pinned after the redirection
   moved into the child: a descriptor that is not open answers
   EBADF in the parent and beats a missing program to it, stdout
   and stderr swap without eating each other, one pipe serves as
   both, a close-on-exec standard descriptor requested as itself
   closes in the child, and a closed one stays closed while the
   parent's own stdout comes back exactly as it was. *)
let fd n : Unix.file_descr = Obj.magic n
let sh s = ("/bin/sh", [| "/bin/sh"; "-c"; s |])
let reap pid = ignore (Unix.waitpid [] pid)
let () =
  flush stdout;
  (try
     let p, a = sh "echo should-not-run" in
     ignore (Unix.create_process p a Unix.stdin (fd 99) Unix.stderr);
     print_endline "badfd spawned"
   with Unix.Unix_error (e, fn, a) ->
     Printf.printf "badfd %s %S ebadf=%b\n" fn a (e = Unix.EBADF));
  (try
     ignore
       (Unix.create_process "nosuchprog-xyz" [| "x" |] Unix.stdin (fd 99)
          Unix.stderr);
     print_endline "badfd+missing spawned"
   with Unix.Unix_error (e, fn, a) ->
     Printf.printf "badfd+missing %s %S ebadf=%b\n" fn a (e = Unix.EBADF));
  (* swap: the child's stdout is our stderr and the other way round *)
  flush stdout;
  let p, a = sh "echo TO-STDOUT; echo TO-STDERR >&2" in
  reap (Unix.create_process p a Unix.stdin Unix.stderr Unix.stdout);
  (* one pipe for both, stdin from a second pipe *)
  let r, w = Unix.pipe ~cloexec:true () in
  let p, a = sh "echo o; echo e >&2; exit 5" in
  let pid = Unix.create_process p a Unix.stdin w w in
  Unix.close w;
  let buf = Buffer.create 64 in
  let chunk = Bytes.create 64 in
  let rec loop () =
    let n = Unix.read r chunk 0 64 in
    if n > 0 then (Buffer.add_subbytes buf chunk 0 n; loop ())
  in
  loop ();
  Unix.close r;
  let _, st = Unix.waitpid [] pid in
  Printf.printf "same-fd %S %s\n" (Buffer.contents buf)
    (match st with Unix.WEXITED n -> "exit" ^ string_of_int n | _ -> "other");
  (* stdout onto stdin's descriptor: a source that is itself 0 *)
  flush stdout;
  let p, a = sh "echo hi; echo stdin-as-stdout-rc=$? >&2" in
  reap (Unix.create_process p a Unix.stdin Unix.stdin Unix.stderr);
  (* close-on-exec identity: closed in the child, alive here *)
  flush stdout;
  Unix.set_close_on_exec Unix.stdout;
  let p, a = sh "echo hidden; echo cloexec-rc=$? >&2" in
  reap (Unix.create_process p a Unix.stdin Unix.stdout Unix.stderr);
  Unix.clear_close_on_exec Unix.stdout;
  print_endline "parent stdout still mine";
  (* closed identity, with stdin redirected so the spawn is not the
     trivial all-identity one. The saved copy has to land above 2,
     or the copy of stdin takes stdout's number and the parent gets
     stdin back for a stdout, which is what the parent-side code
     did. *)
  flush stdout;
  let saved = Unix.dup ~cloexec:true Unix.stdout in
  let r, w = Unix.pipe ~cloexec:true () in
  Unix.close Unix.stdout;
  let p, a = sh "echo hidden; echo closed-rc=$? >&2; cat >&2" in
  let pid = Unix.create_process p a r Unix.stdout Unix.stderr in
  Unix.close r;
  ignore (Unix.write_substring w "via-stdin\n" 0 10);
  Unix.close w;
  reap pid;
  Unix.dup2 saved Unix.stdout;
  Unix.close saved;
  print_endline "parent stdout restored"
