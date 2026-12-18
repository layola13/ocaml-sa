let show label c =
  Printf.printf "%s %s:%d %.17g [%s]\n" label c.Parser.host c.Parser.port
    c.Parser.ratio (String.concat ";" c.Parser.tags)

let () =
  show "defaults" Parser.defaults;
  show "parsed"
    (Parser.parse "host=example.org port=8080 ratio=2.5 tags=prod,eu,fast");
  (try
     ignore (Parser.parse "host=x port=notaport ratio=1. tags=a");
     print_endline "accepted junk"
   with
   | Scanf.Scan_failure m -> print_endline ("Scan_failure across units: " ^ m)
   | End_of_file -> print_endline "End_of_file across units");
  try
    ignore (Parser.parse "host=x");
    print_endline "accepted short"
  with
  | Scanf.Scan_failure m -> print_endline ("Scan_failure: " ^ m)
  | End_of_file -> print_endline "End_of_file across units"
