let show label f =
  try f (); Printf.printf "%s: no error\n" label
  with Unix.Unix_error (e, fn, arg) ->
    Printf.printf "%s: %s | %s | %s\n" label fn arg (Unix.error_message e)
let () =
  show "stat" (fun () -> ignore (Unix.stat "nosuch"));
  show "open" (fun () -> ignore (Unix.openfile "nosuch" [Unix.O_RDONLY] 0));
  show "unlink" (fun () -> Unix.unlink "nosuch");
  Unix.mkdir "d" 0o755;
  show "mkdir again" (fun () -> Unix.mkdir "d" 0o755);
  show "rmdir missing" (fun () -> Unix.rmdir "nosuch");
  show "chdir file" (fun () ->
    let fd = Unix.openfile "f" [Unix.O_WRONLY; Unix.O_CREAT] 0o644 in
    Unix.close fd; Unix.chdir "f");
  show "readlink file" (fun () -> ignore (Unix.readlink "f"));
  show "access" (fun () -> Unix.access "nosuch" [Unix.F_OK]);
  show "excl" (fun () ->
    ignore (Unix.openfile "f" [Unix.O_WRONLY; Unix.O_CREAT; Unix.O_EXCL] 0o644));
  show "close bad" (fun () -> Unix.close (Obj.magic 99));
  show "read bad" (fun () -> ignore (Unix.read (Obj.magic 99) (Bytes.create 4) 0 4));
  show "lseek pipe" (fun () ->
    let r, _w = Unix.pipe () in ignore (Unix.lseek r 0 Unix.SEEK_SET));
  List.iter (fun e -> print_endline (Unix.error_message e))
    [Unix.E2BIG; Unix.EAGAIN; Unix.ECHILD; Unix.EPIPE; Unix.EADDRINUSE;
     Unix.ECONNREFUSED; Unix.ENOTEMPTY; Unix.ELOOP; Unix.EUNKNOWNERR 122]
