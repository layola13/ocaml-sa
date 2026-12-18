(* Exec in place, one spawned copy of this program per case, since a
   successful exec leaves nobody behind to run the next one. The
   backend exit answers 127 with no errno for every failure, so the
   failure shapes here are what the frontend prechecks owe stock:
   ENOENT, EACCES, ENOEXEC, the bad interpreter, and glibc's /bin/sh
   fallback for the p forms. Signal 0 on a stranger rides along,
   because it landed in the same section. *)
let err f =
  try f (); print_endline "no error"
  with Unix.Unix_error (e, fn, a) ->
    Printf.printf "err %s %s %s\n" (Unix.error_message e) fn a

let child = function
  | "execv" -> Unix.execv "/bin/echo" [| "echo"; "execv"; "a b" |]
  | "execvp" -> Unix.execvp "echo" [| "echo"; "execvp" |]
  | "arg0" ->
      Unix.execv "/bin/sh" [| "myname"; "-c"; "echo zero=$0" |]
  | "execve" ->
      Unix.execve "/usr/bin/env" [| "/usr/bin/env" |] [| "A=1"; "B=x y"; "PATH=/usr/bin:/bin" |]
  | "execvpe" ->
      Unix.execvpe "sh" [| "sh"; "-c"; "echo vpe=$MARK zero=$0" |]
        [| "MARK=yes"; "PATH=/usr/bin:/bin" |]
  | "putenv" ->
      Unix.putenv "KOMODO_EXEC" "dirty";
      Unix.execv "/bin/sh" [| "sh"; "-c"; "echo putenv=$KOMODO_EXEC" |]
  | "buffered" ->
      print_string "buffered-before-exec\n";
      Unix.execvp "echo" [| "echo"; "after" |]
  | "missing" -> err (fun () -> Unix.execv "/nosuch/x" [| "x" |])
  | "noslash" -> err (fun () -> Unix.execv "echo" [| "echo" |])
  | "missing-p" -> err (fun () -> Unix.execvp "nosuch-prog-xyz" [| "x" |])
  | "plain" -> err (fun () -> Unix.execv "./plain" [| "./plain" |])
  | "dir" -> err (fun () -> Unix.execv "./adir" [| "./adir" |])
  | "enoexec" -> err (fun () -> Unix.execv "./s.sh" [| "./s.sh"; "A" |])
  | "shell-fallback" -> Unix.execvp "./s.sh" [| "custom0"; "A"; "B" |]
  | "shebang" -> Unix.execv "./h.sh" [| "custom0"; "A" |]
  | "badinterp" -> err (fun () -> Unix.execv "./bad.sh" [| "./bad.sh" |])
  | "cloexec" ->
      let keep = Unix.openfile "keep.txt" [ Unix.O_RDONLY ] 0 in
      let secret = Unix.openfile "secret.txt" [ Unix.O_RDONLY ] 0 in
      Unix.set_close_on_exec secret;
      ignore keep;
      Unix.execv "/bin/sh"
        [| "sh"; "-c";
           "for f in /proc/$$/fd/*; do readlink $f; done | grep -o \
            '[a-z]*\\.txt' | sort; echo fds-done" |]
  | "exitcode" -> Unix.execv "/bin/sh" [| "sh"; "-c"; "exit 7" |]
  | m -> Printf.printf "unknown mode %s\n" m

let status = function
  | Unix.WEXITED c -> Printf.sprintf "exited %d" c
  | Unix.WSIGNALED s -> Printf.sprintf "signaled %d" s
  | Unix.WSTOPPED s -> Printf.sprintf "stopped %d" s

let write name content mode =
  let oc = open_out name in
  output_string oc content;
  close_out oc;
  Unix.chmod name mode

let () =
  if Array.length Sys.argv > 1 then child Sys.argv.(1)
  else begin
    write "s.sh" "echo shellscript zero=$0 one=$1 two=$2\n" 0o755;
    write "h.sh" "#!/bin/sh\necho shebang zero=$0 one=$1\n" 0o755;
    write "bad.sh" "#!/nosuch/interp\necho x\n" 0o755;
    write "plain" "hi\n" 0o644;
    write "keep.txt" "k\n" 0o644;
    write "secret.txt" "s\n" 0o644;
    Unix.mkdir "adir" 0o755;
    List.iter
      (fun mode ->
        let r, w = Unix.pipe ~cloexec:true () in
        let pid =
          Unix.create_process Sys.executable_name
            [| Sys.executable_name; mode |] Unix.stdin w w
        in
        Unix.close w;
        let ic = Unix.in_channel_of_descr r in
        let rec lines acc =
          match input_line ic with
          | l -> lines (l :: acc)
          | exception End_of_file -> List.rev acc
        in
        let out = lines [] in
        close_in ic;
        Printf.printf "== %s (%s)\n" mode (status (snd (Unix.waitpid [] pid)));
        List.iter print_endline out)
      [ "execv"; "execvp"; "arg0"; "execve"; "execvpe"; "putenv";
        "buffered"; "missing"; "noslash"; "missing-p"; "plain"; "dir";
        "enoexec"; "shell-fallback"; "shebang"; "badinterp"; "cloexec";
        "exitcode" ];
    (* Signal 0: ourselves, our parent, and a pid that cannot exist
       (pid_max tops out well below this on any normal kernel). *)
    let probe label pid =
      try Unix.kill pid 0; Printf.printf "kill0 %s ok\n" label
      with Unix.Unix_error (e, fn, _) ->
        Printf.printf "kill0 %s %s %s\n" label fn (Unix.error_message e)
    in
    probe "self" (Unix.getpid ());
    probe "parent" (Unix.getppid ());
    probe "missing" 4194303
  end
