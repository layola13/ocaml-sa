(* Asking a big regular file for 65535 bytes at a time answers
   65535, 1, 65535, 1: input gives back only what the one buffer
   holds, and an empty buffer reads the kernel exactly once. A pipe
   cannot be asked this, since how much a pipe read returns is the
   scheduler's business, so the chunk sizes live here and the pipe
   case checks content instead. *)
let () =
  let b = Bytes.create 200000 in
  let all = Buffer.create 160000 in
  let rec go n =
    let r = input stdin b 0 65535 in
    print_endline ("chunk " ^ string_of_int n ^ " " ^ string_of_int r
                   ^ " pos " ^ string_of_int (pos_in stdin)
                   ^ (if r > 0 then " first " ^ String.make 1 (Bytes.get b 0)
                                    ^ " last " ^ String.make 1 (Bytes.get b (r - 1))
                      else ""));
    if r > 0 then begin Buffer.add_subbytes all b 0 r; go (n + 1) end
  in
  go 0;
  print_endline ("total " ^ string_of_int (Buffer.length all)
                 ^ " digest " ^ Digest.to_hex (Digest.string (Buffer.contents all)));
  (* One huge ask from the start again: still one buffer's worth. *)
  seek_in stdin 0;
  let r = input stdin b 0 200000 in
  print_endline ("ask 200000 got " ^ string_of_int r);
  let r = input stdin b 0 200000 in
  print_endline ("ask again got " ^ string_of_int r
                 ^ " pos " ^ string_of_int (pos_in stdin));
  let _ = input_byte stdin in
  let r = input stdin b 0 200000 in
  print_endline ("after a byte got " ^ string_of_int r)
