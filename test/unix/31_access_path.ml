(* Unix.access as ococ's dependency gate uses it, plus the shapes
   the 2026-12-18 optional-tools report forced us to separate.
   The gate is find_in_path verbatim in shape: split PATH on ':',
   try X_OK on each candidate, keep the first that answers. This
   case builds its own directories so the answer does not depend
   on what the machine happens to have installed, and it ends
   with the descriptor limit, because access that needs a free
   descriptor is access that can call an installed tool missing.
   ACLs and a real DAC override need a second owner, so they live
   in the evidence script beside the patch rather than here; what
   this case pins is everything one uid can pin. *)
let find_in_path path name =
  String.split_on_char ':' path
  |> List.find_map (fun dir ->
         let dir = if dir = "" then "." else dir in
         let candidate = Filename.concat dir name in
         try
           Unix.access candidate [ Unix.X_OK ];
           Some candidate
         with Unix.Unix_error _ -> None)

let mk dir name mode =
  let p = Filename.concat dir name in
  let oc = open_out p in
  output_string oc "x";
  close_out oc;
  Unix.chmod p mode;
  p

let answer p perms =
  try Unix.access p perms; "ok"
  with Unix.Unix_error (e, fn, _) -> fn ^ ":" ^ Unix.error_message e

let () =
  List.iter (fun d -> Unix.mkdir d 0o755)
    [ "sys"; "personal"; "shadow"; "with space"; "real" ];
  List.iter (fun t -> ignore (mk "sys" t 0o755))
    [ "sqlite3"; "curl"; "gzip"; "git"; "openssl" ];
  (* The three the release report lost, in the last directory and
     in the modes a personal install actually lands in. *)
  ignore (mk "personal" "zstd" 0o755);
  ignore (mk "personal" "ffmpeg" 0o750);
  ignore (mk "personal" "rg" 0o711);
  ignore (mk "personal" "tight" 0o700);
  ignore (mk "personal" "noexec" 0o644);
  ignore (mk "real" "tool" 0o755);
  Unix.symlink "../real/tool" "personal/rel";
  Unix.symlink "rel" "personal/chain";
  Unix.symlink "/nonexistent-xyz" "personal/dangling";
  Unix.symlink "loop2" "personal/loop1";
  Unix.symlink "loop1" "personal/loop2";
  (* Earlier entries that must not shadow a later real tool: a
     plain file with no execute bit, and a dangling link. *)
  ignore (mk "shadow" "zstd" 0o644);
  Unix.symlink "/nonexistent-xyz" "shadow/ffmpeg";
  let tools =
    [ "sqlite3"; "curl"; "zstd"; "gzip"; "ffmpeg"; "git"; "openssl";
      "rg"; "tight"; "rel"; "chain"; "dangling"; "absent" ]
  in
  let show label path =
    Printf.printf "%s %s\n" label
      (String.concat " "
         (List.map
            (fun t ->
              t ^ "="
              ^ (match find_in_path path t with
                 | Some p -> p
                 | None -> "missing"))
            tools))
  in
  show "sys+personal" "sys:personal";
  show "shadow-first" "shadow:sys:personal";
  show "trailing" "sys/:personal/:";
  show "empty-entries" "::sys:::personal";
  show "space" "sys:with space:personal";
  (* A PATH long enough that a truncated read would lose the tail,
     with the real directories at the very end. *)
  let filler =
    String.concat ":"
      (List.init 400 (fun i -> "/opt/tool" ^ string_of_int i ^ "/bin"))
  in
  show "long400" (filler ^ ":sys:personal");
  Printf.printf "pathlen %d\n" (String.length (filler ^ ":sys:personal"));
  (* Error shapes, not just ok/denied: the errno is part of the
     answer, and a stat-shaped access invents some of these. *)
  List.iter
    (fun (p, perms) ->
      Printf.printf "%s %s\n" p (answer p perms))
    [ ("personal/loop1", [ Unix.X_OK ]);
      ("personal/dangling", [ Unix.X_OK ]);
      ("sys/curl/sub", [ Unix.X_OK ]);
      ("absent", [ Unix.F_OK ]);
      ("absent", []);
      ("personal/zstd", []);
      ("personal/noexec", [ Unix.X_OK ]);
      ("personal/noexec", [ Unix.R_OK; Unix.W_OK ]);
      ("personal/rg", [ Unix.R_OK ]);
      ("personal", [ Unix.X_OK ]);
      ("", [ Unix.F_OK ]) ];
  (* The descriptor limit last, because nothing after it can open
     a file. Stock answers access here; an access built on
     O_PATH does not, and that difference is the case. *)
  let fds = ref [] in
  (try
     while true do
       fds := Unix.openfile "/dev/null" [ Unix.O_RDONLY ] 0 :: !fds
     done
   with Unix.Unix_error _ -> ());
  Printf.printf "at-limit zstd=%s chain=%s loop=%s absent=%s gate=%s\n"
    (answer "personal/zstd" [ Unix.X_OK ])
    (answer "personal/chain" [ Unix.X_OK ])
    (answer "personal/loop1" [ Unix.X_OK ])
    (answer "absent" [ Unix.X_OK ])
    (match find_in_path "shadow:sys:personal" "rg" with
     | Some p -> p
     | None -> "missing")
