(* The Json printing chain at the call site: Buffer additions take
   a fast arm when they fit and the vendored function when they do
   not, and String/Bytes/Array/List iter loops generate where they
   are written, a literal callback's body included. What must not
   move: growth across every boundary (a buffer created at 1, an
   addition that lands exactly full, one byte past it, a piece far
   bigger than the buffer), the Invalid_argument messages for a bad
   slice, evaluation order (arguments right to left, the container
   before a callback that is not a literal), a body that mutates
   what it walks or raises partway, pattern failures in a literal
   callback, empty containers, partial applications and values used
   as values staying closures, and a user's own Buffer and String
   staying the user's. *)
let order = ref []
let mark n v = order := n :: !order; v
let show_order () =
  String.concat "," (List.map string_of_int (List.rev !order))

module Shadow = struct
  module Buffer = struct
    let add_char b c = b + c
    let length _ = 4242
  end
  module String = struct
    let iter f s = f (s + 1)
  end
  let probe () =
    let r = ref 0 in
    String.iter (fun n -> r := n) 41;
    Buffer.add_char 100 23 + Buffer.length () + !r
end

let escape_into buf s =
  Buffer.add_char buf '"';
  String.iter
    (fun c ->
      match c with
      | '"' -> Buffer.add_string buf "\\\""
      | '\\' -> Buffer.add_string buf "\\\\"
      | '\n' -> Buffer.add_string buf "\\n"
      | '\r' -> Buffer.add_string buf "\\r"
      | '\t' -> Buffer.add_string buf "\\t"
      | c when Char.code c < 0x20 ->
          Buffer.add_string buf (Printf.sprintf "\\u%04x" (Char.code c))
      | c -> Buffer.add_char buf c)
    s;
  Buffer.add_char buf '"'

let () =
  (* Growth, exact fits and one byte past, from the smallest
     buffer there is. *)
  let b = Buffer.create 1 in
  Buffer.add_char b 'a';
  Printf.printf "full1=%d %s\n" (Buffer.length b) (Buffer.contents b);
  Buffer.add_char b 'b';
  Buffer.add_string b "cd";
  Buffer.add_string b "";
  Buffer.add_bytes b (Bytes.of_string "ef");
  Buffer.add_substring b "XXghYY" 2 2;
  Buffer.add_subbytes b (Bytes.of_string "ij") 0 2;
  Buffer.add_substring b "kl" 2 0;
  Printf.printf "grown=%d %s\n" (Buffer.length b) (Buffer.contents b);
  let big = Buffer.create 4 in
  Buffer.add_string big (String.make 100000 'x');
  Buffer.add_char big '!';
  let b2 = Buffer.create 16 in
  for i = 0 to 99999 do
    Buffer.add_char b2 (Char.unsafe_chr (97 + i mod 26))
  done;
  Printf.printf "big=%d %c%c b2=%d %c%c%c\n" (Buffer.length big)
    (Buffer.nth big 0) (Buffer.nth big 100000) (Buffer.length b2)
    (Buffer.nth b2 0) (Buffer.nth b2 99999) (Buffer.nth b2 50000);
  (* A slice the vendored guard refuses keeps its message, and the
     buffer keeps what it had. *)
  let bad off len =
    try
      Buffer.add_substring b "abc" off len;
      "no"
    with Invalid_argument m -> m
  in
  Printf.printf "bad=%s|%s|%s|%s len=%d\n" (bad (-1) 1) (bad 0 (-1))
    (bad 2 2) (bad 4 0) (Buffer.length b);
  (* The escape shape itself, high bytes and control bytes
     included, plus a shift off a character the loop loaded. *)
  let e = Buffer.create 8 in
  escape_into e "plain \"quoted\" \\ \n\r\t \001\031\127\200\255 end";
  escape_into e "";
  Printf.printf "esc=%s\n" (Buffer.contents e);
  let hi = ref 0 in
  String.iter (fun c -> hi := !hi + (Char.code c lsr 6) + Char.code c) "\255\200a";
  Printf.printf "hi=%d\n" !hi;
  (* Iter shapes: index, function cases, a tuple pattern, a
     pattern that fails, a named callback, an unknown one behind a
     reference, and empty containers. *)
  let acc = ref [] in
  String.iteri (fun i c -> acc := (i, Char.code c) :: !acc) "abc";
  Bytes.iter (fun c -> acc := (100, Char.code c) :: !acc) (Bytes.of_string "z");
  Bytes.iteri (fun i c -> acc := (200 + i, Char.code c) :: !acc) (Bytes.of_string "y");
  Array.iter (fun n -> acc := (300, n) :: !acc) [| 7; 8 |];
  Array.iteri (fun i n -> acc := (400 + i, n) :: !acc) [| 9 |];
  List.iter (fun n -> acc := (500, n) :: !acc) [ 1; 2 ];
  List.iteri (fun i (k, v) -> acc := (600 + i, k + v) :: !acc) [ (1, 10); (2, 20) ];
  String.iter (function 'a' -> acc := (700, 1) :: !acc | _ -> acc := (700, 0) :: !acc) "ab";
  String.iter (fun _ -> acc := (999, 999) :: !acc) "";
  List.iter (fun _ -> acc := (999, 999) :: !acc) [];
  Array.iter (fun _ -> acc := (999, 999) :: !acc) [||];
  let named c = acc := (800, Char.code c) :: !acc in
  String.iter named "q";
  let hidden = ref named in
  String.iter !hidden "r";
  let fa = [| 1.5; 2.5 |] in
  let fsum = ref 0. in
  Array.iter (fun x -> fsum := !fsum +. x) fa;
  Printf.printf "iters=%s fsum=%.1f\n"
    (String.concat ";"
       (List.map (fun (a, b) -> string_of_int a ^ ":" ^ string_of_int b) (List.rev !acc)))
    !fsum;
  let patfail =
    try
      List.iter (fun (Some n) -> ignore n) [ Some 1; None ];
      "no"
    with Match_failure _ -> "match" | Assert_failure _ -> "assert"
  in
  (* A body that raises partway leaves the earlier effects, and a
     body that mutates the bytes it walks sees its own writes. *)
  let seen = Buffer.create 4 in
  let raised =
    try
      String.iter
        (fun c -> if c = 'c' then failwith "stop" else Buffer.add_char seen c)
        "abcd";
      "no"
    with Failure m -> m
  in
  let mut = Bytes.of_string "aaaa" in
  let got = Buffer.create 4 in
  Bytes.iteri
    (fun i c ->
      Buffer.add_char got c;
      if i + 1 < Bytes.length mut then Bytes.set mut (i + 1) 'b')
    mut;
  Printf.printf "patfail=%s raised=%s seen=%s mut=%s\n" patfail raised
    (Buffer.contents seen) (Buffer.contents got);
  (* Nested loops, the Json fields shape, and a tail position: the
     recursive printer below ends in an iter, and a deep list must
     not grow the stack. *)
  let rec print_fields buf = function
    | [] -> Buffer.add_char buf '}'
    | fs :: rest ->
        Buffer.add_char buf '{';
        List.iteri
          (fun i (k, v) ->
            if i > 0 then Buffer.add_char buf ',';
            escape_into buf k;
            Buffer.add_char buf ':';
            escape_into buf v)
          fs;
        Buffer.add_char buf '}';
        print_fields buf rest
  in
  let j = Buffer.create 16 in
  print_fields j [ [ ("a", "1"); ("b\n", "2") ]; []; [ ("c", "3") ] ];
  let deep = List.init 200000 (fun i -> i mod 10) in
  let dsum = ref 0 in
  let tail_iter l = List.iter (fun n -> dsum := !dsum + n) l in
  tail_iter deep;
  let tail_add buf c = Buffer.add_char buf c in
  tail_add j '!';
  Printf.printf "json=%s deep=%d\n" (Buffer.contents j) !dsum;
  (* Order: arguments right to left, the container before a
     callback that is not a literal. *)
  let ob = Buffer.create 4 in
  Buffer.add_char (mark 1 ob) (mark 2 'x');
  Buffer.add_string (mark 3 ob) (mark 4 "y");
  Buffer.add_substring (mark 5 ob) (mark 6 "zz") (mark 7 0) (mark 8 1);
  let cb c = Buffer.add_char ob c in
  String.iter (mark 9 cb) (mark 10 "w");
  List.iter (mark 11 (fun _ -> ())) (mark 12 [ 1 ]);
  Printf.printf "order=%s ob=%s\n" (show_order ()) (Buffer.contents ob);
  (* Closures stay closures: partial, as a value, and through a
     higher-order function that knows nothing. *)
  let add_to = Buffer.add_char ob in
  add_to 'p';
  let as_value = Buffer.add_string in
  as_value ob "q";
  let apply2 f a b = f a b in
  apply2 String.iter (fun c -> Buffer.add_char ob c) "rs";
  apply2 Buffer.add_char ob 't';
  let partial_iter = String.iter (fun c -> Buffer.add_char ob c) in
  partial_iter "u";
  Printf.printf "closures=%s shadow=%d\n" (Buffer.contents ob) (Shadow.probe ());
  (* Allocation in the body, enough of it to collect, with the
     container and the buffer alive across every collection. *)
  let src = String.make 50000 'k' in
  let out = Buffer.create 64 in
  let junk = ref [] in
  String.iteri
    (fun i c ->
      if i mod 10 = 0 then junk := String.make 200 'j' :: !junk;
      if i mod 1000 = 0 then junk := [];
      Buffer.add_char out c)
    src;
  Printf.printf "gc=%d %c junk=%d\n" (Buffer.length out) (Buffer.nth out 49999)
    (List.length !junk)

module Labeled = struct
  open StdLabels
  let probe () =
    let b = Buffer.create 4 in
    String.iter ~f:(fun c -> Buffer.add_char b c) "ab";
    List.iteri ~f:(fun i n -> Buffer.add_string b (string_of_int (i + n))) [ 10; 20 ];
    Array.iter ~f:(fun n -> Buffer.add_string b (string_of_int n)) [| 3 |];
    Bytes.iter ~f:(fun c -> Buffer.add_char b c) (Bytes.of_string "z");
    Buffer.contents b
end

let () = Printf.printf "labeled=%s\n" (Labeled.probe ())
