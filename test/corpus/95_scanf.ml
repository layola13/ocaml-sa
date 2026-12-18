(* Scanf conversions, through sscanf. The scanner is the official
   scanf.ml compiled by ocaml-sa itself, so most of what this file
   locks is that our closures, buffers and exception channel carry
   it faithfully; the places where our own code could disagree with
   stock are underneath, in the number parsers. That is why the
   ranges get so much room here: %Lx has to accept the full 64 bits
   and wrap, plain %Ld has to stop at the signed edge, and the
   Scan_failure that reports an overflow still ends in
   "Int64.of_string", because stock's does.

   Every case prints its answer or the exception it raised, message
   included. The three-way split is the point of several of them:
   Scan_failure for input that provably does not match, End_of_file
   for input that simply ran out, and Invalid_argument for a format
   the scanner refuses before it reads anything much. *)

let t label f =
  Printf.printf "%-26s = %s\n" label
    (try f ()
     with Failure m -> "Failure " ^ m
     | Scanf.Scan_failure m -> "Scan_failure " ^ m
     | End_of_file -> "End_of_file"
     | Invalid_argument m -> "Invalid_argument " ^ m)

let ss = Scanf.sscanf
let pair f a b = Printf.sprintf f a b

let () =
  (* Plain integers: signs, underscores, and the fact that trailing
     junk is not the scanner's problem unless the format says so. *)
  t "%d" (fun () -> ss "42" "%d" string_of_int);
  t "%d +42 -0" (fun () -> ss "+42 -0" "%d %d" (pair "%d %d"));
  t "%d underscores" (fun () -> ss "1_000_000" "%d" string_of_int);
  t "%d trailing junk" (fun () -> ss "42junk" "%d" string_of_int);
  t "%d max min" (fun () ->
      ss "4611686018427387903 -4611686018427387904" "%d %d" (pair "%d %d"));
  t "%d max+1" (fun () -> ss "4611686018427387904" "%d" string_of_int);
  t "%i 0x2a" (fun () -> ss "0x2a" "%i" string_of_int);
  t "%i 0X2A" (fun () -> ss "0X2A" "%i" string_of_int);
  t "%i 0o17 0b101" (fun () -> ss "0o17 0b101" "%i %i" (pair "%d %d"));
  (* Uppercase 0O is not an octal prefix to the scanner, whatever
     int_of_string thinks of it; the token stops at the O. *)
  t "%i 0O17" (fun () -> ss "0O17" "%i" string_of_int);
  t "%i -0x10 010" (fun () -> ss "-0x10 010" "%i %i" (pair "%d %d"));
  t "%u big" (fun () -> ss "4611686018427387904" "%u" string_of_int);
  t "%u -1" (fun () -> ss "-1" "%u" string_of_int);
  t "%x FF %X ff" (fun () -> ss "FF ff" "%x %X" (pair "%d %d"));
  t "%x full width" (fun () -> ss "7fffffffffffffff" "%x" string_of_int);
  t "%x past width" (fun () -> ss "8000000000000000" "%x" string_of_int);
  t "%o 777" (fun () -> ss "777" "%o" string_of_int);
  (* Widths count characters of the token, sign included, and the
     rest of the digits stay in the buffer for the next conversion.
     Precision on an integer is accepted and does nothing much. *)
  t "%3d%d" (fun () -> ss "12345" "%3d%d" (pair "%d %d"));
  t "%3d signed" (fun () -> ss "-12345" "%3d" string_of_int);
  t "%4i hex" (fun () -> ss "0xabcdef" "%4i" string_of_int);
  t "%.3d" (fun () -> ss "12345" "%.3d" string_of_int);
  t "%0d" (fun () -> ss "42" "%0d" string_of_int)

let () =
  (* The sized integers are our parsers, so their edges are the
     evidence that matters most in this file. *)
  t "%Ld min" (fun () -> ss "-9223372036854775808" "%Ld" Int64.to_string);
  t "%Ld max+1" (fun () -> ss "9223372036854775808" "%Ld" Int64.to_string);
  t "%Lx ffffffffffffffff" (fun () ->
      ss "ffffffffffffffff" "%Lx" Int64.to_string);
  t "%Lx past width" (fun () -> ss "10000000000000000" "%Lx" Int64.to_string);
  t "%Lu max" (fun () -> ss "18446744073709551615" "%Lu" Int64.to_string);
  t "%Lu max+1" (fun () -> ss "18446744073709551616" "%Lu" Int64.to_string);
  t "%Lo %Li" (fun () ->
      ss "777 0x2a" "%Lo %Li"
        (fun a b -> Int64.to_string a ^ " " ^ Int64.to_string b));
  t "%ld min" (fun () -> ss "-2147483648" "%ld" Int32.to_string);
  t "%ld max+1" (fun () -> ss "2147483648" "%ld" Int32.to_string);
  t "%lx ffffffff" (fun () -> ss "ffffffff" "%lx" Int32.to_string);
  t "%lx past width" (fun () -> ss "100000000" "%lx" Int32.to_string);
  t "%lu max" (fun () -> ss "4294967295" "%lu" Int32.to_string);
  t "%nd %ni" (fun () ->
      ss "-42 0x10" "%nd %ni"
        (fun a b -> Nativeint.to_string a ^ " " ^ Nativeint.to_string b));
  t "%nx full width" (fun () ->
      ss "ffffffffffffffff" "%nx" Nativeint.to_string);
  t "mixed widths" (fun () ->
      ss "1 2 3 4" "%d %ld %Ld %nd"
        (fun a b c d ->
          Printf.sprintf "%d %ld %Ld %nd" a b c d))

let () =
  (* Floats go through the exact parser Printf brought in, so the
     bits are what gets printed for the interesting ones. The
     scanner's own token rules show up around them: %F wants OCaml's
     lexical shape, %h wants hexadecimal, and neither %f nor %F will
     take inf or nan, because the token scanner never gets that far. *)
  t "%f 1" (fun () -> ss "1" "%f" string_of_float);
  t "%f 1. .5" (fun () ->
      ss "1. .5" "%f %f"
        (fun a b -> string_of_float a ^ " " ^ string_of_float b));
  t "%f 1e3 1E+3" (fun () ->
      ss "1e3 1E+3" "%f %f"
        (fun a b -> string_of_float a ^ " " ^ string_of_float b));
  t "%f 0.1 bits" (fun () ->
      ss "0.1" "%f" (fun x -> Printf.sprintf "%.17g %h" x x));
  t "%f tie bits" (fun () ->
      ss "0.500000000000000055511151231257827021181583404541015625" "%f"
        (fun x -> Int64.to_string (Int64.bits_of_float x)));
  t "%f subnormal" (fun () ->
      ss "4.9406564584124654e-324" "%f"
        (fun x -> Int64.to_string (Int64.bits_of_float x)));
  t "%f -0.0" (fun () -> ss "-0.0" "%f" (fun x -> Printf.sprintf "%h" x));
  t "%f 1e999" (fun () -> ss "1e999" "%f" string_of_float);
  t "%f underscores" (fun () -> ss "1_000.5" "%f" string_of_float);
  t "%e %g %E %G" (fun () ->
      ss "1.5e-3 1.5e-3 2.5 2.5" "%e %g %E %G"
        (fun a b c d ->
          String.concat " " (List.map string_of_float [ a; b; c; d ])));
  t "%F 1." (fun () -> ss "1." "%F" string_of_float);
  t "%F 1" (fun () -> ss "1" "%F" string_of_float);
  t "%F 0x1.8p1" (fun () -> ss "0x1.8p1" "%F" string_of_float);
  t "%h 0x1.8p1" (fun () -> ss "0x1.8p1" "%h" string_of_float);
  t "%H 0X1.8P1" (fun () -> ss "0X1.8P1" "%H" string_of_float);
  t "%h decimal" (fun () -> ss "1.8" "%h" string_of_float);
  t "%f inf" (fun () -> ss "inf" "%f" string_of_float);
  t "%F nan" (fun () -> ss "nan" "%F" string_of_float);
  t "%4f" (fun () -> ss "123.456" "%4f" string_of_float);
  t "%.2f" (fun () -> ss "123.456789" "%.2f" string_of_float);
  t "%.0f" (fun () -> ss "1.75" "%.0f" string_of_float);
  t "%f 1e" (fun () -> ss "1e" "%f" string_of_float);
  t "%f 1e+" (fun () -> ss "1e+" "%f" string_of_float);
  t "%f .e3" (fun () -> ss ".e3" "%f" string_of_float)

let () =
  (* Strings, characters and booleans. %s never raises End_of_file --
     an empty token is an answer -- while %c and %d do, and that
     asymmetry is documented stock behaviour worth locking. *)
  t "%s %s" (fun () -> ss "hi there" "%s %s" (pair "%s|%s"));
  t "%s leading ws" (fun () -> ss "  hi there" "%s %s" (pair "[%s]|%s"));
  t "%s empty" (fun () -> ss "" "%s" (fun s -> "[" ^ s ^ "]"));
  t "%3s%s" (fun () -> ss "abcdef" "%3s%s" (pair "%s|%s"));
  t "%0s%s" (fun () -> ss "abc" "%0s%s" (pair "[%s]%s"));
  t "%s@," (fun () -> ss "a,b" "%s@,%s" (pair "%s|%s"));
  t "%s@; absent" (fun () -> ss "abc" "%s@;" (fun s -> s));
  t "%s@tab" (fun () -> ss "abc\tdef" "%s@\t%s" (pair "%s|%s"));
  t "%s@%%" (fun () -> ss "a%b" "%s@%%%s" (pair "%s|%s"));
  t "%s@%@" (fun () -> ss "a@b" "%s@%@%s" (pair "%s|%s"));
  t "%S" (fun () -> ss "\"a\\n\\x41\\065b\"" "%S" String.escaped);
  t "%S escapes" (fun () ->
      ss "\"\\065\\x42\\n\\t\\\\\\\"\"" "%S" String.escaped);
  t "%S gap" (fun () -> ss "\"a\\\n   b\"" "%S" String.escaped);
  t "%S bad escape" (fun () -> ss "\"\\q\"" "%S" String.escaped);
  t "%S bad decimal" (fun () -> ss "\"\\999\"" "%S" String.escaped);
  t "%4S" (fun () -> ss "\"abcdef\"" "%4S" String.escaped);
  t "%c%c" (fun () -> ss "ab" "%c%c" (pair "%c%c"));
  t "%0c peek" (fun () ->
      ss "ab" "%0c%c%c" (fun a b c -> Printf.sprintf "%c%c%c" a b c));
  t "%c keeps space" (fun () -> ss " a" "%c%c" (pair "[%c][%c]"));
  t "%2c" (fun () -> ss "ab" "%2c" (String.make 1));
  t "%C" (fun () -> ss "'\\n'" "%C" (fun c -> string_of_int (Char.code c)));
  t "%C decimal" (fun () -> ss "'\\065'" "%C" (String.make 1));
  t "%C bad" (fun () -> ss "'ab'" "%C" (String.make 1));
  t "%B true false" (fun () ->
      ss "true false" "%B %B" (pair "%b %b"));
  t "%b true" (fun () -> ss "true" "%b" string_of_bool);
  t "%B falsex" (fun () -> ss "falsex" "%B%c" (pair "%b %c"));
  t "%B junk" (fun () -> ss "junk" "%B" string_of_bool);
  t "%B tru" (fun () -> ss "tru" "%B" string_of_bool);
  t "%B trux" (fun () -> ss "trux" "%B" string_of_bool);
  t "%2B" (fun () -> ss "true" "%2B" string_of_bool)

let () =
  (* Character ranges. The set itself is a bitmap the type checker
     built, so what could go wrong here is our constructor tree
     carrying it, brackets and dashes in awkward places included. *)
  t "%[0-9]%[a-z]" (fun () -> ss "123abc" "%[0-9]%[a-z]" (pair "%s|%s"));
  t "%[^,]" (fun () -> ss "abc,def" "%[^,],%s" (pair "%s|%s"));
  t "%[0-9] empty" (fun () -> ss "abc" "%[0-9]%s" (pair "[%s]%s"));
  t "%[]]" (fun () -> ss "]x" "%[]]%s" (pair "%s|%s"));
  t "%[^]]" (fun () -> ss "ab]c" "%[^]]" (fun s -> s));
  t "%[a-]" (fun () -> ss "a-b" "%[a-]%s" (pair "%s|%s"));
  t "%[-a]" (fun () -> ss "-ab" "%[-a]%s" (pair "%s|%s"));
  t "%[a^]" (fun () -> ss "^a^" "%[a^]" (fun s -> s));
  t "%3[a-z]" (fun () -> ss "abcdef" "%3[a-z]%s" (pair "%s|%s"));
  t "%0[a-z]" (fun () -> ss "abc" "%0[a-z]%s" (pair "[%s]%s"));
  t "%3[all bytes]" (fun () ->
      ss "a b\tc" "%3[\000-\255]%s"
        (fun a b -> String.escaped a ^ "|" ^ String.escaped b));
  t "%[%%%@]" (fun () -> ss "%@x" "%[%%%@]%s" (pair "%s|%s"));
  t "%[a-z]@;" (fun () -> ss "abc;def" "%[a-z]@;%s" (pair "%s|%s"));
  t "%[a-z]@; absent" (fun () -> ss "abc" "%[a-z]@;" (fun s -> s));
  t "%[a-z]@; wrong" (fun () -> ss "abc,def" "%[a-z]@;" (fun s -> s));
  t "range hex" (fun () -> ss "deadBEEFzz" "%[0-9a-fA-F]" (fun s -> s))

let () =
  (* Suppression, counters, and the literal rules: a space in the
     format eats any amount of whitespace including none, a newline
     accepts CRLF, and %! is the only thing that insists the input
     really ended. *)
  t "%_d %d %_d" (fun () -> ss "1 2 3" "%_d %d %_d" string_of_int);
  t "%_s = %d" (fun () -> ss "x = 1" "%_s = %d" string_of_int);
  t "%_[0-9]%s" (fun () -> ss "123abc" "%_[0-9]%s" (fun s -> s));
  t "%_f %_B %_c" (fun () -> ss "1.5 true x7" "%_f %_B %_c%d" string_of_int);
  t "%_Ld %_S %_C" (fun () ->
      ss "9 \"s\" 'c' 8" "%_Ld %_S %_C %d" string_of_int);
  t "%n" (fun () ->
      ss "abc 42" "%s %n%d%n"
        (fun s a n b -> Printf.sprintf "%s %d %d %d" s a n b));
  t "%l %N %L" (fun () ->
      ss "a\nb\nc 1" "%s %s %l %N %L"
        (fun a b l n l2 -> Printf.sprintf "%s %s lines=%d tokens=%d %d" a b l n l2));
  t "%! ok" (fun () -> ss "42" "%d%!" string_of_int);
  t "%! junk" (fun () -> ss "42x" "%d%!" string_of_int);
  t "%s%! trailing ws" (fun () -> ss "abc " "%s%!" (fun s -> s));
  t "%% %@" (fun () -> ss "50% @x" "%d%% %@%c" (pair "%d %c"));
  t "%," (fun () -> ss "12" "%1d%,%d" (pair "%d %d"));
  t "space none" (fun () -> ss "Price=1$" "Price = %d $" string_of_int);
  t "space lots" (fun () ->
      ss "Price \t\n = \r\n 1    $" "Price = %d $" string_of_int);
  t "trailing space" (fun () -> ss "42   " "%d " string_of_int);
  t "newline crlf" (fun () -> ss "a\r\nb" "%c\n%c" (pair "%c%c"));
  t "newline mismatch" (fun () -> ss "a b" "%c\n%c" (pair "%c%c"));
  t "@{ @} literals" (fun () -> ss "@{x@}42" "@{x@}%d" string_of_int);
  t "@[ @] literals" (fun () -> ss "@[42@]" "@[%d@]" string_of_int);
  t "%c after %d" (fun () -> ss "42x" "%d%c" (pair "%d%c"))

let () =
  (* The failure shapes, side by side. Provably wrong input is a
     Scan_failure carrying the character number, input that ran out
     is End_of_file with no message at all, and a token cut short in
     the middle is a Scan_failure again -- the distinction scanf.ml's
     own comments call subliminal, which is exactly why it gets
     locked here rather than described. *)
  t "literal mismatch" (fun () -> ss "ax1" "a=%d" string_of_int);
  t "%d on x" (fun () -> ss "x" "%d" string_of_int);
  t "%d on -x" (fun () -> ss "-x" "%d" string_of_int);
  t "%i 0xZ" (fun () -> ss "0xZ" "%i" string_of_int);
  t "%i 0b2" (fun () -> ss "0b2" "%i" string_of_int);
  t "eof literal" (fun () -> ss "a" "a=%d" string_of_int);
  t "eof %d" (fun () -> ss "" "%d" string_of_int);
  t "eof %d after ws" (fun () -> ss "   " " %d" string_of_int);
  t "eof %c" (fun () -> ss "" "%c" (String.make 1));
  t "eof %f" (fun () -> ss "" "%f" string_of_float);
  t "eof %d on -" (fun () -> ss "-" "%d" string_of_int);
  t "eof %i on 0x" (fun () -> ss "0x" "%i" string_of_int);
  t "eof %s is fine" (fun () -> ss "" "%s%!" (fun s -> "[" ^ s ^ "]"));
  t "eof mid %S" (fun () -> ss "\"abc" "%S" (fun s -> s));
  t "eof mid %C" (fun () -> ss "'a" "%C" (String.make 1));
  (* Formats the scanner refuses. These type-check, because the
     format language is Printf's too, and the refusal names the whole
     format string it was found in. *)
  t "%a" (fun () -> ss "x" "%a" (fun _ _ -> "no"));
  t "%t" (fun () -> ss "x" "%t" (fun _ -> "no"));
  t "%a in context" (fun () -> ss "pre x" "pre %a post" (fun _ _ -> "no"));
  t "%*d" (fun () -> ss "1" "%*d" (fun _ n -> string_of_int n));
  t "%-3d" (fun () -> ss "1" "%-3d" string_of_int);
  t "%.*f" (fun () -> ss "1.5" "%.*f" (fun _ x -> string_of_float x));
  (* The receiver runs after the scan, outside the scanner's handler,
     so its exceptions are its own. *)
  t "receiver raises" (fun () -> ss "42" "%d" (fun _ -> failwith "receiver"));
  t "raise Scan_failure" (fun () -> raise (Scanf.Scan_failure "by hand"));
  t "Scan_failure identity" (fun () ->
      string_of_bool
        (try ignore (ss "x" "%d" (fun n -> n)); false
         with Scanf.Scan_failure _ -> true))
