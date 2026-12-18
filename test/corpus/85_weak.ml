(* Weak arrays, ephemerons and the hash tables built on them. The
   values that have to die are made inside helper functions, so by
   the time the collection runs nothing in any frame still names
   them -- that is how stock's own tests write it too, and it is the
   difference between testing the collector and testing how long a
   compiler keeps its temporaries. *)
let make_weak () =
  let w = Weak.create 3 in
  Weak.set w 0 (Some (String.make 5 'a'));
  Weak.set w 1 (Some (String.make 5 'b'));
  w

let make_ephe () =
  let k = String.make 3 'k' in
  Ephemeron.K1.make k (String.make 4 'd')

let make_ephe_data_points_at_key () =
  let k = ref 1 in
  Ephemeron.K1.make k (k, String.make 3 'd')

let make_k2 () =
  let a = String.make 2 'a' in
  (a, Ephemeron.K2.make a (String.make 2 'b') (String.make 2 'd'))

module WS = Weak.Make (struct
    type t = string
    let equal = String.equal
    let hash = Hashtbl.hash
  end)

module KH = Ephemeron.K1.Make (struct
    type t = string
    let equal = String.equal
    let hash = Hashtbl.hash
  end)

let add_dead t = WS.add t (String.make 3 'x')
let kh_add_dead h = KH.add h (String.make 3 'x') 7

let err name f =
  try f (); Printf.printf "%s ok\n" name
  with Invalid_argument s -> Printf.printf "%s Invalid_argument %S\n" name s

