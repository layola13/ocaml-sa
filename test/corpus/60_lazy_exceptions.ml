(* Exceptions and blackholing. A failing computation runs once and
   the same exception value comes back on every later force, while
   force_val leaves the blackhole in place and answers Undefined
   instead. A computation that forces itself meets Undefined, and
   one that catches its own Undefined can still produce a value. *)
let p n = print_int n; print_string " "
let b x = p (if x then 1 else 0)
let s x = print_string x; print_string " "

let () =
  let n = ref 0 in
  let bad = lazy (incr n; raise (Failure "boom")) in
  let attempt () = try ignore (Lazy.force bad); "no" with Failure m -> m in
  s (attempt ()); p !n; b (Lazy.is_val bad);
  s (attempt ()); p !n;
  let e1 = try Lazy.force bad with e -> e in
  let e2 = try Lazy.force bad with e -> e in
  b (e1 == e2); b (e1 = e2); p !n;
  print_newline ()

(* A local exception keeps its identity through the memo, and a
   mapped suspension remembers the source's exception itself. *)
let () =
  let exception Local of int in
  let n = ref 0 in
  let bad = lazy (incr n; raise (Local 7)) in
  let m = Lazy.map (fun v -> v + 1) bad in
  (try ignore (Lazy.force m) with Local k -> p k);
  (try ignore (Lazy.force m) with Local k -> p k);
  (try ignore (Lazy.force bad) with Local k -> p k);
  p !n; b (Lazy.is_val bad); b (Lazy.is_val m);
  print_newline ()

let () =
  let n = ref 0 in
  let bad = lazy (incr n; raise (Failure "v")) in
  (try ignore (Lazy.force_val bad)
   with Failure m -> s ("F" ^ m) | Lazy.Undefined -> s "U");
  p !n;
  (try ignore (Lazy.force_val bad)
   with Failure m -> s ("F" ^ m) | Lazy.Undefined -> s "U");
  p !n;
  (try ignore (Lazy.force bad)
   with Failure m -> s ("F" ^ m) | Lazy.Undefined -> s "U");
  b (Lazy.is_val bad);
  let ok = lazy (20 + 22) in
  p (Lazy.force_val ok); p (Lazy.force ok);
  print_newline ()

(* Blackholes: direct, mutual, caught, and through a function. *)
let rec bl = lazy (Lazy.force bl + 1)
let rec m1 = lazy (Lazy.force m2 + 1) and m2 = lazy (Lazy.force m1 + 1)
let rec own = lazy (try Lazy.force own with Lazy.Undefined -> 99)

let () =
  (try p (Lazy.force bl) with Lazy.Undefined -> s "bl");
  (try p (Lazy.force bl) with Lazy.Undefined -> s "bl");
  b (Lazy.is_val bl);
  (try p (Lazy.force m1) with Lazy.Undefined -> s "m1");
  b (Lazy.is_val m1); b (Lazy.is_val m2);
  (try p (Lazy.force m2) with Lazy.Undefined -> s "m2");
  p (Lazy.force own); b (Lazy.is_val own); p (Lazy.force own);
  print_newline ()

let () =
  let rec local = lazy (Lazy.force local) in
  (try p (Lazy.force local) with Lazy.Undefined -> s "local");
  (* map_val raises now on a value and later on a suspension. *)
  (try ignore (Lazy.map_val (fun _ -> raise (Failure "now")) (Lazy.from_val 1))
   with Failure m -> s m);
  let z = Lazy.map_val (fun _ -> raise (Failure "later")) (lazy (1 + 1)) in
  s "deferred";
  (try ignore (Lazy.force z) with Failure m -> s m);
  (* Fun.protect around a force, and a handler that forces again. *)
  let cleaned = ref 0 in
  (try Fun.protect ~finally:(fun () -> incr cleaned)
         (fun () -> ignore (Lazy.force bl))
   with Lazy.Undefined -> s "protect");
  p !cleaned;
  print_newline ()
