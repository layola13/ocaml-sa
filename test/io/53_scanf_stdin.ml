(* Scanf.scanf over real stdin, through a pipe, a regular file, an
   empty input and one that stops in the middle of a line. The
   scanning buffer reads the channel in 1024-byte chunks and keeps
   its lookahead character, so successive scanf calls have to agree
   about where they are, and a direct input_line afterwards finds
   whatever the buffer already took -- stock's behaviour, locked
   here rather than tidied up. *)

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

let () =
  show "name" (fun () -> Scanf.Scanning.name_of_input Scanf.Scanning.stdin);
  show "beginning" (fun () ->
      string_of_bool (Scanf.Scanning.beginning_of_input Scanf.Scanning.stdin));
  show "row" (fun () ->
      Scanf.scanf "%d %s %f\n" (fun n s x ->
          Printf.sprintf "%d %s %.17g" n s x));
  show "pairs" (fun () ->
      Scanf.scanf "%_c=%d;%_c=%d\n" (fun a b -> Printf.sprintf "%d %d" a b));
  show "word" (fun () -> Scanf.scanf "%s" (fun s -> "[" ^ s ^ "]"));
  show "past end %d" (fun () -> Scanf.scanf "%d" string_of_int);
  show "past end %s" (fun () -> Scanf.scanf "%s" (fun s -> "[" ^ s ^ "]"));
  show "end_of_input" (fun () ->
      string_of_bool (Scanf.Scanning.end_of_input Scanf.Scanning.stdin));
  show "direct input_line" (fun () -> "[" ^ input_line stdin ^ "]");
  show "counters" (fun () ->
      Scanf.scanf "%n%l%N" (fun n l t -> Printf.sprintf "chars=%d lines=%d tokens=%d" n l t))
