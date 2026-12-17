type tag = Name of string | Pair of string * int
type person = { name : string; mutable city : string }
let p n = print_int n; print_newline ()
let b v = p (if v then 1 else 0)
let classify s =
  match s with
  | "" -> 0
  | "a" | "b" -> 1
  | "hello" -> 2
  | s when String.length s > 3 -> 3
  | _ -> 4
let () =
  (* every padding count in the tag-252 block *)
  p (String.length ""); p (String.length "1"); p (String.length "123456");
  p (String.length "1234567"); p (String.length "12345678");
  p (String.length "123456789"); p (String.length "123456789012345");
  p (String.length "1234567890123456"); p (String.length "12345678901234567");
  print_endline ("hello, " ^ "" ^ "sa" ^ "!");
  print_endline (String.sub "0123456789" 2 5);
  print_endline (String.sub "abc" 3 0 ^ "|");
  print_endline (String.make 5 'x' ^ String.make 0 'y');
  p (Char.code "abc".[0]); p (Char.code (String.get "abc" 2));
  (* embedded NUL and raw UTF-8 bytes survive byte for byte *)
  let z = "a\000b" in
  p (String.length z); p (Char.code z.[1]); print_string z; print_endline "|";
  let u = "中文" in
  p (String.length u); p (Char.code u.[0]); print_endline u;
  (* ordering is unsigned bytes, then length *)
  p (compare "ab" "abc"); p (compare "b" "abc"); p (compare "\255" "a");
  p (compare "" ""); p (compare "" "a"); p (compare "abc" "abd");
  b ("a\000z" < "a\000zz"); print_endline (min "pear" "apple");
  print_endline (max "pear" "apple");
  (* physical equality is identity *)
  let s = "same" in b (s == s); b ("ab" == "ab"); b (("a" ^ "b") = "ab");
  b ("" = ""); b ("" == "");
  (* strings in heap structures and patterns *)
  p (classify ""); p (classify "b"); p (classify "hello");
  p (classify "longer"); p (classify "xy");
  let xs = ["one"; "two"; "three"] in
  (match xs with a :: b :: _ -> print_endline (a ^ "/" ^ b) | _ -> ());
  b (xs = ["one"; "two"; "three"]); b (xs < ["one"; "two"; "threz"]);
  (match ("k", 7) with (k, n) -> print_endline k; p n);
  (match Name "komodo" with Name s -> print_endline s | Pair _ -> ());
  (match Some "opt" with Some s -> print_endline s | None -> ());
  let r = { name = "科莫多"; city = "sa" } in
  r.city <- r.city ^ "-land";
  print_endline (r.name ^ "@" ^ r.city);
  b ((Name "x", [1]) = (Name "x", [1]));
  b ((Name "x") < (Pair ("", 0)))
