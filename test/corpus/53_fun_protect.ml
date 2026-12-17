(* Fun.protect, which labels were blocking, and the Labels modules
   over primitives that already exist. finally runs on both paths,
   the work's exception comes back untouched, and finally raising
   replaces everything with Finally_raised. *)
let log s v = print_string s; v
let () =
  print_int (Fun.protect ~finally:(fun () -> print_string " fin;") (fun () -> 42));
  print_newline ();
  (try ignore (Fun.protect ~finally:(fun () -> print_string " fin;") (fun () -> failwith "x"))
   with Failure s -> print_string ("F" ^ s));
  print_newline ();
  (try ignore (Fun.protect ~finally:(fun () -> failwith "fin") (fun () -> 1))
   with Fun.Finally_raised (Failure s) -> print_string ("FR:" ^ s));
  print_newline ();
  (try ignore (Fun.protect ~finally:(fun () -> failwith "fin") (fun () -> failwith "body"))
   with Fun.Finally_raised (Failure s) -> print_string ("FR:" ^ s) | Failure s -> print_string ("F" ^ s));
  print_newline ();
  (* The work closure evaluates before the finally closure, and a
     partly applied protect is an ordinary closure. *)
  print_int (Fun.protect ~finally:(log "A" (fun () -> print_string " fin;")) (log "B" (fun () -> 1)));
  print_newline ();
  let p = Fun.protect ~finally:(log "A" (fun () -> print_string " fin;")) in
  print_string " p;"; print_int (p (fun () -> 2)); print_int (p (fun () -> 3)); print_newline ();
  (* A real use: the flag comes back whatever the work does. *)
  let busy = ref false in
  let run g = busy := true; Fun.protect ~finally:(fun () -> busy := false) g in
  ignore (run (fun () -> 1));
  print_endline (if !busy then "busy" else "free");
  (try ignore (run (fun () -> failwith "x")) with Failure _ -> ());
  print_endline (if !busy then "busy" else "free2");
  print_int (Fun.id 7); print_newline ()

let () =
  print_endline (StringLabels.sub "hello" ~pos:1 ~len:3);
  print_endline (StringLabels.sub ~len:2 "hello" ~pos:0);
  let p = StringLabels.sub ~len:2 in print_endline (p "world" ~pos:1);
  print_endline (StringLabels.make 3 'x');
  let a = [| 0; 0; 0; 0 |] in
  ArrayLabels.fill a ~pos:1 ~len:2 9;
  print_int (a.(0) + a.(1) + a.(2) + a.(3)); print_newline ();
  let b = ArrayLabels.init 4 ~f:(fun i -> i * i) in
  print_int (b.(3)); print_newline ();
  let c = [| 0; 0; 0 |] in
  ArrayLabels.blit ~src:b ~src_pos:1 ~dst:c ~dst_pos:0 ~len:3;
  print_int (c.(2)); print_newline ();
  print_int (ArrayLabels.length (ArrayLabels.sub b ~pos:1 ~len:2)); print_newline ();
  let m = ArrayLabels.make_matrix ~dimx:2 ~dimy:3 5 in
  print_int (m.(1).(2)); print_newline ();
  let bs = BytesLabels.make 4 'a' in
  BytesLabels.fill bs ~pos:2 ~len:2 'b';
  print_endline (Bytes.to_string bs);
  print_endline (BytesLabels.sub_string bs ~pos:1 ~len:2)

let () =
  let open StdLabels in
  print_endline (String.sub "labels" ~pos:0 ~len:3)
