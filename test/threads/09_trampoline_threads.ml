(* The bounce buffer under fire. Tail loops with many heap arguments,
   partial and over-application, mutual tail recursion through
   closures, and exceptions thrown from tail position -- in several
   threads at once, allocating as they go so ticks land mid-bounce.
   A switch that loses or mixes bounce arguments shows up as a wrong
   sum, not a crash, which is why the sums are exact. *)
let scale = if Array.length Sys.argv > 1 then int_of_string Sys.argv.(1) else 1
let () =
  let n = 5 in
  let results = Array.make n "" in
  let worker t =
    (* many-argument tail loop, heap in most slots *)
    let rec loop k a b c d e f acc =
      if k = 0 then acc + List.length a + String.length b + Array.length c
                    + List.length d + String.length e + f
      else loop (k - 1) (k :: a) (String.make (k mod 13) 'b')
             [| k; k + 1; k + 2 |] ((k, k * 2) :: d) (string_of_int k)
             (f + 1) (acc + k mod 7) in
    let r1 = loop (3000 * scale) [] "" [||] [] "" 0 0 in
    (* partial application built up one argument at a time *)
    let add6 a b c d e f = a + b + c + d + e + f in
    let r2 = ref 0 in
    for i = 1 to 3000 * scale do
      let g = add6 i in
      let g = g (i * 2) in
      let junk = List.init 10 (fun j -> (j, string_of_int j)) in
      ignore (Sys.opaque_identity junk);
      r2 := !r2 + g 1 2 3 4
    done;
    (* over-application: the leftover rides the heap across a call *)
    let maker x = fun y z -> x + y + z in
    let r3 = ref 0 in
    for i = 1 to 3000 * scale do r3 := !r3 + maker i (i + 1) (i + 2) done;
    (* mutual tail recursion through a ref, so it really bounces *)
    let even = ref (fun _ -> false) and odd = ref (fun _ -> false) in
    even := (fun k -> if k = 0 then true else !odd (k - 1));
    odd := (fun k -> if k = 0 then false else !even (k - 1));
    let r4 = if !even (100000 * scale) then 1 else 0 in
    (* exception from deep tail position, caught with its payload *)
    let rec dive k =
      if k = 0 then raise (Failure (Printf.sprintf "t%d-bottom" t))
      else dive (k - 1) in
    let r5 = try dive (50000 * scale) with Failure s -> s in
    results.(t) <- Printf.sprintf "%d %d %d %d %s" r1 !r2 !r3 r4 r5 in
  let ts = List.init n (fun t -> Thread.create worker t) in
  List.iter Thread.join ts;
  Array.iteri (fun t s -> Printf.printf "t%d: %s\n" t s) results;
  (* the numeric part must be identical across threads *)
  let nums = Array.map (fun s ->
    String.sub s 0 (String.rindex s ' ')) results in
  Printf.printf "all_same=%b\n" (Array.for_all (fun s -> s = nums.(0)) nums)
