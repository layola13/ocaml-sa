(* Scanning buffers, readers, and format strings read from input.

   The buffer is where Scanf stops being a pure function of a string:
   a scan may look one character ahead, that character lives in the
   buffer, and the next scan from the same buffer has to see it.
   Counters keep counting across scans for the same reason. Files
   and stdin belong to the IO harness, which can compare the whole
   directory; what is here needs no filesystem, so it can run in the
   plain corpus.

   %r and the format-string conversions are the shapes that exercise
   the heterogeneous reader list hardest, including a reader inside
   a format that was itself read from the input. *)

[@@@warning "-3"]

let t label f =
  Printf.printf "%-26s = %s\n" label
    (try f ()
     with Failure m -> "Failure " ^ m
     | Scanf.Scan_failure m -> "Scan_failure " ^ m
     | End_of_file -> "End_of_file"
     | Invalid_argument m -> "Invalid_argument " ^ m
     | Sys_error m -> "Sys_error " ^ m)

module Sc = Scanf.Scanning
let ss = Scanf.sscanf

let () =
  t "name_of_input string" (fun () -> Sc.name_of_input (Sc.from_string "x"));
  t "name_of_input function" (fun () ->
      Sc.name_of_input (Sc.from_function (fun () -> 'x')));
  t "name_of_input stdin" (fun () -> Sc.name_of_input Sc.stdin);
  t "stdib is stdin" (fun () -> string_of_bool (Sc.stdin == Sc.stdib));
  (* "-" is stdin by name, and the same buffer, not a second one
     over the same channel -- a second buffer would lose the
     lookahead character. *)
  t "open_in -" (fun () -> string_of_bool (Sc.open_in "-" == Sc.stdin));
  t "beginning and end" (fun () ->
      let ib = Sc.from_string "42" in
      let before = Sc.beginning_of_input ib in
      let n = Scanf.bscanf ib "%d" (fun n -> n) in
      Printf.sprintf "%b %d %b %b" before n (Sc.beginning_of_input ib)
        (Sc.end_of_input ib));
  t "empty buffer" (fun () ->
      let ib = Sc.from_string "" in
      Printf.sprintf "%b %b %b" (Sc.beginning_of_input ib)
        (Sc.end_of_input ib) (Sc.beginning_of_input ib));
  (* The lookahead character belongs to the buffer. %d has to peek
     at the x to know the number ended, and the next scan still gets
     it. *)
  t "lookahead kept" (fun () ->
      let ib = Sc.from_string "42x" in
      let n = Scanf.bscanf ib "%d" (fun n -> n) in
      let c = Scanf.bscanf ib "%c" (fun c -> c) in
      Printf.sprintf "%d %c %b" n c (Sc.end_of_input ib));
  t "counters across scans" (fun () ->
      let ib = Sc.from_string "ab 42\ncd 7" in
      let a =
        Scanf.bscanf ib "%s %d%n"
          (fun s n c -> Printf.sprintf "%s %d @%d" s n c)
      in
      let b =
        Scanf.bscanf ib " %s %d%n%l%N"
          (fun s n c l tok -> Printf.sprintf "%s %d @%d l%d t%d" s n c l tok)
      in
      a ^ " / " ^ b);
  t "close_in string" (fun () ->
      let ib = Sc.from_string "42" in
      Sc.close_in ib;
      Scanf.bscanf ib "%d" string_of_int);
  t "from_function" (fun () ->
      let rest = ref "7 8" in
      let next () =
        match !rest with
        | "" -> raise End_of_file
        | x ->
            rest := String.sub x 1 (String.length x - 1);
            x.[0]
      in
      let ib = Sc.from_function next in
      let a = Scanf.bscanf ib "%d" (fun n -> n) in
      let b = Scanf.bscanf ib " %d" (fun n -> n) in
      Printf.sprintf "%d %d %b" a b (Sc.end_of_input ib));
  (* A source that raises something other than End_of_file: Failure
     is one of the three the scanner catches and re-reports with a
     character number, which is stock's behaviour, not a choice we
     made here. *)
  t "from_function raises" (fun () ->
      let ib = Sc.from_function (fun () -> failwith "source boom") in
      Scanf.bscanf ib "%d" string_of_int);
  t "big token" (fun () ->
      let s = String.make 5000 'a' in
      ss s "%s" (fun x -> string_of_int (String.length x)));
  t "many scans" (fun () ->
      let ib =
        Sc.from_string (String.concat " " (List.init 1000 string_of_int))
      in
      let rec go acc i =
        if i = 1000 then acc
        else go (acc + Scanf.bscanf ib " %d" (fun n -> n)) (i + 1)
      in
      string_of_int (go 0 0))

