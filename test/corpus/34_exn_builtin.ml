let p n = print_int n; print_newline ()
let show f =
  try ignore (f ()); print_endline "no exception"
  with
  | Division_by_zero -> print_endline "Division_by_zero"
  | Invalid_argument s -> print_string "Invalid_argument "; print_endline s
  | Failure s -> print_string "Failure "; print_endline s
  | Not_found -> print_endline "Not_found"
  | End_of_file -> print_endline "End_of_file"
  | Exit -> print_endline "Exit"
  | Sys.Break -> print_endline "Break"
  | _ -> print_endline "other"
let f x = x + 1
let () =
  show (fun () -> 1 / 0);
  show (fun () -> 1 mod 0);
  show (fun () -> Char.code "ab".[5]);
  show (fun () -> String.length (String.sub "ab" 1 5));
  show (fun () -> String.length (Bytes.to_string (Bytes.create (-1))));
  show (fun () -> String.length (String.make (-1) 'a'));
  show (fun () -> let b = Bytes.of_string "ab" in Bytes.set b 5 'x'; 0);
  show (fun () -> let b = Bytes.of_string "ab" in Bytes.blit b 0 b 1 5; 0);
  show (fun () -> let b = Bytes.of_string "ab" in Bytes.blit_string "ab" 0 b 1 5; 0);
  show (fun () -> let b = Bytes.of_string "ab" in Bytes.fill b 1 5 'x'; 0);
  show (fun () -> Char.code (char_of_int 256));
  show (fun () -> Char.code (Char.chr (-1)));
  show (fun () -> if f = f then 1 else 0);
  show (fun () -> failwith "boom");
  show (fun () -> invalid_arg "bad");
  show (fun () -> raise Not_found);
  show (fun () -> raise End_of_file);
  show (fun () -> raise Exit);
  show (fun () -> raise Sys.Break);
  show (fun () -> raise (Sys_error "io"));
  (* Locations, printed in full so the comparison covers the file,
     the line and the column, not just the constructor. *)
  (try ignore (match 1 with 2 -> 3 | _ when false -> 4)
   with Match_failure (s, l, c) ->
     print_string s; print_string " "; p l; p c);
  (try assert (1 = 2)
   with Assert_failure (s, l, c) ->
     print_string s; print_string " "; p l; p c);
  (try (let 1 = 2 in ()) with Match_failure (s, l, c) ->
     print_string s; print_string " "; p l; p c);
  let g = function 1 -> 1 | _ when false -> 2 in
  (try ignore (g 5) with Match_failure (s, l, c) ->
     print_string s; print_string " "; p l; p c);
  let h (a :: _) = a in
  (try ignore (h []) with Match_failure (s, l, c) ->
     print_string s; print_string " "; p l; p c)
