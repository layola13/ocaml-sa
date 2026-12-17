(* Text that is not ASCII, through stdin both ways. Channels move
   bytes and know nothing about characters, so the lengths here are
   byte lengths, and a chunk boundary can land in the middle of a
   character without anything minding. *)
let () =
  let rec lines () =
    match (try Some (input_line stdin) with End_of_file -> None) with
    | None -> []
    | Some s -> s :: lines ()
  in
  let ls = lines () in
  List.iter
    (fun s -> print_endline (s ^ "  (" ^ string_of_int (String.length s)
                             ^ " bytes)"))
    ls;
  let oc = open_out "echo.txt" in
  List.iter (fun s -> output_string oc (s ^ "\n")) ls;
  close_out oc;
  print_endline ("lines " ^ string_of_int (List.length ls))
