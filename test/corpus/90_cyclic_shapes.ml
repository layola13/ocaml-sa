(* Every block shape the placeholder copy has to carry: records with
   array children and a parent back to the root, a top-level array
   and tuple, variants plain, polymorphic, inlined and extension, a
   ref cell, and the two tags that only appear at runtime. The float
   array and the string mention the group through a discarded let,
   which is the legal way to get a tag-254 or tag-252 block out of a
   recursive binding; the header has to travel with the fields. *)
type node = { id : int; kids : node array; parent : node; cell : node ref }

let rec root = { id = 1; kids = [| a; b |]; parent = root; cell }
and a = { id = 2; kids = [||]; parent = root; cell }
and b = { id = 3; kids = [| root |]; parent = a; cell }
and cell = ref root

let rec top_array = [| root; a |] and ring = top_array :: ring
type holder = H of (node * holder list)
let rec pair = (root, [ h ]) and h = H pair

type tree = Node of int * tree list | Leaf
let rec t = Node (1, [ t; u ]) and u = Node (2, [ t ])

type pv = [ `A of int * pv | `B ]
let rec p : pv = `A (1, q) and q : pv = `A (2, p)

type inl = I of { n : int; next : inl } | Done
let rec i1 = I { n = 1; next = i2 } and i2 = I { n = 2; next = i1 }

exception Loop of exn
exception Boxed of { n : int; e : exn }
let rec e = Loop e
let rec be = Boxed { n = 7; e = be }

type link = { tag : string; mutable next : link option }
let base = { tag = "base"; next = None }
let rec ext = { base with next = Some ext }

let rec floats = let _ = fring in [| 1.5; 2.5 |] and fring = floats :: fring
let rec word = let _ = sring in "hello" and sring = word :: sring

type wrapped = Wrap of link [@@unboxed]
let rec w = let _ = wring in Wrap { tag = "w"; next = Some ext }
and wring = w :: wring

let () =
  Printf.printf "root %d kids %d %d parent %b back %b cell %b\n" root.id
    root.kids.(0).id root.kids.(1).id (root.parent == root)
    (b.kids.(0) == root && b.parent == a) (!cell == root && root.cell == cell);
  cell := a;
  Printf.printf "cell now %d %b\n" !cell.id (a.cell == cell);
  Printf.printf "array %d %b %b\n" top_array.(1).id (List.hd ring == top_array)
    (List.tl ring == ring);
  Printf.printf "tuple %d %b %b\n" (fst pair).id
    (match List.hd (snd pair) with H back -> back == pair)
    (List.hd (snd pair) == h);
  (match t with
   | Node (n, [ t1; Node (m, [ t2 ]) ]) ->
       Printf.printf "tree %d %d %b %b\n" n m (t1 == t) (t2 == t)
   | _ -> print_endline "tree wrong");
  (match p with
   | `A (n, `A (m, p2)) -> Printf.printf "pv %d %d %b\n" n m (p2 == p)
   | _ -> print_endline "pv wrong");
  (match i1 with
   | I { n; next = I { n = m; next = back } } ->
       Printf.printf "inlined %d %d %b\n" n m (back == i1)
   | _ -> print_endline "inlined wrong");
  (match e with
   | Loop e2 -> Printf.printf "exn %b\n" (e2 == e)
   | _ -> print_endline "exn wrong");
  (match be with
   | Boxed { n; e = e2 } -> Printf.printf "boxed exn %d %b\n" n (e2 == be)
   | _ -> print_endline "boxed wrong");
  Printf.printf "extended %s %b base %b\n" ext.tag
    (match ext.next with Some x -> x == ext | None -> false)
    (base.next = None);
  Printf.printf "floats %f %f %b len %d\n" floats.(0) floats.(1)
    (List.hd fring == floats) (Array.length floats);
  floats.(0) <- 9.25;
  Printf.printf "floats set %f %f\n" floats.(0) (List.hd fring).(0);
  Printf.printf "word %s %b\n" word (List.hd sring == word);
  let (Wrap l) = w in
  Printf.printf "wrapped %s %b\n" l.tag (List.hd wring == w)
