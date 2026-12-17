(* In_channel and Out_channel over the same channels: the option
   spellings of the readers, input_all at and around the buffer
   size, the with_open family closing up after both a normal return
   and an exception, and int64 positions. *)

let show label f =
  print_endline
    (label ^ " "
     ^ (try f () with
        | Sys_error s -> "Sys_error [" ^ String.escaped s ^ "]"
        | End_of_file -> "End_of_file"
        | Invalid_argument s -> "Invalid_argument [" ^ s ^ "]"
        | Failure s -> "Failure [" ^ s ^ "]"
        | Not_found -> "Not_found"
        | Sys_blocked_io -> "Sys_blocked_io"))

let opt f = function None -> "None" | Some v -> "Some " ^ f v
let () =
  print_endline ("same channels "
                 ^ string_of_bool (In_channel.stdin == stdin)
                 ^ " " ^ string_of_bool (Out_channel.stdout == stdout)
                 ^ " " ^ string_of_bool (Out_channel.stderr == stderr));
  Out_channel.with_open_bin "f" (fun oc ->
    Out_channel.output_string oc "one\ntwo\n";
    Out_channel.output_char oc '3';
    Out_channel.output_byte oc 10;
    Out_channel.output_bytes oc (Bytes.of_string "four\n");
    Out_channel.output oc (Bytes.of_string "012345") 2 2;
    Out_channel.output_substring oc "abcdefgh" 3 2;
    Out_channel.output_char oc '\n';
    Out_channel.flush oc;
    print_endline ("pos inside " ^ Int64.to_string (Out_channel.pos oc)
                   ^ " len " ^ Int64.to_string (Out_channel.length oc)));
  In_channel.with_open_bin "f" (fun ic ->
    print_endline ("len " ^ Int64.to_string (In_channel.length ic));
    print_endline ("line " ^ opt (fun s -> "[" ^ s ^ "]") (In_channel.input_line ic));
    print_endline ("char " ^ opt (String.make 1) (In_channel.input_char ic));
    print_endline ("byte " ^ opt string_of_int (In_channel.input_byte ic));
    In_channel.seek ic 0L;
    print_endline ("all [" ^ String.escaped (In_channel.input_all ic) ^ "]");
    print_endline ("line at eof " ^ opt (fun s -> s) (In_channel.input_line ic));
    print_endline ("char at eof " ^ opt (String.make 1) (In_channel.input_char ic));
    print_endline ("byte at eof " ^ opt string_of_int (In_channel.input_byte ic));
    print_endline ("all at eof [" ^ In_channel.input_all ic ^ "]");
    let b = Bytes.make 4 '.' in
    print_endline ("really at eof "
                   ^ opt (fun () -> "()") (In_channel.really_input ic b 0 1));
    print_endline ("really_string at eof "
                   ^ opt (fun s -> s) (In_channel.really_input_string ic 1));
    print_endline ("really_string 0 "
                   ^ opt (fun s -> "[" ^ s ^ "]") (In_channel.really_input_string ic 0)));
  (* input_all where the initial size guess is exactly right, one
     short, and useless. *)
  List.iter
    (fun n ->
       let oc = Out_channel.open_bin "g" in
       Out_channel.output_string oc (String.make n 'g');
       Out_channel.close oc;
       let ic = In_channel.open_bin "g" in
       let s = In_channel.input_all ic in
       In_channel.close ic;
       print_endline ("input_all " ^ string_of_int n ^ " -> "
                      ^ string_of_int (String.length s)
                      ^ " " ^ Digest.to_hex (Digest.string s)))
    [ 0; 1; 65535; 65536; 65537; 131072; 200000 ];
  let ic = In_channel.open_bin "g" in
  let _ = In_channel.really_input_string ic 100000 in
  print_endline ("input_all rest "
                 ^ string_of_int (String.length (In_channel.input_all ic))
                 ^ " pos " ^ Int64.to_string (In_channel.pos ic));
  In_channel.close ic;
  let ic = In_channel.open_bin "/dev/null" in
  print_endline ("input_all null [" ^ In_channel.input_all ic ^ "]");
  In_channel.close ic;
  (* An exception inside with_open: the channel still closes, and
     closing flushes, so the partial content is on disk. *)
  show "with_open raises" (fun () ->
    Out_channel.with_open_text "partial" (fun oc ->
      Out_channel.output_string oc "written before\n";
      failwith "midway"));
  show "partial content" (fun () ->
    In_channel.with_open_text "partial" In_channel.input_all
    |> String.escaped);
  show "with_open missing" (fun () ->
    In_channel.with_open_bin "nosuch" (fun _ -> "opened"));
  Out_channel.with_open_gen [Open_wronly; Open_creat; Open_excl] 0o600 "gen"
    (fun oc -> Out_channel.output_string oc "gen\n");
  show "with_open_gen in" (fun () ->
    In_channel.with_open_gen [Open_rdonly] 0 "gen" (fun ic ->
      match In_channel.input_line ic with Some s -> s | None -> "none"));
  let oc = Out_channel.open_text "t" in
  Out_channel.set_binary_mode oc true;
  Out_channel.output_string oc "a\r\nb";
  Out_channel.close_noerr oc;
  let ic = In_channel.open_text "t" in
  In_channel.set_binary_mode ic true;
  let b = Bytes.create 8 in
  let n = In_channel.input ic b 0 8 in
  print_endline ("input " ^ string_of_int n
                 ^ " [" ^ String.escaped (Bytes.sub_string b 0 n) ^ "]");
  In_channel.close_noerr ic;
  Out_channel.flush_all ();
  (* stdin whole, which is a pipe in one variant and a file in the
     other; input_all cannot guess a pipe's size and has to grow. *)
  let s = In_channel.input_all In_channel.stdin in
  print_endline ("stdin all len " ^ string_of_int (String.length s)
                 ^ " digest " ^ Digest.to_hex (Digest.string s)
                 ^ " pos " ^ Int64.to_string (In_channel.pos In_channel.stdin))
