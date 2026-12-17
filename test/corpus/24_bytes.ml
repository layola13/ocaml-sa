let p n = print_int n; print_newline ()
let b v = p (if v then 1 else 0)
let shout x = Bytes.set x 0 'Z'; x
let () =
  let z = Bytes.create 4 in
  p (Bytes.length z); p (Char.code (Bytes.get z 0)); p (Char.code (Bytes.get z 3));
  Bytes.set z 0 'a'; Bytes.set z 1 '\000'; Bytes.set z 2 'c';
  print_string (Bytes.to_string z); print_endline "|";
  print_endline (Bytes.to_string (Bytes.make 3 'm'));
  p (Bytes.length (Bytes.create 0));
  p (Bytes.length (Bytes.create 7)); p (Bytes.length (Bytes.create 8));
  (* aliasing: one block, several names, mutation shows everywhere *)
  let a = Bytes.of_string "abc" in
  let c = a in
  Bytes.set c 1 'X';
  print_endline (Bytes.to_string a);
  b (a == c);
  let xs = [a; a] in
  (match xs with h :: _ -> Bytes.set h 2 'Y' | [] -> ());
  print_endline (Bytes.to_string a);
  ignore (shout a);
  print_endline (Bytes.to_string a);
  (* copies are independent *)
  let d = Bytes.copy a in
  Bytes.set d 0 'q';
  print_endline (Bytes.to_string a ^ "/" ^ Bytes.to_string d);
  let s = Bytes.to_string a in
  Bytes.set a 0 'w';
  print_endline (s ^ "/" ^ Bytes.to_string a);
  (* blit, including overlap in both directions *)
  let o = Bytes.of_string "0123456789" in
  Bytes.blit o 0 o 2 6;
  print_endline (Bytes.to_string o);
  let o2 = Bytes.of_string "0123456789" in
  Bytes.blit o2 2 o2 0 6;
  print_endline (Bytes.to_string o2);
  let dst = Bytes.make 5 '.' in
  Bytes.blit (Bytes.of_string "abcdef") 1 dst 2 3;
  print_endline (Bytes.to_string dst);
  Bytes.fill dst 1 3 '#';
  print_endline (Bytes.to_string dst);
  print_endline (Bytes.to_string (Bytes.sub (Bytes.of_string "hello") 1 3));
  Bytes.blit o 0 o 0 0;
  print_endline (Bytes.to_string o);
  (* bytes compare by content, inside structures too *)
  b (Bytes.of_string "ab" = Bytes.of_string "ab");
  p (compare (Bytes.of_string "ab") (Bytes.of_string "abc"));
  p (compare (Bytes.of_string "\255") (Bytes.of_string "a"));
  b ([Bytes.of_string "x"] = [Bytes.of_string "x"]);
  let r = ref (Bytes.of_string "in") in
  Bytes.set !r 0 'o';
  print_endline (Bytes.to_string !r);
  Bytes.blit_string "hey" 0 dst 0 3;
  print_endline (Bytes.to_string dst)
