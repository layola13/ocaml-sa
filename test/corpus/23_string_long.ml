let p n = print_int n; print_newline ()
let b v = p (if v then 1 else 0)
let side n = print_int n; "x"
let rec build i acc =
  if i = 0 then acc else build (i - 1) (acc ^ "0123456789abcdef0123456789abcdef")
let rec checksum s i acc =
  if i = String.length s then acc
  else checksum s (i + 1) (acc + Char.code s.[i])
let () =
  let s = build 300 "" in
  p (String.length s);
  p (checksum s 0 0);
  print_endline (String.sub s 9590 10);
  let big = String.make 100000 'q' in
  p (String.length big);
  p (checksum big 0 0);
  b (big = String.make 100000 'q');
  b (big < String.make 100001 'q');
  (* concatenation order: the right operand evaluates first *)
  ignore (side 1 ^ side 2);
  print_newline ()
