(* Marshal in one process: the bytes themselves for the shapes
   where a wrong code or boundary would still round-trip, the flag
   semantics, the errors with their stock messages, and a closure
   that comes back callable. Cross-process interop with stock is
   the marshal harness's job. *)
let hex s =
  let b = Buffer.create 64 in
  String.iter (fun c -> Printf.bprintf b "%02x" (Char.code c)) s;
  Buffer.contents b

let err name f =
  try f (); Printf.printf "%s ok\n" name
  with
  | Invalid_argument s -> Printf.printf "%s Invalid_argument %S\n" name s
  | Failure s -> Printf.printf "%s Failure %S\n" name s
  | End_of_file -> Printf.printf "%s End_of_file\n" name

type cyc = { id : int; mutable next : cyc option }

let () =
  List.iter (fun (n, s) -> Printf.printf "%s %s\n" n (hex s))
    [ ("int63", Marshal.to_string 63 []);
      ("int64", Marshal.to_string 64 []);
      ("intm129", Marshal.to_string (-129) []);
      ("int2_30", Marshal.to_string 1073741824 []);
      ("maxint", Marshal.to_string max_int []);
      ("pair", Marshal.to_string (1, 2) []);
      ("str", Marshal.to_string "hi" []);
      ("float", Marshal.to_string 1.5 []);
      ("floatarr", Marshal.to_string [| 1.5; 2.5 |] []);
      ("i32", Marshal.to_string 42l []);
      ("i64", Marshal.to_string (-1L) []);
      ("native", Marshal.to_string 5000000000n []);
      ("atom", Marshal.to_string [||] []);
      ("some", Marshal.to_string (Some 5) []) ];
  Printf.printf "header %d data %d total %d\n" Marshal.header_size
    (Marshal.data_size (Bytes.of_string (Marshal.to_string [ 1; 2 ] [])) 0)
    (Marshal.total_size (Bytes.of_string (Marshal.to_string [ 1; 2 ] [])) 0);
  (* Offsets, buffers and bytes. *)
  let s = "XX" ^ Marshal.to_string 42 [] in
  Printf.printf "ofs %d\n" (Marshal.from_string s 2 : int);
  let buf = Bytes.create 100 in
  let n = Marshal.to_buffer buf 10 90 [ 1; 2; 3 ] [] in
  Printf.printf "to_buffer %d %d\n" n
    (List.length (Marshal.from_bytes buf 10 : int list));
  Printf.printf "to_bytes %b\n"
    (Marshal.to_bytes [ 1 ] [] = Bytes.of_string (Marshal.to_string [ 1 ] []));
  (* Cycles and sharing, physically. *)
  let a = { id = 1; next = None } in
  let b = { id = 2; next = Some a } in
  a.next <- Some b;
  let a' : cyc = Marshal.from_string (Marshal.to_string a []) 0 in
  let b' = match a'.next with Some x -> x | None -> a' in
  Printf.printf "cycle %d %d %b\n" a'.id b'.id
    (match b'.next with Some x -> x == a' | None -> false);
  let x = [ 1; 2 ] in
  let (p, q) : int list * int list =
    Marshal.from_string (Marshal.to_string (x, x) []) 0 in
  let (p2, q2) : int list * int list =
    Marshal.from_string (Marshal.to_string (x, x) [ Marshal.No_sharing ]) 0 in
  Printf.printf "sharing %b no_sharing %b\n" (p == q) (p2 == q2);
  (* A closure with captures, back and callable, twice. *)
  let add = let k = 40 in fun x -> x + k in
  let f : int -> int =
    Marshal.from_string (Marshal.to_string add [ Marshal.Closures ]) 0 in
  Printf.printf "closure %d %d\n" (f 2) (f 100);
  let rec fact = function 0 -> 1 | n -> n * fact (n - 1) in
  let g : int -> int =
    Marshal.from_string (Marshal.to_string fact [ Marshal.Closures ]) 0 in
  Printf.printf "recursive closure %d\n" (g 10);
  (* Exceptions keep name and argument. *)
  let e : exn = Marshal.from_string (Marshal.to_string (Failure "x") []) 0 in
  let o = Obj.repr e in
  Printf.printf "exn %s %s\n"
    (Obj.obj (Obj.field (Obj.field o 0) 0) : string)
    (Obj.obj (Obj.field o 1) : string);
  (* The failures, with stock's messages. *)
  err "closure-no-flag" (fun () -> ignore (Marshal.to_string (fun x -> x) []));
  err "weak" (fun () -> ignore (Marshal.to_string (Weak.create 2) []));
  err "compat32" (fun () -> ignore (Marshal.to_string 1073741824 [ Marshal.Compat_32 ]));
  err "compat32-ok" (fun () -> ignore (Marshal.to_string 1073741823 [ Marshal.Compat_32 ]));
  err "bad-magic" (fun () -> ignore (Marshal.from_string (String.make 30 'x') 0 : int));
  err "short" (fun () -> ignore (Marshal.from_bytes (Bytes.make 10 'x') 0 : int));
  err "buffer-overflow"
    (fun () -> ignore (Marshal.to_buffer (Bytes.create 5) 0 5 [ 1; 2; 3 ] []));
  err "buffer-bounds"
    (fun () -> ignore (Marshal.to_buffer (Bytes.create 5) 4 5 1 []));
  let bad = Bytes.of_string (Marshal.to_string 1 []) in
  Bytes.set bad 20 '\x1f';
  err "ill-formed" (fun () -> ignore (Marshal.from_bytes bad 0 : int));
  let badc = Bytes.of_string (Marshal.to_string 42L []) in
  Bytes.set badc 22 'z';
  err "unknown-custom" (fun () -> ignore (Marshal.from_bytes badc 0 : int64));
  (* Deep and wide, in one go. *)
  let deep = List.init 200000 (fun i -> i) in
  let back : int list = Marshal.from_string (Marshal.to_string deep []) 0 in
  Printf.printf "deep %d %d\n" (List.length back)
    (List.fold_left ( + ) 0 back land 0xffffff);
  let wide = Array.init 100000 (fun i -> string_of_int i) in
  let back : string array = Marshal.from_string (Marshal.to_string wide []) 0 in
  Printf.printf "wide %d %s %s\n" (Array.length back) back.(0) back.(99999)
