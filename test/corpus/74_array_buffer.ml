(* Array sorts in the official shapes, Buffer growth. *)
let t n f = try print_endline (n ^ "=" ^ f ()) with
  | Invalid_argument s -> print_endline (n ^ "=Invalid:" ^ s)
let () =
  (* Deterministic pseudo-random input, big enough to exercise the
     heapsort and mergesort paths, checked by checksum and order. *)
  let n = 5000 in
  let a = Array.init n (fun i -> (i * 2654435761) land 0xfffff) in
  Array.sort compare a;
  let ok = ref true in
  for i = 1 to n - 1 do if a.(i-1) > a.(i) then ok := false done;
  print_endline (string_of_bool !ok ^ " " ^ string_of_int a.(0) ^ " "
                 ^ string_of_int a.(n/2) ^ " " ^ string_of_int a.(n-1));
  let b = Array.init n (fun i -> ((i * 40503) land 0xff, i)) in
  Array.stable_sort (fun x y -> compare (fst x) (fst y)) b;
  let ok = ref true in
  for i = 1 to n - 1 do
    if fst b.(i-1) = fst b.(i) && snd b.(i-1) > snd b.(i) then ok := false
  done;
  print_endline ("stable " ^ string_of_bool !ok);
  let f = Array.init 100 (fun i -> float_of_int ((i * 37) mod 101) /. 3.) in
  Array.sort compare f;
  print_endline (string_of_float f.(0) ^ " " ^ string_of_float f.(99));
  t "iter2_mismatch" (fun () -> Array.iter2 (fun _ _ -> ()) [|1|] [|1;2|]; "x");
  t "make_huge" (fun () -> string_of_int (Array.length (Array.make max_int 0)));
  t "sub_oob" (fun () -> string_of_int (Array.length (Array.sub [|1|] 0 2)));
  t "floatarray_oob" (fun () -> string_of_float (Array.Floatarray.get (Array.Floatarray.create 1) 1));
  print_endline (string_of_bool (Array.Floatarray.create 0 == Array.Floatarray.create 0));
  print_endline (string_of_int (ArrayLabels.fold_left ~f:(+) ~init:0 [|1;2;3|]));
  (* Buffer: growth past many doublings, reset, substitute, channels. *)
  let buf = Buffer.create 1 in
  for i = 0 to 9999 do Buffer.add_string buf (string_of_int (i mod 10)) done;
  print_endline (string_of_int (Buffer.length buf) ^ " " ^ Buffer.sub buf 9990 10);
  Buffer.truncate buf 5;
  print_endline (Buffer.contents buf);
  t "truncate_neg" (fun () -> Buffer.truncate buf (-1); "x");
  t "nth_oob" (fun () -> String.make 1 (Buffer.nth buf 99));
  t "add_channel_neg" (fun () -> Buffer.add_channel buf stdin (-1); "x");
  let buf = Buffer.create 4 in
  Buffer.add_substitute buf (fun s -> String.uppercase_ascii s) "a $(one) b ${two} c $$ d";
  print_endline (Buffer.contents buf);
  Buffer.output_buffer stdout buf; print_newline ();
  let buf = Buffer.create 1 in
  Buffer.add_int64_be buf 72623859790382856L;
  Buffer.add_uint8 buf 255;
  print_endline (string_of_int (Buffer.length buf))
