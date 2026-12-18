(* Compare and hash on cycles, only the cases that terminate.
   Stock has no cycle detection in compare_val: the total order
   answers 0 for the same word before it looks inside, the
   relational operators do not even do that, and two distinct cycles
   that never differ walk forever until the explicit stack gives up.
   None of that belongs in a gate, so what is locked here is the
   same-word shortcut, differences found at a finite depth, a cycle
   against a finite value, closures and NaN. Hashing is different:
   caml_hash stops after ten meaningful values and a hundred queued
   ones, so a cycle hashes exactly like its own unfolding and the
   printed numbers have to match stock word for word. *)
let rec ones = 1 :: ones
let rec ab = 1 :: ba and ba = 2 :: ab
let rec deep = 1 :: 1 :: 1 :: 2 :: deep
let rec nans = nan :: nans
let rec fns = (fun n -> n + 1) :: fns
let rec fns2 = (fun n -> n + 2) :: fns2

type node = { id : int; kids : node array; parent : node }
let rec root = { id = 1; kids = [| kid |]; parent = root }
and kid = { id = 2; kids = [||]; parent = root }

let () =
  Printf.printf "same %d %d %d\n" (compare ones ones) (compare root root)
    (compare fns fns);
  Printf.printf "diff %d %d %d %b %b %b\n" (compare ones ab)
    (compare ab ones) (compare ones deep) (ones < ab) (ab > ones)
    (ones <> ab);
  Printf.printf "finite %d %d %b %b\n" (compare ones [ 1; 1 ])
    (compare [ 1; 1 ] ones) (ones <> [ 1; 1; 1 ]) ([] < ones);
  Printf.printf "minmax %b %b\n" (min ones ab == ones) (max ones ab == ab);
  Printf.printf "nan same %d lt %b gt %b ne %b\n" (compare nans nans)
    (nans < 1.0 :: nans) (nans > 1.0 :: nans) (nans <> 1.0 :: nans);
  (match (try string_of_int (compare fns fns2)
          with Invalid_argument msg -> "invalid: " ^ msg) with
   | s -> print_endline ("closures " ^ s));
  Printf.printf "hash %d %d %d %d %d %d\n" (Hashtbl.hash ones)
    (Hashtbl.hash ab) (Hashtbl.hash ba) (Hashtbl.hash deep)
    (Hashtbl.hash root) (Hashtbl.hash nans);
  Printf.printf "seeded %d %d\n" (Hashtbl.seeded_hash 42 ones)
    (Hashtbl.seeded_hash 42 root);
  (* A cycle as a key works while the table only ever compares it
     against itself or against something that differs early. A
     second, distinct but equal cycle in the same bucket is the
     non-terminating case again, in stock as much as here. *)
  let tbl = Hashtbl.create 16 in
  Hashtbl.add tbl ones "ones";
  Hashtbl.add tbl ab "ab";
  Printf.printf "table %s %s %b\n" (Hashtbl.find tbl ones)
    (Hashtbl.find tbl ab) (Hashtbl.mem tbl deep)
