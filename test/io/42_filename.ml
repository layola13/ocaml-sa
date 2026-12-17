(* The Filename family over paths nobody would type twice: empty,
   all slashes, trailing slashes, dotfiles, names that are only an
   extension. The quoting half ends by actually running a quoted
   command over files with spaces and quotes in their names, since a
   quote function that only agrees on strings has proved less. *)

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

let paths =
  [ ""; "/"; "//"; "a"; "a/"; "a/b"; "a//b"; "./a"; "../a"; "."; "..";
    "a/."; "a/.."; "/a/b/"; "a.txt"; ".hidden"; "a."; "..txt";
    "dir/.hidden"; "a.tar.gz"; "dir.d/file"; "..."; "a/b/c.d.e";
    "/usr/lib/ocaml"; "trailing//"; ".a.b" ]
let () =
  print_endline ("current " ^ Filename.current_dir_name
                 ^ " parent " ^ Filename.parent_dir_name
                 ^ " sep [" ^ Filename.dir_sep ^ "] null " ^ Filename.null);
  List.iter
    (fun p ->
       print_endline ("[" ^ p ^ "] base [" ^ Filename.basename p
                      ^ "] dir [" ^ Filename.dirname p
                      ^ "] rel " ^ string_of_bool (Filename.is_relative p)
                      ^ " implicit " ^ string_of_bool (Filename.is_implicit p)
                      ^ " ext [" ^ Filename.extension p
                      ^ "] noext [" ^ Filename.remove_extension p ^ "]");
       show ("  chop_extension [" ^ p ^ "]")
         (fun () -> "[" ^ Filename.chop_extension p ^ "]"))
    paths;
  List.iter
    (fun (a, b) -> print_endline ("concat [" ^ a ^ "] [" ^ b ^ "] = ["
                                  ^ Filename.concat a b ^ "]"))
    [ ("a", "b"); ("a/", "b"); ("", "b"); ("a", ""); ("/", "b");
      ("a", "/b"); (".", "b"); ("a//", "b") ];
  List.iter
    (fun (p, s) ->
       show ("suffix [" ^ p ^ "] [" ^ s ^ "]") (fun () ->
         string_of_bool (Filename.check_suffix p s)
         ^ " chop [" ^ Filename.chop_suffix p s ^ "]"
         ^ " opt " ^ (match Filename.chop_suffix_opt ~suffix:s p with
                       | None -> "None" | Some x -> "Some [" ^ x ^ "]")))
    [ ("a.txt", ".txt"); ("a.txt", "txt"); ("a.txt", ""); ("a.txt", ".md");
      ("txt", ".txt"); ("", ""); ("a", "a"); ("a", "aa") ];
  List.iter
    (fun s -> print_endline ("quote [" ^ String.escaped s ^ "] = "
                             ^ Filename.quote s))
    [ ""; "abc"; "a b"; "a'b"; "a\"b"; "$HOME"; "a;b"; "a\\b"; "a|b";
      "a&b"; "*"; "~"; "a\nb"; "it's"; "-n"; "a(b)"; "uni-\228\184\173" ];
  print_endline ("quote_command "
                 ^ Filename.quote_command "cat" [ "a b"; "c" ]);
  print_endline ("quote_command redir "
                 ^ Filename.quote_command "sort" ~stdin:"in file"
                     ~stdout:"out" ~stderr:"err" []);
  print_endline ("quote_command same "
                 ^ Filename.quote_command "cmd" ~stdout:"f" ~stderr:"f"
                     [ "x" ]);
  (* Now for real: files whose names need the quoting. *)
  let names = [ "with space.txt"; "it's.txt"; "semi;colon"; "$dollar" ] in
  List.iter (fun n -> let oc = open_out n in
                      output_string oc ("content of " ^ n ^ "\n"); close_out oc)
    names;
  let c = Sys.command (Filename.quote_command "cat" names) in
  print_endline ("cat quoted -> " ^ string_of_int c);
  let c =
    Sys.command
      (Filename.quote_command "cat" ~stdout:"gathered out"
         ~stderr:"gathered err" (names @ [ "missing file" ]))
  in
  print_endline ("cat with redir -> " ^ string_of_int c)