let () =
  (* kscanf hands the exception to a function instead of raising it,
     and what it hands over is the raw one: the "scanf: bad input at
     char number" wrapping belongs to bscanf's own error function,
     so a Failure from a number parser arrives as a Failure here.
     Invalid_argument does not go to the error function at all. *)
  let show = function
    | Scanf.Scan_failure m -> "Scan_failure: " ^ m
    | Failure m -> "Failure: " ^ m
    | End_of_file -> "End_of_file"
    | _ -> "something else"
  in
  t "kscanf Scan_failure" (fun () ->
      Scanf.kscanf (Sc.from_string "x") (fun _ e -> show e) "%d"
        string_of_int);
  t "kscanf End_of_file" (fun () ->
      Scanf.kscanf (Sc.from_string "") (fun _ e -> show e) "%d"
        string_of_int);
  t "kscanf Failure" (fun () ->
      Scanf.kscanf (Sc.from_string "9999999999999999999")
        (fun _ e -> show e) "%d" string_of_int);
  t "kscanf buffer handed over" (fun () ->
      let ib = Sc.from_string "1 x 2" in
      Scanf.kscanf ib
        (fun ib _ -> Printf.sprintf "ef, end=%b" (Sc.end_of_input ib))
        "%d %d" (fun _ _ -> "no"));
  t "kscanf Invalid escapes" (fun () ->
      Scanf.kscanf (Sc.from_string "x") (fun _ _ -> "ef") "%a"
        (fun _ _ -> "no"));
  t "ksscanf ok" (fun () ->
      Scanf.ksscanf "42" (fun _ _ -> "ef") "%d" string_of_int);
  t "ksscanf error" (fun () ->
      Scanf.ksscanf "x" (fun _ e -> show e) "%d" string_of_int)

let () =
  (* %r readers. They are taken before the receiver, in format order,
     they read from the same buffer, and an exception out of one is
     reported like any other scanning failure. *)
  t "%r" (fun () ->
      let read ib =
        Scanf.bscanf ib "%[a-z]" (fun s -> String.uppercase_ascii s)
      in
      ss "abc;42" "%r;%d" read (fun s n -> Printf.sprintf "%s %d" s n));
  t "%r two readers" (fun () ->
      let r1 ib = Scanf.bscanf ib "%d" (fun n -> n + 1) in
      let r2 ib = Scanf.bscanf ib "%s" (fun s -> s ^ "!") in
      ss "1 x" "%r %r" r1 r2 (fun n s -> Printf.sprintf "%d %s" n s));
  t "%_r" (fun () ->
      let r ib = Scanf.bscanf ib "%d" (fun n -> n) in
      ss "1 2" "%_r %d" r string_of_int);
  t "%r order" (fun () ->
      let log = ref [] in
      let r ib =
        log := "reader" :: !log;
        Scanf.bscanf ib "%d" (fun n -> n)
      in
      let out =
        ss "1 2" "%r %d" r
          (fun a b ->
            log := "receiver" :: !log;
            Printf.sprintf "%d %d" a b)
      in
      out ^ " " ^ String.concat "," (List.rev !log));
  t "%r raises Failure" (fun () ->
      ss "x" "%r" (fun _ -> failwith "reader boom") (fun _ -> "no"));
  t "%r raises Scan_failure" (fun () ->
      ss "x" "%r" (fun _ -> raise (Scanf.Scan_failure "mine"))
        (fun _ -> "no"));
  t "%r raises End_of_file" (fun () ->
      ss "x" "%r" (fun _ -> raise End_of_file) (fun _ -> "no"));
  (* A reader that is an ordinary recursive parser over the buffer:
     nested parentheses, counted. *)
  t "%r recursive" (fun () ->
      let rec depth ib =
        Scanf.bscanf ib "%0c" (fun c ->
            if c = '(' then begin
              let _ = Scanf.bscanf ib "%c" (fun c -> c) in
              let inner = depth ib in
              let _ = Scanf.bscanf ib ")" () in
              inner + 1
            end else begin
              let _ = Scanf.bscanf ib "%[a-z]" (fun s -> s) in
              0
            end)
      in
      ss "(((x)))" "%r" depth string_of_int)

