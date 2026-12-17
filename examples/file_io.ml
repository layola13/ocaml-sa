(* 文件 IO：写一个文件，再用几种姿势读回来。
   程序在自己的临时目录里干活，跑完不留垃圾；channel 是真的，
   65536 字节缓冲、flush 时机、End_of_file 都跟原版一致。 *)

let () =
  let dir = Filename.temp_file "ocaml_sa_example" "" in
  Sys.remove dir;
  Sys.mkdir dir 0o755;
  let path = Filename.concat dir "notes.txt" in

  let oc = open_out path in
  List.iter
    (fun line -> output_string oc line; output_char oc '\n')
    [ "first line"; "second line, a bit longer"; "third" ];
  close_out oc;
  print_endline
    ("wrote notes.txt, it exists: " ^ string_of_bool (Sys.file_exists path));

  (* 一行行读，End_of_file 收尾。 *)
  let ic = open_in path in
  let n = ref 0 in
  (try
     while true do
       let line = input_line ic in
       incr n;
       print_endline ("  " ^ string_of_int !n ^ ". " ^ line)
     done
   with End_of_file -> ());
  close_in ic;

  (* 整块读加 seek：跳到第二个词那里读四个字节。 *)
  let ic = open_in_bin path in
  let size = in_channel_length ic in
  seek_in ic 6;
  let word = really_input_string ic 4 in
  close_in ic;
  print_endline
    ("size " ^ string_of_int size ^ " bytes, bytes 6..9 are \"" ^ word ^ "\"");
  print_endline ("Digest: " ^ Digest.to_hex (Digest.file path));

  (* 二进制写读：output_binary_int 是 32 位大端，原版的形状。 *)
  let bin = Filename.concat dir "nums.bin" in
  let oc = open_out_bin bin in
  List.iter (output_binary_int oc) [ 1; -2; 300000 ];
  close_out oc;
  let ic = open_in_bin bin in
  let a = input_binary_int ic in
  let b = input_binary_int ic in
  let c = input_binary_int ic in
  close_in ic;
  print_endline
    ("binary round trip: "
    ^ String.concat " " (List.map string_of_int [ a; b; c ]));

  print_endline
    ("directory holds: "
    ^ String.concat ", "
        (List.sort compare (Array.to_list (Sys.readdir dir))));
  Sys.remove path;
  Sys.remove bin;
  Sys.rmdir dir;
  print_endline "cleaned up"
