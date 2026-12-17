(* output_binary_int when fewer than four bytes remain in the
   buffer. Stock puts the bytes through one at a time, so with three
   left the first three fill the buffer and the fourth pushes all
   65536 out; it does not flush first and start the int in a fresh
   buffer. *)
let on_disk name =
  let ic = open_in_bin name in
  let n = in_channel_length ic in close_in ic; n
let () =
  List.iter
    (fun left ->
       let name = "left" ^ string_of_int left in
       let oc = open_out_bin name in
       output_string oc (String.make (65536 - left) 'o');
       output_binary_int oc 0x01020304;
       print_endline ("binary int with " ^ string_of_int left
                      ^ " left: disk " ^ string_of_int (on_disk name)
                      ^ " pos " ^ string_of_int (pos_out oc));
       close_out oc)
    [ 5; 4; 3; 2; 1; 0 ]
