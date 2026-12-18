let () =
  Unix.mkdir "d" 0o755;
  List.iter (fun n -> let oc = open_out ("d/" ^ n) in output_string oc n; close_out oc) ["b"; "a"; "c"];
  let h = Unix.opendir "d" in
  let rec all acc = match Unix.readdir h with s -> all (s :: acc) | exception End_of_file -> List.sort compare acc in
  Printf.printf "entries %s\n" (String.concat "," (all []));
  Unix.rewinddir h;
  Printf.printf "again %s\n" (String.concat "," (all []));
  Unix.closedir h;
  Unix.chmod "d/a" 0o444;
  Unix.chmod "d/b" 0o111;
  Unix.chmod "d/c" 0o000;
  let try_access p perms =
    try Unix.access p perms; "ok"
    with Unix.Unix_error (e, _, _) -> if e = Unix.EACCES then "denied" else Unix.error_message e in
  Printf.printf "a r=%s w=%s x=%s\n" (try_access "d/a" [Unix.R_OK]) (try_access "d/a" [Unix.W_OK]) (try_access "d/a" [Unix.X_OK]);
  Printf.printf "b x=%s r=%s\n" (try_access "d/b" [Unix.X_OK]) (try_access "d/b" [Unix.R_OK]);
  Printf.printf "c f=%s r=%s\n" (try_access "d/c" [Unix.F_OK]) (try_access "d/c" [Unix.R_OK]);
  Unix.chdir "d";
  Printf.printf "cwd ends %b\n" (let p = Unix.getcwd () in String.sub p (String.length p - 2) 2 = "/d");
  Unix.chdir "..";
  Unix.rename "d/a" "d/a2";
  Printf.printf "renamed %b %b\n" (Sys.file_exists "d/a2") (Sys.file_exists "d/a")
