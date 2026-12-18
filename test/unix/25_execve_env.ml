(* What the true execve changed: an environment far past the old
   7.9KB staging budget, an empty environment that is really empty,
   and SIGPIPE crossing the exec only when the program ignored it on
   purpose. Every shape forks first, because that is where ococ's
   execs live. *)

let run_child f =
  let r, w = Unix.pipe ~cloexec:true () in
  match Unix.fork () with
  | 0 ->
      Unix.dup2 w Unix.stdout;
      Unix.dup2 w Unix.stderr;
      Unix.close r; Unix.close w;
      (try f ()
       with Unix.Unix_error (e, fn, arg) ->
         Printf.printf "child raised %s %s %s\n%!" fn
           (Unix.error_message e) arg);
      Unix._exit 127
  | pid ->
      Unix.close w;
      let buf = Buffer.create 4096 in
      let chunk = Bytes.create 4096 in
      let rec drain () =
        match Unix.read r chunk 0 4096 with
        | 0 -> ()
        | n -> Buffer.add_subbytes buf chunk 0 n; drain ()
      in
      drain ();
      Unix.close r;
      let _, st = Unix.waitpid [] pid in
      (Buffer.contents buf,
       match st with Unix.WEXITED c -> c | _ -> -1)

let () =
  (* Twenty kilobytes of environment plus two hundred small entries:
     the old route refused this by name, and /usr/bin/env would have
     put every byte of it on a command line /proc can read. *)
  let big = String.make 20000 'x' in
  let env =
    Array.append
      [| "BIG=" ^ big; "MARK=fat"; "PATH=/usr/bin:/bin" |]
      (Array.init 200 (fun i -> Printf.sprintf "V%d=v%d" i i))
  in
  let out, code =
    run_child (fun () ->
        Unix.execve "/bin/sh"
          [| "/bin/sh"; "-c";
             "echo len=${#BIG} mark=$MARK v199=$V199; \
              tr '\\0' ' ' < /proc/$$/cmdline | wc -c" |]
          env)
  in
  Printf.printf "fat env (%d):\n%s%!" code out;

  let out, code =
    run_child (fun () ->
        Unix.execve "/usr/bin/env" [| "env" |] [||])
  in
  Printf.printf "empty env (%d): %S\n%!" code out;

  (* argv0 is the caller's, not the path's. *)
  let out, code =
    run_child (fun () ->
        Unix.execv "/bin/sh" [| "custom-zero"; "-c"; "echo zero=$0" |])
  in
  Printf.printf "argv0 (%d): %s%!" code out;

  (* SIGPIPE: the default crosses as the default, a deliberate ignore
     crosses as an ignore. The shell reports its own disposition by
     surviving or not. *)
  let pipe_probe () =
    Unix.execv "/bin/sh"
      [| "/bin/sh"; "-c"; "kill -PIPE $$; echo sigpipe-ignored-alive" |]
  in
  let out, code = run_child pipe_probe in
  Printf.printf "sigpipe default: code=%d out=%S\n%!" code out;
  Sys.set_signal Sys.sigpipe Sys.Signal_ignore;
  let out, code = run_child pipe_probe in
  Printf.printf "sigpipe ignored: code=%d out=%S\n%!" code out;

  (* A failure the prechecks cannot see still names its errno. The
     program is executable when checked and gone by the time execve
     runs only in a race, so this uses the honest ordinary names. *)
  let out, code =
    run_child (fun () -> Unix.execv "/nonexistent-xyz" [| "x" |])
  in
  Printf.printf "enoent (%d): %s%!" code out
