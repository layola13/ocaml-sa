(* Finalisers under pressure, with resurrection into a bounded
   keep-list. Every block that dies has to be finalised exactly
   once, the resurrected ones have to still hold their content, and
   the finalisers themselves allocate, which is what makes running
   them at a safe point rather than inside the sweep matter. *)
let () =
  let count = ref 0 in
  let checksum = ref 0 in
  let kept = ref [] in
  let make n =
    for i = 1 to n do
      let v = Array.init 20 (fun j -> i + j) in
      Gc.finalise
        (fun a ->
          incr count;
          checksum := !checksum + a.(19);
          ignore (String.make 100 'f');
          if a.(0) mod 500 = 0 then kept := a :: !kept)
        v;
      ignore (List.init 30 (fun j -> String.make 30 (Char.chr (97 + j mod 26))))
    done
  in
  make 4000;
  Gc.full_major ();
  Printf.printf "finalised %d %d kept %d\n" !count !checksum (List.length !kept);
  Printf.printf "kept content %s\n"
    (String.concat "," (List.map (fun a -> string_of_int a.(0)) (List.sort compare !kept)));
  make 4000;
  Gc.full_major ();
  Printf.printf "again %d %d\n" !count !checksum;
  (* Alarms fire through automatic collections too. *)
  let alarms = ref 0 in
  let al = Gc.create_alarm (fun () -> incr alarms) in
  let churn () =
    for i = 1 to 20000 do ignore (Array.init 40 (fun j -> i + j)) done
  in
  churn ();
  Gc.full_major ();
  Gc.delete_alarm al;
  Printf.printf "alarms fired %b\n" (!alarms > 0)
