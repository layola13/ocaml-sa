(* Scale-section edges the gate corpus would otherwise miss:
   labelled StringLabels.concat, NUL and high bytes through the
   literal fold, an alias of an alias, an aliased Sys.Break,
   Float.rem, a shadowed (^) that must not fold, and a cyclic
   array wide enough to chunk its fill and copy by loop. *)

let () =
  print_endline (StringLabels.concat ~sep:"-" ["a"; "b"; "c"]);
  print_endline (String.concat ("<" ^ ">") ["x"; "y"]);
  print_endline ("[" ^ String.concat "" [] ^ "]");
  print_endline (String.cat "a\000b" ("c" ^ "\255d"));
  let s = ref "v" in
  print_endline (String.concat "-" ["a"; !s; "b"]);
  let module S = Sys in
  (try raise S.Break with Sys.Break -> print_endline "break");
  let module I = Int32 in
  let module J = I in
  Printf.printf "%ld %ld\n" (J.add 40l 2l) J.max_int;
  Printf.printf "%f %f\n" (Float.rem 5.5 2.0) (Float.rem (-5.5) 2.0);
  let f x = "pre" ^ "-" ^ x in print_endline (f "post");
  print_endline (let (^) a b = b ^ a in "1" ^ "2")

let rec a = [|(fun () -> Array.length a); (fun () -> 1); (fun () -> 2); (fun () -> 3); (fun () -> 4); (fun () -> 5); (fun () -> 6); (fun () -> 7); (fun () -> 8); (fun () -> 9); (fun () -> 10); (fun () -> 11); (fun () -> 12); (fun () -> 13); (fun () -> 14); (fun () -> 15); (fun () -> 16); (fun () -> 17); (fun () -> 18); (fun () -> 19); (fun () -> 20); (fun () -> 21); (fun () -> 22); (fun () -> 23); (fun () -> 24); (fun () -> 25); (fun () -> 26); (fun () -> 27); (fun () -> 28); (fun () -> 29); (fun () -> 30); (fun () -> 31); (fun () -> 32); (fun () -> 33); (fun () -> 34); (fun () -> 35); (fun () -> 36); (fun () -> 37); (fun () -> 38); (fun () -> 39); (fun () -> Array.length a); (fun () -> 41); (fun () -> 42); (fun () -> 43); (fun () -> 44); (fun () -> 45); (fun () -> 46); (fun () -> 47); (fun () -> 48); (fun () -> 49); (fun () -> 50); (fun () -> 51); (fun () -> 52); (fun () -> 53); (fun () -> 54); (fun () -> 55); (fun () -> 56); (fun () -> 57); (fun () -> 58); (fun () -> 59); (fun () -> 60); (fun () -> 61); (fun () -> 62); (fun () -> 63); (fun () -> 64); (fun () -> 65); (fun () -> 66); (fun () -> 67); (fun () -> 68); (fun () -> 69); (fun () -> 70); (fun () -> 71); (fun () -> 72); (fun () -> 73); (fun () -> 74); (fun () -> 75); (fun () -> 76); (fun () -> 77); (fun () -> 78); (fun () -> 79); (fun () -> Array.length a); (fun () -> 81); (fun () -> 82); (fun () -> 83); (fun () -> 84); (fun () -> 85); (fun () -> 86); (fun () -> 87); (fun () -> 88); (fun () -> 89); (fun () -> 90); (fun () -> 91); (fun () -> 92); (fun () -> 93); (fun () -> 94); (fun () -> 95); (fun () -> 96); (fun () -> 97); (fun () -> 98); (fun () -> 99); (fun () -> 100); (fun () -> 101); (fun () -> 102); (fun () -> 103); (fun () -> 104); (fun () -> 105); (fun () -> 106); (fun () -> 107); (fun () -> 108); (fun () -> 109); (fun () -> 110); (fun () -> 111); (fun () -> 112); (fun () -> 113); (fun () -> 114); (fun () -> 115); (fun () -> 116); (fun () -> 117); (fun () -> 118); (fun () -> 119); (fun () -> Array.length a); (fun () -> 121); (fun () -> 122); (fun () -> 123); (fun () -> 124); (fun () -> 125); (fun () -> 126); (fun () -> 127); (fun () -> 128); (fun () -> 129); (fun () -> 130); (fun () -> 131); (fun () -> 132); (fun () -> 133); (fun () -> 134); (fun () -> 135); (fun () -> 136); (fun () -> 137); (fun () -> 138); (fun () -> 139); (fun () -> 140); (fun () -> 141); (fun () -> 142); (fun () -> 143); (fun () -> 144); (fun () -> 145); (fun () -> 146); (fun () -> 147); (fun () -> 148); (fun () -> 149); (fun () -> 150); (fun () -> 151); (fun () -> 152); (fun () -> 153); (fun () -> 154); (fun () -> 155); (fun () -> 156); (fun () -> 157); (fun () -> 158); (fun () -> 159)|]
let () = Printf.printf "%d %d %d\n" (a.(0) ()) (a.(80) ()) (a.(159) ())
