(* Printexc over the vendored official source, and Atomic and Fun
   beside it because Printexc is what they were waiting for. The
   corpus referee is script mode, where a user exception's stored
   name has no unit prefix and a compiled program's does, so user
   exceptions go through registered printers here and the uncaught
   harness, whose referee is ocamlc, carries the real names.
   Backtraces print only the shapes stock and ocaml-sa agree on: no
   recording, an empty raw trace, slots None. The deviations --
   record_backtrace true still records nothing, get_callstack is
   empty -- live in test/printexc_notty/deviations.ml, pinned as
   ours rather than smuggled into a differential case. *)
exception Mine of int * string
exception Plain

(* Only the negative builtin numbers print as numbers. The
   nonnegative ones come from link order -- Sys.Break is 1 compiled
   and 2 in script mode, Lazy.Undefined 2 and 3 -- so printing them
   would pin an accident of the referee, not a contract. *)
let show label e =
  let id = Printexc.exn_slot_id e in
  Printf.printf "%s [%s] id=%s name=%s\n" label (Printexc.to_string e)
    (if id < 0 then string_of_int id else "nonneg")
    (Printexc.exn_slot_name e)

let () =
  List.iter
    (fun (l, e) -> show l e)
    [ ("notfound", Not_found); ("failure", Failure "a\nb\000c\"d");
      ("invalid", Invalid_argument "i"); ("eof", End_of_file);
      ("div0", Division_by_zero); ("syserr", Sys_error "se");
      ("oom", Out_of_memory); ("stack", Stack_overflow);
      ("exit", Exit); ("break", Sys.Break); ("lazy", Lazy.Undefined);
      ("queue", Queue.Empty); ("stackempty", Stack.Empty);
      ("argbad", Arg.Bad "x");
      ("matchfail", Match_failure ("f.ml", 3, 5));
      ("assertfail", Assert_failure ("f.ml", 3, 5));
      ("recmod", Undefined_recursive_module ("f.ml", 3, 5)) ];
  (* User identifiers: stock assigns them by link order, so the
     numbers move with the linked set and only uniqueness is a
     contract. Two constructors, a builtin and Finally_raised all
     have to differ, and the same constructor keeps its number. *)
  let ids =
    [ Printexc.exn_slot_id (Mine (1, "a")); Printexc.exn_slot_id Plain;
      Printexc.exn_slot_id Lazy.Undefined;
      Printexc.exn_slot_id (Fun.Finally_raised Not_found);
      Printexc.exn_slot_id Exit; Printexc.exn_slot_id Sys.Break ]
  in
  let uniq = List.sort_uniq compare ids in
  Printf.printf "ids unique %b stable %b nonnegative %b\n"
    (List.length uniq = List.length ids)
    (Printexc.exn_slot_id (Mine (2, "b")) = List.hd ids)
    (List.for_all (fun n -> n >= 0) ids);
  Printf.printf "finally [%s] default [%s]\n"
    (Printexc.to_string (Fun.Finally_raised (Failure "fin")))
    (Printexc.to_string_default (Fun.Finally_raised (Failure "fin")));
  (* Printers: newest first, a raising printer is skipped, and
     to_string_default ignores the registry. *)
  Printexc.register_printer (function
    | Mine (n, s) -> Some (Printf.sprintf "Mine!%d:%s" n s)
    | _ -> None);
  Printexc.register_printer (fun _ -> failwith "printer boom");
  Printexc.register_printer (function Plain -> Some "Plain!" | _ -> None);
  Printf.printf "printers [%s] [%s] [%s] use=%s\n"
    (Printexc.to_string Plain)
    (Printexc.to_string (Mine (7, "s")))
    (Printexc.to_string Not_found)
    (match Printexc.use_printers Not_found with
     | None -> "None"
     | Some _ -> "Some");
  (* protect through the vendored Fun: normal, work raises, finally
     raises over both. *)
  let log = ref [] in
  let note s = log := s :: !log in
  let r1 = Fun.protect ~finally:(fun () -> note "fin1") (fun () -> 41) in
  let r2 =
    try
      Fun.protect ~finally:(fun () -> note "fin2") (fun () -> failwith "work")
    with Failure s -> "caught " ^ s
  in
  let r3 =
    try
      Fun.protect
        ~finally:(fun () -> failwith "fin3")
        (fun () -> failwith "work3")
    with e -> Printexc.to_string e
  in
  Printf.printf "protect %d [%s] [%s] log=%s id=%d const=%d flip=%d neg=%b\n"
    r1 r2 r3 (String.concat "," (List.rev !log)) (Fun.id 3)
    (Fun.const 4 "x") (Fun.flip ( - ) 1 10) (Fun.negate (fun x -> x > 0) 5);
  (* Atomic is 4.14.1's sequential cell, vendored whole. *)
  let a = Atomic.make 1 in
  Atomic.set a 2;
  Printf.printf "atomic get=%d cas=%b cas2=%b exch=%d faa=%d now=%d\n"
    (Atomic.get a)
    (Atomic.compare_and_set a 1 5)
    (Atomic.compare_and_set a 2 5)
    (Atomic.exchange a 9) (Atomic.fetch_and_add a 2) (Atomic.get a);
  Atomic.incr a;
  Atomic.decr a;
  Atomic.decr a;
  Printf.printf "atomic after incr/decr %d\n" (Atomic.get a);
  (* No backtrace is recorded, and these are the answers stock gives
     a program that never turned recording on. *)
  let bt = try failwith "x" with _ -> Printexc.get_raw_backtrace () in
  Printf.printf
    "bt status=%b len=%d entries=%d slots=%s str=[%s] get=[%s] cs0=%d\n"
    (Printexc.backtrace_status ())
    (Printexc.raw_backtrace_length bt)
    (Array.length (Printexc.raw_backtrace_entries bt))
    (match Printexc.backtrace_slots bt with
     | None -> "None"
     | Some a -> "Some " ^ string_of_int (Array.length a))
    (Printexc.raw_backtrace_to_string bt)
    (Printexc.get_backtrace ())
    (Printexc.raw_backtrace_length (Printexc.get_callstack 0));
  Printf.printf "slot oob: %s\n"
    (try
       ignore (Printexc.get_raw_backtrace_slot bt 0);
       "no exception"
     with e -> Printexc.to_string e);
  Printf.printf "raise_with_backtrace: %s\n"
    (try Printexc.raise_with_backtrace (Mine (9, "r")) bt
     with e -> Printexc.to_string e);
  print_string "print_backtrace:[" ;
  Printexc.print_backtrace stdout;
  print_endline "]";
  Printf.printf "print ok %d\n" (Printexc.print (fun x -> x + 1) 1)
