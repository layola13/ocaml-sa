let p n = print_int n; print_newline ()
let b v = p (if v then 1 else 0)
let greet name = "hello, " ^ name ^ "!"
let sign n = if n > 0 then "pos" else if n < 0 then "neg" else "zero"
let rec join sep = function
  | [] -> ""
  | [ x ] -> x
  | x :: rest -> x ^ sep ^ join sep rest
let rec fill_rev s out n i =
  if i = n then () else (Bytes.set out (n - 1 - i) s.[i]; fill_rev s out n (i + 1))
let reverse s =
  let n = String.length s in
  let out = Bytes.create n in
  fill_rev s out n 0;
  Bytes.to_string out
let eq x y = x = y
let () =
  print_endline (greet "komodo");
  print_endline (sign 5 ^ " " ^ sign (-1) ^ " " ^ sign 0);
  print_endline (join ", " ["a"; "bb"; "ccc"]);
  print_endline ("[" ^ join "," [] ^ "]");
  print_endline (join "," ["only"]);
  print_endline (reverse "abcdef");
  print_endline (reverse "");
  print_endline (reverse "中文abc");
  b (eq "x" "x"); b (eq ["x"; "y"] ["x"; "y"]); b (eq (Some "s") (Some "s"));
  p (match "key" with "key" -> 1 | _ -> 0);
  let f = ref "" in
  for i = 0 to 4 do f := !f ^ String.make 1 (Char.chr (97 + i)) done;
  print_endline !f;
  p (Char.code 'A'); print_char (Char.chr 66); print_char (char_of_int 67);
  print_newline ()
