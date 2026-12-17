(* Four bytes big-endian, modulo 2^32 in both directions, with the
   sign put back on the way in. A short read consumes what there was
   before raising. The tree checks the exact bytes. *)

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

let () =
  let values =
    [ 0; 1; -1; 255; 256; 65535; 0x7fffffff; -0x80000000; 0x100000000;
      0x12345678; -5; max_int; min_int; 0xdeadbeef ]
  in
  let oc = open_out_bin "b" in
  List.iter (output_binary_int oc) values;
  close_out oc;
  let ic = open_in_bin "b" in
  List.iter
    (fun v -> print_endline (string_of_int v ^ " -> "
                             ^ string_of_int (input_binary_int ic)))
    values;
  show "one too many" (fun () -> string_of_int (input_binary_int ic));
  close_in ic;
  let oc = open_out_bin "short" in output_string oc "xy"; close_out oc;
  let ic = open_in_bin "short" in
  show "short" (fun () -> string_of_int (input_binary_int ic));
  show "pos after short" (fun () -> string_of_int (pos_in ic));
  close_in ic;
  (* Interleaved with ordinary bytes, which is how a format would
     actually use it. *)
  let oc = open_out_bin "fmt" in
  output_string oc "HDR"; output_binary_int oc 3;
  List.iter (fun s -> output_binary_int oc (String.length s);
                      output_string oc s) [ "one"; ""; "three!" ];
  close_out oc;
  let ic = open_in_bin "fmt" in
  show "header" (fun () -> really_input_string ic 3);
  let n = input_binary_int ic in
  for _ = 1 to n do
    let len = input_binary_int ic in
    print_endline ("field [" ^ really_input_string ic len ^ "]")
  done;
  close_in ic
