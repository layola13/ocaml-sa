(* Exact-arity calls to vendored values that are one external in the
   official source lower straight to the primitive, with the length,
   range and word helpers inlined. What must not move: argument
   evaluation order (right to left), the Invalid_argument a bad
   index raises and its message, float-array boxing through a
   polymorphic alias, partial application staying a closure, and a
   user's own Array module staying the user's. *)
let order = ref []
let mark n v = order := n :: !order; v

module Shadow = struct
  module Array = struct
    let get a i = a + i
    let length _ = 4242
  end
  let probe () = Array.get 100 23 + Array.length [| 1 |]
end

let () =
  let a = [| 10; 20; 30 |] in
  let fa = [| 1.5; 2.5 |] in
  let poly : 'a. 'a array -> int -> 'a = fun arr i -> arr.(i) in
  let s = "abc" and b = Bytes.of_string "xyz" in
  let x = Array.get (mark 1 a) (mark 2 1) in
  let y = a.(mark 3 2) in
  Array.set (mark 4 a) (mark 5 0) (mark 6 99);
  let f = fa.(1) in
  fa.(0) <- 9.5;
  let c = s.[1] and d = Bytes.get b 2 in
  Bytes.set b 0 'Q';
  let partial = Array.get a in
  let len = Array.length a + String.length s + Bytes.length b in
  let made = Array.make 3 7 in
  let cat = Array.concat [ [| 1 |]; [| 2; 3 |] ] in
  let oob = try ignore a.(5); "no" with Invalid_argument m -> m in
  let oob2 = try ignore s.[-1]; "no" with Invalid_argument m -> m in
  let oob3 = try Bytes.set b 9 'z'; "no" with Invalid_argument m -> m in
  let oob4 =
    try ignore (Array.get a max_int); "no" with Invalid_argument m -> m
  in
  Printf.printf
    "x=%d y=%d a0=%d f=%.1f fa0=%.1f pf=%.1f c=%c d=%c b=%s p=%d len=%d \
     made=%d cat=%d shadow=%d oob=%s|%s|%s|%s order=%s\n"
    x y a.(0) f fa.(0) (poly fa 0) c d (Bytes.to_string b) (partial 2) len
    made.(2) cat.(2) (Shadow.probe ()) oob oob2 oob3 oob4
    (String.concat "," (List.map string_of_int (List.rev !order)))
