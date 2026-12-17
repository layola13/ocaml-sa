(* A small honest program rather than a probe: read a log from
   stdin, count words per level, write a summary and the errors to
   their own files, and copy the input through in chunks. It runs
   over a pipe and a file, and the chunk copy is written the way a
   person writes it, so the 65535/1 chunking shows up in the count
   of chunks for the file variant. *)
let () =
  let levels = Hashtbl.create 8 in
  let errors = open_out "errors.log" in
  let lines = ref 0 and words = ref 0 in
  let rec go () =
    match (try Some (input_line stdin) with End_of_file -> None) with
    | None -> ()
    | Some line ->
        incr lines;
        let parts = String.split_on_char ' ' line in
        words := !words + List.length (List.filter (fun s -> s <> "") parts);
        (match parts with
         | level :: _ ->
             let n = try Hashtbl.find levels level with Not_found -> 0 in
             Hashtbl.replace levels level (n + 1);
             if level = "ERROR" then output_string errors (line ^ "\n")
         | [] -> ());
        go ()
  in
  go ();
  close_out errors;
  let names =
    List.sort String.compare
      (Hashtbl.fold (fun k _ acc -> k :: acc) levels [])
  in
  let oc = open_out "summary" in
  output_string oc (Printf.sprintf "lines %d words %d\n" !lines !words);
  List.iter
    (fun n -> output_string oc
                (Printf.sprintf "%s %d\n" n (Hashtbl.find levels n)))
    names;
  close_out oc;
  print_endline ("lines " ^ string_of_int !lines
                 ^ " words " ^ string_of_int !words
                 ^ " levels " ^ String.concat "," names);
  (* A binary copy of a file the harness placed, in 65535-byte asks. *)
  let ic = open_in_bin "input.bin" in
  let oc = open_out_bin "copy.bin" in
  let b = Bytes.create 65535 in
  let rec copy chunks total =
    let n = input ic b 0 65535 in
    if n = 0 then (chunks, total)
    else begin output oc b 0 n; copy (chunks + 1) (total + n) end
  in
  let chunks, total = copy 0 0 in
  close_in ic; close_out oc;
  print_endline ("copied " ^ string_of_int total ^ " bytes in "
                 ^ string_of_int chunks ^ " chunks, digest "
                 ^ Digest.to_hex (Digest.file "copy.bin")
                 ^ " matches "
                 ^ string_of_bool (Digest.file "copy.bin"
                                   = Digest.file "input.bin"))