let () =
  (* Format strings read from input. parse_format and the type
     checker for formats came in with CamlinternalFormat in the
     Printf section; this is the first corpus that makes them run on
     a format nobody wrote at compile time. *)
  t "%{%i%}" (fun () ->
      ss "fmt:\"number is %u\"" "fmt:%{%i%}" (fun f -> string_of_format f));
  t "%{%i%} mismatch" (fun () ->
      ss "\"%s\"" "%{%i%}" (fun f -> string_of_format f));
  t "%(%i%)" (fun () ->
      ss "\"%4d\"1234.00" "%(%i%)"
        (fun f i -> Printf.sprintf "%s %d" (string_of_format f) i));
  t "%_(%i%)" (fun () -> ss "\"%4d\"1234.00" "%_(%i%)" string_of_int);
  t "%(%s %d%)" (fun () ->
      ss "\"%s = %d\"count = 7" "%(%s = %d%)"
        (fun _ s n -> Printf.sprintf "%s %d" s n));
  t "%r inside %( %)" (fun () ->
      let r ib = Scanf.bscanf ib "%d" (fun n -> n * 10) in
      ss "\"%r!\"5!" "%(%r!%)" r
        (fun f n -> Printf.sprintf "%s %d" (string_of_format f) n));
  t "format_from_string" (fun () ->
      let f = Scanf.format_from_string "%05d-%s" "%d-%s" in
      ss "00042-x" f (fun n s -> Printf.sprintf "%d %s" n s));
  t "format_from_string bad" (fun () ->
      ignore (Scanf.format_from_string "%s" "%d");
      "no");
  t "format_from_string junk" (fun () ->
      ignore (Scanf.format_from_string "%q" "%d");
      "no");
  t "sscanf_format" (fun () ->
      Scanf.sscanf_format "\"%d %s\"" "%d %s" string_of_format);
  t "bscanf_format" (fun () ->
      let ib = Sc.from_string "\"%d-%s\" rest" in
      let f = Scanf.bscanf_format ib "%d-%s" (fun f -> f) in
      let s = Scanf.bscanf ib " %s" (fun s -> s) in
      string_of_format f ^ " " ^ s);
  t "unescaped" (fun () -> String.escaped (Scanf.unescaped "a\\n\\x41b"));
  t "unescaped round trip" (fun () ->
      let s = "a\n\t\"\\ \000\255" in
      string_of_bool (Scanf.unescaped (String.escaped s) = s));
  t "unescaped bad" (fun () -> Scanf.unescaped "\"");
  (* Formats as values on the scanning side too: stored, reused, and
     concatenated with ^^, whose seam the scanner has to walk. *)
  t "format reused" (fun () ->
      let fmt : (_, _, _, _, _, _) format6 = "%d:%s" in
      let a = ss "1:a" fmt (fun _ s -> s) in
      let b = ss "2:b" fmt (fun _ s -> s) in
      a ^ b);
  t "^^ format" (fun () ->
      ss "42-x" ("%d" ^^ "-%s") (fun n s -> Printf.sprintf "%d %s" n s));
  t "partial sscanf" (fun () ->
      let f = ss "1 2" "%d %d" in
      f (fun a b -> Printf.sprintf "%d+%d" a b));
  t "nested sscanf" (fun () ->
      ss "a=1;b=2" "%[^;];%s"
        (fun a b ->
          let x = ss a "%_c=%d" (fun n -> n) in
          let y = ss b "%_c=%d" (fun n -> n) in
          Printf.sprintf "%d %d" x y));
  (* open Scanf, and the module through an alias, so the paths are
     not all spelled the long way. *)
  t "open Scanf" (fun () ->
      let open Scanf in
      sscanf "3 4" "%d %d" (fun a b -> string_of_int (a + b)));
  t "module alias" (fun () ->
      let module S = Scanf in
      let module B = S.Scanning in
      S.bscanf (B.from_string "9") "%d" string_of_int)

(* Scanf through the module machinery: a submodule opened on its
   own, the whole unit as a first-class module, and an include,
   which has to keep Scan_failure the same exception rather than a
   copy of it. *)
module type SCAN = sig
  val sscanf :
    string -> ('a, Scanf.Scanning.in_channel, 'b, 'c, 'a -> 'd, 'd) format6 -> 'c
end

let () =
  t "open Scanning" (fun () ->
      let open Scanf.Scanning in
      let ib = from_string "5 6" in
      string_of_int (Scanf.bscanf ib "%d %d" ( + )));
  t "first-class Scanf" (fun () ->
      let m = (module Scanf : SCAN) in
      let module M = (val m) in
      M.sscanf "8 x" "%d %s" (fun n s -> string_of_int n ^ s));
  t "include Scanf" (fun () ->
      let module I = struct include Scanf end in
      I.sscanf "9" "%d" string_of_int
      ^ " "
      ^ (try I.sscanf "x" "%d" string_of_int
         with Scanf.Scan_failure m -> "same exn: " ^ m));
  t "Scanning alias" (fun () ->
      let module A = Scanf.Scanning in
      Scanf.bscanf (A.from_string "11") "%d" string_of_int)
