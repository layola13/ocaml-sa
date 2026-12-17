(* Vendored modules through the module system: alias, open, labels,
   include and first-class packaging all resolve to the same unit. *)
module L = List

module type LENGTH = sig
  val length : 'a list -> int
end

let pi n = print_int n; print_newline ()

let () =
  pi (L.length [ 1; 2; 3 ]);
  pi (ListLabels.length [ 1; 2 ]);
  pi (ListLabels.fold_left ~f:( + ) ~init:0 [ 1; 2; 3 ]);
  let open List in
  pi (length (map (fun x -> x + 1) [ 1; 2 ]));
  let module M = struct include Queue end in
  let q = M.create () in
  M.add 9 q;
  pi (M.take q);
  let module P =
    (val (module List : LENGTH) : LENGTH)
  in
  pi (P.length [ 1; 2; 3; 4 ]);
  let f = List.map in
  pi (List.length (f (fun x -> x) [ 1; 2; 3 ]));
  pi (List.length (List.map (fun x -> x) []))
