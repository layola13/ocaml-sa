(* 字符串和 bytes：String 是官方 4.14.1 源码，ocaml-sa 自己编译的。
   这里顺手看三件事：按词拆一句话、大小写和拼接、bytes 能原地改
   而 string 不能。中文字符串也行，不过 String.length 数的是字节，
   不是字数，最后一行就是提醒。 *)

let sentence = "  the quick brown fox jumps over the lazy dog  "

let () =
  let words =
    sentence |> String.trim |> String.split_on_char ' '
    |> List.filter (fun w -> w <> "")
  in
  print_endline ("words: " ^ string_of_int (List.length words));
  print_endline ("joined: " ^ String.concat "-" words);
  let longest =
    List.fold_left
      (fun best w -> if String.length w > String.length best then w else best)
      "" words
  in
  print_endline
    ("longest: " ^ longest ^ " (" ^ string_of_int (String.length longest)
   ^ " letters)");
  print_endline ("shouted: " ^ String.uppercase_ascii (String.trim sentence));

  (* bytes 是可变的兄弟。改完再转回 string，原来的 string 没动过。 *)
  let b = Bytes.of_string "hello, world" in
  Bytes.set b 0 'H';
  Bytes.blit_string "SA" 0 b 7 2;
  print_endline ("bytes: " ^ Bytes.to_string b);
  print_endline ("escaped: " ^ String.escaped "tab\tquote\"newline\n");
  print_endline
    ("utf-8 bytes in a 4-character word: "
    ^ string_of_int (String.length "科莫多龙"))