let () =
  let w = make_weak () in
  Printf.printf "weak len %d before %b %b %b\n" (Weak.length w)
    (Weak.check w 0) (Weak.check w 1) (Weak.check w 2);
  Gc.full_major ();
  Printf.printf "weak after %b %b get %s\n" (Weak.check w 0) (Weak.check w 1)
    (match Weak.get w 0 with Some _ -> "some" | None -> "none");
  let keep = String.make 5 'k' in
  Weak.set w 2 (Some keep);
  Gc.full_major ();
  Printf.printf "weak keep %b %s copy %s phys %b\n" (Weak.check w 2) keep
    (match Weak.get_copy w 2 with Some s -> s | None -> "none")
    (match Weak.get w 2 with Some s -> s == keep | None -> false);
  (* Integers are not allocated, so they never die. *)
  let wi = Weak.create 1 in
  Weak.set wi 0 (Some 42);
  Gc.full_major ();
  Printf.printf "weak int %s\n"
    (match Weak.get wi 0 with Some n -> string_of_int n | None -> "none");
  (* fill, blit, get_copy of a mutable block and of a custom one. *)
  let a = Weak.create 4 in
  let v = ref 9 in
  Weak.fill a 1 2 (Some v);
  let b = Weak.create 4 in
  Weak.blit a 0 b 0 4;
  Printf.printf "fill blit %b %b %b %d\n" (Weak.check b 0) (Weak.check b 1)
    (Weak.check b 3)
    (match Weak.get_copy b 1 with Some r -> !r | None -> -1);
  Printf.printf "copy is a copy %b\n"
    (match Weak.get_copy b 1 with Some r -> r == v | None -> true);
  let wc = Weak.create 1 in
  let x = 42L in
  Weak.set wc 0 (Some x);
  Printf.printf "custom copy phys %b\n"
    (match Weak.get_copy wc 0 with Some y -> x == y | None -> false);
  err "weak.create" (fun () -> ignore (Weak.create (-1)));
  err "weak.set" (fun () -> Weak.set w 9 None);
  err "weak.get" (fun () -> ignore (Weak.get w (-1)));
  err "weak.fill" (fun () -> Weak.fill w 2 5 None);
  err "weak.blit" (fun () -> Weak.blit a 0 b 3 2);
  (* Ephemerons: the three facts that define them. *)
  let e = make_ephe () in
  Gc.full_major ();
  Printf.printf "ephe key dead, data gone %b %b\n"
    (Ephemeron.K1.check_key e) (Ephemeron.K1.check_data e);
  let k = String.make 3 'k' in
  let e2 = Ephemeron.K1.make k (String.make 4 'd') in
  Gc.full_major ();
  Printf.printf "ephe key live, data kept %s %s\n"
    (match Ephemeron.K1.query e2 k with Some s -> s | None -> "none") k;
  let e3 = make_ephe_data_points_at_key () in
  Gc.full_major ();
  Printf.printf "ephe data does not keep key %b %b\n"
    (Ephemeron.K1.check_key e3) (Ephemeron.K1.check_data e3);
  let (a2, e4) = make_k2 () in
  Gc.full_major ();
  Printf.printf "k2 one key dead %b %b %b %s\n"
    (Ephemeron.K2.check_key1 e4) (Ephemeron.K2.check_key2 e4)
    (Ephemeron.K2.check_data e4) a2;
  (* An ephemeron with no key behaves like a reference. *)
  let e5 = Ephemeron.K1.create () in
  Ephemeron.K1.set_data e5 (String.make 4 'd');
  Gc.full_major ();
  Printf.printf "ephe no key %s\n"
    (match Ephemeron.K1.get_data e5 with Some s -> s | None -> "none");
  (* Chained ephemerons: one's data is another's key, which is what
     the marker's fixpoint is for. *)
  let make_chain () =
    let root = String.make 2 'r' in
    let middle = Ephemeron.K1.make root (String.make 2 'm') in
    let leaf =
      match Ephemeron.K1.get_data middle with
      | Some m -> Ephemeron.K1.make m (String.make 2 'l')
      | None -> Ephemeron.K1.create ()
    in
    (root, middle, leaf)
  in
  (* [middle] is named in the reading below on purpose. It used to
     be [_middle], and the chain stayed live only because a
     temporary happened to hold it; when Printf got a direct path
     the chunk boundaries moved, the temporary went away, and the
     leaf's data died with the middle ephemeron nobody mentioned
     any more. That is the collector being right about liveness,
     the same lesson the top of this file records from the other
     side, so the test now says what it means. *)
  let (root, middle, leaf) = make_chain () in
  Gc.full_major ();
  Printf.printf "ephe chain live %b %s %s %b\n" (Ephemeron.K1.check_data leaf)
    (match Ephemeron.K1.get_data leaf with Some s -> s | None -> "none") root
    (Ephemeron.K1.check_data middle);
  (* The hash sets and tables. *)
  let t = WS.create 16 in
  let a3 = WS.merge t (String.make 3 'a') in
  let a4 = WS.merge t (String.make 3 'a') in
  add_dead t;
  Printf.printf "weakset merge phys %b mem %b\n" (a3 == a4) (WS.mem t "aaa");
  Gc.full_major ();
  Printf.printf "weakset after gc count %d %s find %s\n" (WS.count t) a3
    (WS.find t "aaa");
  let h = KH.create 16 in
  let key = String.make 3 'k' in
  KH.add h key 42;
  kh_add_dead h;
  Gc.full_major ();
  KH.clean h;
  Printf.printf "k1 table %d %d %s\n" (KH.find h key) (KH.length h) key;
  (* Obj.Ephemeron directly. *)
  let oe = Obj.Ephemeron.create 2 in
  Obj.Ephemeron.set_key oe 0 (Obj.repr keep);
  Obj.Ephemeron.set_data oe (Obj.repr 1234);
  Printf.printf "obj ephe %d %b %b %d\n" (Obj.Ephemeron.length oe)
    (Obj.Ephemeron.check_key oe 0) (Obj.Ephemeron.check_key oe 1)
    (match Obj.Ephemeron.get_data oe with
     | Some d -> (Obj.obj d : int) | None -> -1);
  Printf.printf "obj tags %d %d %d %d size %d reach %d\n"
    (Obj.tag (Obj.repr [ 1 ])) (Obj.tag (Obj.repr "s"))
    (Obj.tag (Obj.repr 1.5)) (Obj.tag (Obj.repr 5))
    (Obj.size (Obj.repr (1, 2, 3))) (Obj.reachable_words (Obj.repr [ 1; 2; 3 ]))
