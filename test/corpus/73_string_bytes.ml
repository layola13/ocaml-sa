(* String/Bytes system surface, vendored official source. *)
let t n f = try print_endline (n ^ "=" ^ f ()) with
  | Invalid_argument s -> print_endline (n ^ "=Invalid:" ^ s)
  | Not_found -> print_endline (n ^ "=Not_found")
  | Failure s -> print_endline (n ^ "=Failure:" ^ s)
let () =
  t "sub_oob" (fun () -> String.sub "ab" 1 2);
  t "index_missing" (fun () -> string_of_int (String.index "ab" 'z'));
  t "index_from_oob" (fun () -> string_of_int (String.index_from "ab" 3 'a'));
  t "get16_oob" (fun () -> string_of_int (String.get_uint16_ne "a" 0));
  t "bytes_huge" (fun () -> string_of_int (Bytes.length (Bytes.create max_int)));
  t "bytes_neg" (fun () -> string_of_int (Bytes.length (Bytes.create (-1))));
  t "extend_ovf" (fun () -> Bytes.to_string (Bytes.extend (Bytes.of_string "ab") max_int 0));
  t "concat" (fun () -> String.concat "--" (List.init 20 (fun i -> string_of_int i)));
  t "trim_all" (fun () -> "[" ^ String.trim " \t\n\r " ^ "]");
  t "split" (fun () -> String.concat "|" (String.split_on_char '/' "/a//b/"));
  t "utf8_bad" (fun () ->
      let d = String.get_utf_8_uchar "\195x" 0 in
      string_of_int (Uchar.utf_decode_length d) ^ ":"
      ^ string_of_int (Uchar.to_int (Uchar.utf_decode_uchar d)));
  (* Labels and aliases share the vendored closures. *)
  let module S = StringLabels in
  print_endline (S.concat ~sep:"," ["a"; "b"]);
  print_endline (StringLabels.map ~f:Char.uppercase_ascii "abc");
  let module B = Bytes in
  print_endline (B.to_string (B.map Char.uppercase_ascii (B.of_string "ab")));
  print_endline (StdLabels.String.sub "hello" ~pos:1 ~len:3);
  (* Overlap both directions through the probed memmove. *)
  let b = Bytes.of_string "abcdefghij" in
  Bytes.blit b 0 b 3 7; print_endline (Bytes.to_string b);
  let b = Bytes.of_string "abcdefghij" in
  Bytes.blit b 3 b 0 7; print_endline (Bytes.to_string b);
  (* Physical sharing the official source promises. *)
  print_endline (string_of_bool (Bytes.unsafe_of_string "x" |> Bytes.unsafe_to_string == "x" |> not));
  let s = "shared" in
  print_endline (string_of_bool (Bytes.unsafe_to_string (Bytes.unsafe_of_string s) == s))
