(* The narrow literal-format Printf.sprintf: %s, %c, %B and the
   integer family with flags, width and precision, plus %% and
   formats with nothing to convert. This is the surface Filename's
   temp names stand on, so %06x gets asked properly. Zero under #
   and under a zero precision lives in 48, where ours follows C
   rather than OCaml. *)
let p s = print_endline ("[" ^ String.escaped s ^ "]")
let () =
  p (Printf.sprintf "no conversions");
  p (Printf.sprintf "");
  p (Printf.sprintf "100%%");
  p (Printf.sprintf "%s and %s" "left" "right");
  p (Printf.sprintf "%s" "");
  p (Printf.sprintf "%c%c%c" 'a' 'Z' '0');
  p (Printf.sprintf "%B %B" true false);
  p (Printf.sprintf "%d %d %d" 0 42 (-42));
  p (Printf.sprintf "%i" (-7));
  p (Printf.sprintf "%x %X %o" 255 255 64);
  p (Printf.sprintf "%06x" 0xabc);
  p (Printf.sprintf "%06x" 0);
  p (Printf.sprintf "%06x" 0xffffff);
  p (Printf.sprintf "%#x %#X %#o" 255 255 64);
  p (Printf.sprintf "%08d" 42);
  p (Printf.sprintf "%08d" (-42));
  p (Printf.sprintf "%-8d|" 42);
  p (Printf.sprintf "%8d|" 42);
  p (Printf.sprintf "%+d %+d" 42 (-42));
  p (Printf.sprintf "% d % d" 42 (-42));
  p (Printf.sprintf "%.5d" 42);
  p (Printf.sprintf "%.5d" (-42));
  p (Printf.sprintf "%8.5d|" 42);
  p (Printf.sprintf "%-8.5d|" 42);
  p (Printf.sprintf "%u" 42);
  p (Printf.sprintf "%u" (-1));
  p (Printf.sprintf "%x" (-1));
  p (Printf.sprintf "%d" max_int);
  p (Printf.sprintf "%d" min_int);
  p (Printf.sprintf "%x" max_int);
  p (Printf.sprintf "file %s is %d bytes (%04o), ok %B, %d%% done"
       "data" 4096 0o644 true 97);
  (* Into a file, since that is where formats usually end up. *)
  let oc = open_out "report" in
  for i = 0 to 9 do
    output_string oc (Printf.sprintf "%3d %08x %-6d|\n" i (i * 7919) (i - 5))
  done;
  close_out oc
