(* NUL in a path. Stock rejects it before the syscall and invents
   ENOENT, but the message carries the whole string, NUL included,
   even when the part before the NUL names something real. A layer
   that hands the path to C would silently truncate it and succeed,
   which is the failure this case is here to catch. *)

let show label f =
  print_endline
    (label ^ " "
     ^ (try f () with
        | Sys_error s -> "Sys_error [" ^ String.escaped s ^ "]"
        | End_of_file -> "End_of_file"
        | Invalid_argument s -> "Invalid_argument [" ^ s ^ "]"
        | Failure s -> "Failure [" ^ s ^ "]"
        | Not_found -> "Not_found"
        | Sys_blocked_io -> "Sys_blocked_io"))

let () =
  let oc = open_out "ab" in output_string oc "real\n"; close_out oc;
  Sys.mkdir "cd" 0o755;
  show "exists" (fun () -> string_of_bool (Sys.file_exists "ab\000x"));
  show "is_dir" (fun () -> string_of_bool (Sys.is_directory "cd\000x"));
  show "open_in" (fun () -> let ic = open_in "ab\000x" in close_in ic; "ok");
  show "open_out" (fun () -> let oc = open_out "new\000x" in close_out oc; "ok");
  show "remove" (fun () -> Sys.remove "ab\000x"; "ok");
  show "ab still there" (fun () -> string_of_bool (Sys.file_exists "ab"));
  show "rename src" (fun () -> Sys.rename "ab\000x" "y"; "ok");
  show "rename dst" (fun () -> Sys.rename "ab" "y\000z"; "ok");
  show "mkdir" (fun () -> Sys.mkdir "cd\000x" 0o755; "ok");
  show "rmdir" (fun () -> Sys.rmdir "cd\000x"; "ok");
  show "chdir" (fun () -> Sys.chdir "cd\000x"; "ok");
  show "readdir" (fun () -> string_of_int (Array.length (Sys.readdir "cd\000x")));
  show "digest file" (fun () -> Digest.to_hex (Digest.file "ab\000x"));
  (* The random six hex digits in the middle cannot be compared, so
     this one prints the shape of the message instead. *)
  show "temp prefix" (fun () ->
    try let _ = Filename.temp_file ~temp_dir:"." "p\000" ".t" in "made"
    with Sys_error s ->
      "Sys_error len " ^ string_of_int (String.length s)
      ^ " head [" ^ String.escaped (String.sub s 0 4) ^ "]"
      ^ " tail [" ^ String.sub s (String.length s - 27) 27 ^ "]");
  show "command" (fun () ->
    string_of_int (Sys.command "printf 'before\\n'\000printf 'after\\n'"));
  show "getenv" (fun () -> Sys.getenv "LANG\000x");
  show "getenv_opt" (fun () ->
    match Sys.getenv_opt "LANG\000x" with None -> "None" | Some v -> "Some " ^ v);
  show "only nul" (fun () -> let ic = open_in "\000" in close_in ic; "ok");
  show "leading nul" (fun () -> string_of_bool (Sys.file_exists "\000ab"))
