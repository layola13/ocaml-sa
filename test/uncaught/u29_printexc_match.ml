(* With Printexc in the program a match failure prints as a file and
   line, not as Match_failure(...). *)
let () = ignore Printexc.to_string; ignore (match 1 with 2 -> 3 | _ when false -> 4)
