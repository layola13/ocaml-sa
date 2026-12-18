(* Scanning from real files. Scanning.open_in reads the channel in
   1024-byte chunks and closes it when the input ends, from_channel
   leaves the channel open, and the deprecated fscanf memoises one
   buffer per channel so successive calls keep their lookahead.
   Tokens and numbers here deliberately cross the 1024-byte refill
   boundary, because a buffer that only works inside one chunk
   would pass every small test in the corpus. *)

[@@@warning "-3"]

let show label f =
  print_endline
    (label ^ " "
     ^ (try f () with
        | Sys_error s -> "Sys_error [" ^ String.escaped s ^ "]"
        | Scanf.Scan_failure s -> "Scan_failure [" ^ s ^ "]"
        | End_of_file -> "End_of_file"
        | Invalid_argument s -> "Invalid_argument [" ^ s ^ "]"
        | Failure s -> "Failure [" ^ s ^ "]"))

module Sc = Scanf.Scanning

let () =
  let oc = open_out "data.txt" in
  output_string oc "name = apples\ncount = 42\nprice = 2.5\n";
  close_out oc;
  let ib = Sc.open_in "data.txt" in
  show "name_of_input" (fun () -> Sc.name_of_input ib);
  show "open_in" (fun () ->
      Scanf.bscanf ib "name = %s\ncount = %d\nprice = %f\n"
        (fun s n x -> Printf.sprintf "%s %d %.17g" s n x));
  show "open_in end" (fun () -> string_of_bool (Sc.end_of_input ib));
  show "open_in past end" (fun () -> Scanf.bscanf ib "%d" string_of_int);
  Sc.close_in ib;
  show "missing file" (fun () ->
      ignore (Sc.open_in "no-such-file.txt");
      "opened");
  show "from_file" (fun () ->
      let ib = Sc.from_file "data.txt" in
      let s = Scanf.bscanf ib "name = %s" (fun s -> s) in
      Sc.close_in ib;
      s)

let () =
  (* Binary bytes, NUL included, and the bin spellings of the
     openers. %c is the conversion that does not skip anything. *)
  let oc = open_out_bin "data.bin" in
  output_string oc "A\000B\255 7\n";
  close_out oc;
  show "open_in_bin" (fun () ->
      let ib = Sc.open_in_bin "data.bin" in
      let r =
        Scanf.bscanf ib "%c%c%c%c %d" (fun a b c d n ->
            Printf.sprintf "%d %d %d %d %d" (Char.code a) (Char.code b)
              (Char.code c) (Char.code d) n)
      in
      Sc.close_in ib;
      r);
  show "from_file_bin name" (fun () ->
      let ib = Sc.from_file_bin "data.bin" in
      let s = Sc.name_of_input ib in
      Sc.close_in ib;
      s)

let () =
  (* from_channel starts where the channel is, and closing the
     scanning buffer closes the channel under it. *)
  let ic = open_in "data.txt" in
  show "channel first line" (fun () -> input_line ic);
  let ib = Sc.from_channel ic in
  show "from_channel name" (fun () -> Sc.name_of_input ib);
  show "from_channel" (fun () ->
      Scanf.bscanf ib "count = %d\n" string_of_int);
  Sc.close_in ib;
  show "channel after close" (fun () -> input_line ic)

let () =
  (* The deprecated pair. fscanf memoises its buffer per channel,
     which is the only reason two calls in a row see consecutive
     input instead of the second one losing the lookahead. *)
  let ic = open_in "data.txt" in
  show "fscanf" (fun () -> Scanf.fscanf ic "name = %s\n" (fun s -> s));
  show "fscanf again" (fun () -> Scanf.fscanf ic "count = %d\n" string_of_int);
  show "kfscanf" (fun () ->
      Scanf.kfscanf ic (fun _ _ -> "ef") "price = %f\n" (fun x ->
          Printf.sprintf "%.17g" x));
  show "kfscanf error" (fun () ->
      Scanf.kfscanf ic
        (fun _ e ->
          match e with End_of_file -> "ef End_of_file" | _ -> "ef other")
        "%d" string_of_int);
  close_in ic

let () =
  (* Past one refill: a token longer than the buffer, then numbers
     whose digits straddle the boundary, summed. *)
  let oc = open_out "big.txt" in
  output_string oc (String.make 3000 'a');
  output_char oc '\n';
  for i = 0 to 999 do
    Printf.fprintf oc "%d " i
  done;
  output_string oc "end\n";
  close_out oc;
  let ib = Sc.open_in "big.txt" in
  show "long token" (fun () ->
      Scanf.bscanf ib "%s\n" (fun s -> string_of_int (String.length s)));
  show "sum across refills" (fun () ->
      let rec go acc i =
        if i = 1000 then acc
        else go (acc + Scanf.bscanf ib "%d " (fun n -> n)) (i + 1)
      in
      string_of_int (go 0 0));
  show "tail" (fun () -> Scanf.bscanf ib "%s%n%l" (fun s n l ->
      Printf.sprintf "%s chars=%d lines=%d" s n l));
  Sc.close_in ib;
  (* A scan that fails partway leaves the buffer where it stopped,
     and the next scan reads from there. *)
  let ib = Sc.open_in "data.txt" in
  show "failing scan" (fun () -> Scanf.bscanf ib "name = %d" string_of_int);
  show "after failure" (fun () -> Scanf.bscanf ib "%s" (fun s -> s));
  Sc.close_in ib
