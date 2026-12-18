(* Printexc: exceptions as readable text, with a printer of our own.
   No backtrace is recorded in ocaml-sa yet, and the last line says
   so plainly instead of printing frames nobody captured. *)

exception Bad_row of int * string

let () =
  Printexc.register_printer (function
    | Bad_row (n, s) -> Some (Printf.sprintf "row %d is not a number: %S" n s)
    | _ -> None)

let parse rows =
  List.mapi
    (fun i s ->
      match int_of_string_opt s with
      | Some n -> n
      | None -> raise (Bad_row (i + 1, s)))
    rows

let () =
  (try ignore (parse [ "10"; "20"; "thirty"; "40" ])
   with e -> Printf.printf "stopped: %s\n" (Printexc.to_string e));
  Printf.printf "builtin: %s\n" (Printexc.to_string (Failure "a\nb"));
  Printf.printf "slot: %s %d\n"
    (Printexc.exn_slot_name Queue.Empty)
    (Printexc.exn_slot_id Not_found);
  Printf.printf "backtrace recorded: %b\n" (Printexc.backtrace_status ())
