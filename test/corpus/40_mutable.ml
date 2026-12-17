exception Break
let () =
  (* ref is the Stdlib record too, not just ! and := *)
  let r = ref 1 in
  r.contents <- r.contents + 41;
  let { contents } = r in
  print_int contents; print_newline ();
  (* escaping refs: in arrays, returned, captured, compared *)
  let make_counter () = let c = ref 0 in (fun () -> incr c; !c), c in
  let (next, cell) = make_counter () in
  print_int (next () + next () * 10 + !cell * 100); print_newline ();
  print_int (compare (ref 1) (ref 2) + (if ref 3 = ref 3 then 10 else 0));
  print_newline ();
  let grid = Array.init 3 (fun i -> ref (i * 10)) in
  grid.(1) := 99;
  print_int (!(grid.(0)) + !(grid.(1)) + !(grid.(2))); print_newline ();
  let arr = ref [|1|] in
  arr := Array.append !arr [|2;3|];
  print_int (Array.length !arr + (!arr).(2)); print_newline ();
  (* closures capture the array itself *)
  let a = [|0|] in
  let bump = fun () -> a.(0) <- a.(0) + 1; a.(0) in
  print_int (bump () + bump () * 10 + a.(0) * 100); print_newline ();
  (* for: bounds once, capture per iteration, edges *)
  let calls = ref 0 in
  let bound () = incr calls; 3 in
  let sum = ref 0 in
  for i = 1 to bound () do sum := !sum + i done;
  print_int (!calls * 100 + !sum); print_newline ();
  let fs = Array.make 3 (fun () -> 0) in
  for i = 0 to 2 do fs.(i) <- (fun () -> i) done;
  print_int (fs.(0) () * 100 + fs.(1) () * 10 + fs.(2) ()); print_newline ();
  let edge = ref 0 in
  for i = min_int + 1 downto min_int do incr edge; ignore i done;
  print_int !edge; print_newline ();
  (* while and for under exceptions *)
  let n = ref 0 in
  (try while true do incr n; if !n = 7 then raise Break done with Break -> ());
  print_int !n; print_newline ();
  let seen = ref 0 in
  (try
     for i = 1 to 100 do
       for j = 1 to 100 do
         incr seen; if i = 3 && j = 4 then raise Break
       done
     done
   with Break -> ());
  print_int !seen; print_newline ();
  let c = ref 0 in
  while !c < 5 do
    (try incr c; if !c = 3 then raise Break with Break -> c := !c + 10)
  done;
  print_int !c; print_newline ()
