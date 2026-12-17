type t = A | B of int | C | D of int * int
let eq x y = x = y
let cmp x y = compare x y
let p n = print_int n; print_newline ()
let b v = p (if v then 1 else 0)
let () =
  p (compare None (Some 0)); p (compare [] [1]);
  p (compare A C); p (compare C (B 0)); p (compare (B 100) (D (0, 0)));
  p (compare (D (1, 2)) (D (1, 3))); p (compare [1;2] [1;2;0]);
  p (compare [1;3] [1;2;9]); p (compare (1,(2,3)) (1,(2,4)));
  b ((1,2) = (1,2)); b ([[1];[2]] = [[1];[2]]); b (Some 1 < Some 2);
  b (None <> Some 0); b ([1;2] <= [1;2]); b (D (1,2) > D (1,1));
  (* physical equality is identity, structural is not *)
  let x = (1, 2) in b (x == x); b ((1,2) == (1,2)); b (x != (1,2));
  b (1 == 1); b ([] == []); b (None == None);
  (* polymorphic functions go through the runtime compare *)
  b (eq [1;2;3] [1;2;3]); b (eq 5 5); b (eq true false);
  p (cmp (Some [1]) (Some [2])); p (cmp 3 9);
  p (match min [2] [1;9] with h :: _ -> h | [] -> 0);
  p (match max (B 1) (D (0,0)) with D _ -> 1 | _ -> 0);
  b ([1;2;3;4;5;6;7;8] = [1;2;3;4;5;6;7;8])
