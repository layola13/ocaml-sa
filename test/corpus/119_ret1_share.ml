(* The shared return-1 exit: raise sites, bounce sites and the
   shadow-prologue check all leave through the one block at the
   end of the function. Every path below spells one of those
   exits and the handler that has to meet it. *)
exception Boom of int

let rec bounce_tail n acc =
  if n = 0 then acc else bounce_tail (n - 1) (acc + n)

let raise_in_tail n =
  let rec go n = if n = 0 then raise (Boom 7) else go (n - 1) in
  go n

let classify = function
  | 0 -> raise Not_found
  | 1 -> raise (Invalid_argument "one")
  | 2 -> raise (Boom 2)
  | n -> n * 10

let rec deep n = if n = 0 then 0 else 1 + deep (n - 1)

let unit_tail b = if b then print_endline "unit-then"

let () =
  Printf.printf "bounce %d\n" (bounce_tail 100000 0);
  (try ignore (raise_in_tail 50) with Boom n -> Printf.printf "boom %d\n" n);
  List.iter
    (fun n ->
      try Printf.printf "classify %d\n" (classify n)
      with
      | Not_found -> print_endline "not-found"
      | Invalid_argument s -> Printf.printf "invalid %s\n" s
      | Boom n -> Printf.printf "boom-classify %d\n" n)
    [ 0; 1; 2; 3 ];
  Printf.printf "deep %d\n" (deep 10000);
  unit_tail true;
  unit_tail false;
  print_endline "done"
