(* Comparing lazy values never forces anything, and the order is
   the block order underneath. A forward is transparent, chains
   included, so a forced lazy compares as its value. A suspension is
   its tag-246 block: after immediates and lists, before strings and
   floats, and two suspensions meet the closures inside and refuse
   with the stock message. Every line here was probed first. *)
let p n = print_int n; print_string " "
let b x = p (if x then 1 else 0)
let hide x = x

let c name a b_ =
  print_string name; print_string "=";
  (try p (compare a b_)
   with Invalid_argument m -> print_string ("X:" ^ m ^ " "))

let n = ref 0
let mk v = lazy (incr n; v)

let () =
  let a = mk 1 in
  c "unforced/imm" a (Lazy.from_val 100);
  c "imm/unforced" (Lazy.from_val 100) a;
  c "same" a a;
  c "two" a (mk 1);
  p !n;
  (try b (a = a) with Invalid_argument _ -> print_string "eqX ");
  (try b (a < a) with Invalid_argument _ -> print_string "ltX ");
  (try b (a <> a) with Invalid_argument _ -> print_string "neX ");
  p !n;
  print_newline ()

let () =
  let l = mk [1] in
  c "unforced/list" l (Lazy.from_val [0]);
  c "list/unforced" (Lazy.from_val [0]) l;
  let f = lazy (hide [1]) in
  ignore (Lazy.force f);
  c "forward/direct" f (Lazy.from_val [1]);
  c "forward/smaller" f (Lazy.from_val [0]);
  c "forward/unforced" f l;
  c "in-list" [mk 1] [Lazy.from_val 1];
  c "in-tuple" (0, mk 1) (0, Lazy.from_val 1);
  c "in-array-same" [| l |] [| l |];
  p !n;
  print_newline ()

let () =
  let ff = mk 1.5 in
  c "unforced/float" ff (Lazy.from_val 1.5);
  c "float/unforced" (Lazy.from_val 1.5) ff;
  let st = mk "a" in
  c "unforced/string" st (Lazy.from_val "b");
  c "string/unforced" (Lazy.from_val "a") st;
  (* NaN keeps both of its semantics under a forward. *)
  let fn = lazy (hide nan) in
  ignore (Lazy.force fn);
  c "nan/nan" fn fn;
  b (fn = fn); b (fn < fn); b (fn <= fn); b (fn <> fn);
  c "nan/one" fn (Lazy.from_val 1.0);
  c "nan/neginf" fn (Lazy.from_val neg_infinity);
  p !n;
  print_newline ()

let () =
  (* Forward chains: from_val of a forward wraps again, and compare
     follows the whole chain. *)
  let fv = Lazy.from_val 1.5 in
  let g = Lazy.from_val fv in
  c "chain" g (Lazy.from_val (Lazy.from_val 1.5));
  c "chain-smaller" g (Lazy.from_val (Lazy.from_val 2.5));
  let outer = lazy (hide fv) in
  ignore (Lazy.force outer);
  c "forced-outer" outer g;
  (* An exception-remembering suspension is still a suspension. *)
  let bad = lazy (raise (Failure "x")) in
  (try ignore (Lazy.force bad) with _ -> ());
  c "exn/imm" bad (Lazy.from_val 1);
  c "exn/unforced" bad (mk 1);
  c "exn/same" bad bad;
  print_newline ()

let () =
  let a = mk 1 in
  b (Lazy.is_val (min a (Lazy.from_val 1)));
  b (Lazy.is_val (max a (Lazy.from_val 1)));
  (try ignore (min a a); print_string "min? "
   with Invalid_argument _ -> print_string "minX ");
  (* Forced values order by value, in containers too. *)
  let x = lazy (hide 2) and y = lazy (hide 1) in
  ignore (Lazy.force x); ignore (Lazy.force y);
  c "forced2/1" x y;
  c "forced-in-list" [x] [Lazy.from_val 2];
  b (x = Lazy.from_val 2);
  b (y < x);
  p !n;
  print_newline ()
