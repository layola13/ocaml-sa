exception E of string
let () =
  Printexc.register_printer (function E s -> Some ("custom:" ^ s) | _ -> None);
  raise (E "hi")
