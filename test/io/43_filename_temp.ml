(* Temporary files. The names are random, so the program prints
   their shape -- directory, prefix, six hex digits, suffix, that
   the file exists -- and then renames each one to a fixed name, so
   the tree comparison still gets to check the bytes and the
   permission bits. One leftover rides on the harness's ignore glob
   instead, for the case a program cannot rename its way out of. *)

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

let is_hex s =
  let ok = ref (String.length s = 6) in
  String.iter (fun c -> if not (('0' <= c && c <= '9')
                                || ('a' <= c && c <= 'f')) then ok := false) s;
  !ok
let shape label path prefix suffix =
  let base = Filename.basename path in
  let plen = String.length prefix and slen = String.length suffix in
  print_endline
    (label ^ " dir [" ^ Filename.dirname path ^ "]"
     ^ " prefix " ^ string_of_bool (String.sub base 0 plen = prefix)
     ^ " hex6 " ^ string_of_bool (is_hex (String.sub base plen 6))
     ^ " suffix " ^ string_of_bool (String.sub base (plen + 6) slen = suffix)
     ^ " exact-length " ^ string_of_bool (String.length base = plen + 6 + slen)
     ^ " exists " ^ string_of_bool (Sys.file_exists path))
let () =
  print_endline ("temp dir [" ^ Filename.get_temp_dir_name () ^ "]");
  let n = Filename.temp_file ~temp_dir:"." "pfx-" ".tmp" in
  shape "temp_file" n "pfx-" ".tmp";
  let ic = open_in_bin n in
  print_endline ("starts empty " ^ string_of_int (in_channel_length ic));
  close_in ic;
  Sys.rename n "temp-renamed";
  let n = Filename.temp_file ~temp_dir:"." "" "" in
  shape "temp_file bare" n "" "";
  Sys.remove n;
  Sys.mkdir "td" 0o755;
  let n, oc = Filename.open_temp_file ~temp_dir:"td" "work-" ".dat" in
  shape "open_temp_file" n "work-" ".dat";
  output_string oc "temp content\n"; close_out oc;
  Sys.rename n "td/open-renamed";
  let n, oc =
    Filename.open_temp_file ~mode:[Open_binary] ~perms:0o640
      ~temp_dir:"td" "bin-" ".bin"
  in
  shape "open_temp_file binary" n "bin-" ".bin";
  output_binary_int oc 0x12345678; close_out oc;
  Sys.rename n "td/bin-renamed";
  (* Two at once are two files. *)
  let a = Filename.temp_file ~temp_dir:"td" "x-" ".t" in
  let b = Filename.temp_file ~temp_dir:"td" "x-" ".t" in
  print_endline ("distinct " ^ string_of_bool (a <> b)
                 ^ " both exist "
                 ^ string_of_bool (Sys.file_exists a && Sys.file_exists b));
  Sys.remove a; Sys.remove b;
  (* The default directory, whatever TMPDIR said. Write through it
     and remove it again, since it may be /tmp and outside the tree. *)
  let n, oc = Filename.open_temp_file "ocaml-sa-io-test-" ".tmp" in
  print_endline ("default dir is get_temp_dir_name "
                 ^ string_of_bool (Filename.dirname n
                                   = Filename.get_temp_dir_name ()));
  output_string oc "round trip\n"; close_out oc;
  let ic = open_in n in
  print_endline ("read back " ^ input_line ic);
  close_in ic; Sys.remove n;
  Filename.set_temp_dir_name "td";
  print_endline ("temp dir now [" ^ Filename.get_temp_dir_name () ^ "]");
  let n = Filename.temp_file "set-" ".t" in
  shape "after set_temp_dir_name" n "set-" ".t";
  Sys.remove n;
  Filename.set_temp_dir_name ".";
  (* A missing directory: a thousand tries, then the Sys_error, whose
     random middle means only its shape can be printed. *)
  show "temp in missing dir" (fun () ->
    try let _ = Filename.temp_file ~temp_dir:"nope" "p-" ".t" in "made"
    with Sys_error s ->
      "Sys_error len " ^ string_of_int (String.length s)
      ^ " head [" ^ String.sub s 0 7 ^ "]"
      ^ " tail [" ^ String.sub s (String.length s - 27) 27 ^ "]");
  show "open temp in missing dir" (fun () ->
    try let _, oc = Filename.open_temp_file ~temp_dir:"nope" "p-" ".t" in
        close_out oc; "made"
    with Sys_error s ->
      "Sys_error len " ^ string_of_int (String.length s)
      ^ " tail [" ^ String.sub s (String.length s - 27) 27 ^ "]");
  (* Left behind under its random name, covered by the ignore glob. *)
  let n = Filename.temp_file ~temp_dir:"." "leftover-" ".tmp" in
  shape "leftover" n "leftover-" ".tmp"
