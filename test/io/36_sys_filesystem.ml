(* The Sys filesystem surface and its error messages, over fixtures
   the harness placed in both directories before either program ran:
   symlinks to a file, to a directory, to nothing and to themselves,
   plus a read-only directory with a file in it. readdir gets sorted
   before printing, because two different directories owe nobody
   the same getdents order. *)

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

let sorted a =
  let l = List.sort String.compare (Array.to_list a) in
  "[" ^ String.concat " " l ^ "]"
let () =
  List.iter
    (fun p ->
       show ("exists " ^ p) (fun () -> string_of_bool (Sys.file_exists p));
       show ("is_dir " ^ p) (fun () -> string_of_bool (Sys.is_directory p)))
    [ "real.txt"; "realdir"; "link-file"; "link-dir"; "dangling";
      "loop"; "nosuch"; "."; ".."; "/"; "/dev/null"; ""; "real.txt/inner" ];
  show "read through link" (fun () ->
    let ic = open_in "link-file" in
    let s = input_line ic in close_in ic; s);
  show "readdir realdir" (fun () -> sorted (Sys.readdir "realdir"));
  show "readdir link-dir" (fun () -> sorted (Sys.readdir "link-dir"));
  show "readdir empty" (fun () -> Sys.mkdir "emptydir" 0o755;
                                  sorted (Sys.readdir "emptydir"));
  show "readdir file" (fun () -> sorted (Sys.readdir "real.txt"));
  show "readdir missing" (fun () -> sorted (Sys.readdir "nosuch"));
  show "readdir dangling" (fun () -> sorted (Sys.readdir "dangling"));
  show "mkdir" (fun () -> Sys.mkdir "made" 0o700; "ok");
  show "mkdir 777" (fun () -> Sys.mkdir "made777" 0o777; "ok");
  show "mkdir again" (fun () -> Sys.mkdir "made" 0o755; "ok");
  show "mkdir no parent" (fun () -> Sys.mkdir "no/parent/dir" 0o755; "ok");
  show "mkdir over file" (fun () -> Sys.mkdir "real.txt" 0o755; "ok");
  show "rmdir nonempty" (fun () -> Sys.rmdir "realdir"; "ok");
  show "rmdir file" (fun () -> Sys.rmdir "real.txt"; "ok");
  show "rmdir missing" (fun () -> Sys.rmdir "nosuch"; "ok");
  show "rmdir empty" (fun () -> Sys.rmdir "emptydir"; "ok");
  show "remove dir" (fun () -> Sys.remove "made"; "ok");
  show "remove missing" (fun () -> Sys.remove "nosuch"; "ok");
  show "remove dangling" (fun () -> Sys.remove "dangling";
                                    string_of_bool (Sys.file_exists "dangling"));
  show "remove in read-only dir" (fun () -> Sys.remove "rodir/inner"; "ok");
  show "create in read-only dir" (fun () ->
    let oc = open_out "rodir/new" in close_out oc; "ok");
  (* rename: across directories, onto an existing file, a directory
     with contents, a symlink, and the refusals. Note which messages
     carry a path and which do not. *)
  let oc = open_out "movable" in output_string oc "cargo\n"; close_out oc;
  show "rename across" (fun () -> Sys.rename "movable" "made/moved"; "ok");
  show "rename missing" (fun () -> Sys.rename "nosuch" "x"; "ok");
  show "rename no dest dir" (fun () -> Sys.rename "made/moved" "no/dir/x"; "ok");
  let oc = open_out "victim" in output_string oc "old\n"; close_out oc;
  show "rename onto file" (fun () -> Sys.rename "made/moved" "victim";
    let ic = open_in "victim" in let s = input_line ic in close_in ic; s);
  show "rename file onto dir" (fun () -> Sys.rename "victim" "made"; "ok");
  show "rename dir onto file" (fun () -> Sys.rename "made" "victim"; "ok");
  Sys.mkdir "d1" 0o755;
  let oc = open_out "d1/inside" in output_string oc "in\n"; close_out oc;
  show "rename dir" (fun () -> Sys.rename "d1" "d2"; sorted (Sys.readdir "d2"));
  Sys.mkdir "d3" 0o755;
  show "rename dir onto empty dir" (fun () -> Sys.rename "d2" "d3";
                                              sorted (Sys.readdir "d3"));
  show "rename link" (fun () -> Sys.rename "link-file" "renamed-link";
                                string_of_bool (Sys.file_exists "renamed-link"));
  show "rename same" (fun () -> Sys.rename "victim" "victim"; "ok");
  show "remove link keeps target" (fun () ->
    Sys.remove "renamed-link"; string_of_bool (Sys.file_exists "real.txt"));
  (* Many entries, created out of order, read back sorted. *)
  Sys.mkdir "many" 0o755;
  List.iter (fun n -> let oc = open_out ("many/" ^ n) in close_out oc)
    [ "zebra"; "apple"; "Mango"; "10"; "2"; ".hidden"; "with space";
      "uni-\228\184\173\230\150\135"; "a" ];
  show "readdir many" (fun () -> sorted (Sys.readdir "many"));
  show "readdir dot" (fun () -> sorted (Sys.readdir "."));
  (* A file held open while it is removed and renamed over: the
     descriptor keeps the old inode, and the flush lands there. *)
  let oc = open_out_bin "ghost" in
  output_string oc "before remove\n"; flush oc;
  Sys.remove "ghost";
  output_string oc "after remove\n"; flush oc;
  show "ghost exists" (fun () -> string_of_bool (Sys.file_exists "ghost")
                                 ^ " len " ^ string_of_int (out_channel_length oc));
  close_out oc
