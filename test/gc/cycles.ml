(* Cycles the marker must walk once and the sweep must reclaim when
   dropped, plus one cycle that stays and gets verified. *)
type node = { id : int; mutable next : node option; mutable back : node option; tag : string }
let make n base =
  let nodes = Array.init n (fun i -> { id = base + i; next = None; back = None;
                                       tag = string_of_int (base + i) }) in
  Array.iteri (fun i x -> x.next <- Some nodes.((i + 1) mod n);
                          x.back <- Some nodes.((i + n - 1) mod n)) nodes;
  nodes.(0)
let keep = make 50 1000
let () =
  let seen = ref 0 in
  for i = 1 to 3000 do
    let c = make 40 (i * 100) in
    (match c.next with Some x -> seen := !seen + x.id mod 13 | None -> ());
    ignore (List.init 50 (fun j -> string_of_int (i + j)))
  done;
  let rec walk n x acc =
    if n = 0 then acc
    else match x.next with Some y -> walk (n - 1) y (acc + x.id + String.length x.tag)
         | None -> acc in
  Printf.printf "seen=%d walk=%d back=%s\n" !seen (walk 137 keep 0)
    (match keep.back with Some x -> x.tag | None -> "?")
