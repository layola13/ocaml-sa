(* Printf beyond the conversions, which the matrix covers: the
   channel and buffer faces, %a and %t, sub-formats, formats as
   values, partial application, and when a bad conversion raises. *)

let () =
  Printf.printf "printf %d %s\n" 1 "one";
  Printf.eprintf "eprintf goes to stderr\n";
  Printf.fprintf stdout "fprintf %05.2f\n" 3.14159;
  let b = Buffer.create 16 in
  Printf.bprintf b "bprintf %d" 2;
  Printf.bprintf b " and %s" "more";
  print_endline (Buffer.contents b);
  (* ifprintf takes the arguments and prints nothing, but the
     arguments still evaluate. *)
  let n = ref 0 in
  Printf.ifprintf stdout "%d %s %f" (incr n; 1) (incr n; "x") (incr n; 1.5);
  print_endline ("ifprintf evaluated " ^ string_of_int !n ^ " arguments");
  print_endline (Printf.ksprintf (fun s -> "[" ^ s ^ "]") "k %d" 3);
  print_endline (Printf.kprintf (fun s -> s ^ "!") "kprintf %s" "hi");
  Printf.kfprintf (fun _ -> print_endline " <- kfprintf") stdout "kf %d" 4;
  let b = Buffer.create 16 in
  print_endline (Buffer.contents (Printf.kbprintf (fun b -> b) b "kb %d" 5))

let () =
  (* %a and %t, on strings and on channels. The printer for %a on a
     channel receives the channel itself. *)
  let pp_int oc n = Printf.fprintf oc "<%d>" n in
  Printf.printf "channel %a %t\n" pp_int 7 (fun oc -> output_string oc "thunk");
  print_endline
    (Printf.sprintf "string %a %t"
       (fun () v -> "v" ^ string_of_int v) 8 (fun () -> "t"));
  let b = Buffer.create 16 in
  Printf.bprintf b "buffer %a" (fun b v -> Printf.bprintf b "<%d>" v) 9;
  print_endline (Buffer.contents b);
  (* %! flushes; with stdout and stderr both buffered the order in a
     merged stream is the observable part, and the IO harness owns
     that. Here it just has to run. *)
  Printf.printf "flush%! done\n"

let () =
  (* Sub-formats: %(% %) takes a format and then its arguments,
     %{% %} prints the format's type. *)
  print_endline (Printf.sprintf "subst %(%s-%d%) end" "%s+%d" "x" 3);
  print_endline (Printf.sprintf "arg %{%s%} %{%d-%f%}" "%s" "%d-%f");
  print_endline (Printf.sprintf "%(%d%)" "%05d" 42);
  (* Formats as values: stored, passed, concatenated, printed. *)
  let fmt : (int -> string -> string, unit, string) format = "%d %s" in
  let g f = Printf.sprintf f 1 "x" in
  print_endline (g fmt);
  print_endline (Printf.sprintf (("%d" ^^ "-%s" ^^ "-%f")) 1 "a" 1.5);
  print_endline (string_of_format ("%d" ^^ "%s"));
  print_endline (string_of_format fmt);
  let again = format_of_string fmt in
  print_endline (Printf.sprintf again 2 "y");
  let fmts : (int -> string, unit, string) format list = [ "%d"; "%05d"; "%#x" ] in
  List.iter (fun f -> print_endline (Printf.sprintf f 255)) fmts

let () =
  (* Partial application: the format is consumed once, the closure
     is reusable, and effects happen when each argument lands. *)
  let f = Printf.sprintf "%s=%d" "n" in
  print_endline (f 1 ^ " " ^ f 2);
  let log = ref [] in
  let mark s v = log := s :: !log; v in
  let g = Printf.sprintf "%d%d" (mark "a" 1) in
  print_endline ("so far " ^ String.concat "," (List.rev !log));
  print_endline (g (mark "b" 2) ^ " " ^ String.concat "," (List.rev !log));
  (* A bad conversion is delayed: Acc_invalid_arg raises when the
     accumulator is output, after the earlier arguments ran and
     after earlier text reached a channel. *)
  let n = ref 0 in
  print_endline
    (try Printf.sprintf "%d %_d" (incr n; 1)
     with Invalid_argument m -> m ^ " after " ^ string_of_int !n ^ " effects");
  (try Printf.printf "before the bad one %_d\n"
   with Invalid_argument m -> Printf.printf "[%s]\n" m);
  print_endline
    (try Printf.sprintf "%[a-z]" "x" with Invalid_argument m -> m);
  (* Formatting literals pass through Printf untouched. *)
  print_endline (Printf.sprintf "@[<hv 2>box@] @{<tag>t@} @@ @. %s" "end");
  print_endline (Printf.sprintf "%c%c %l %n" 'a' 'b' 3 4)
