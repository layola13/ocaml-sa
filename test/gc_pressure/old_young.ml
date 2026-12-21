(* Old blocks pointing at young ones, over and over. The retained
   structures are allocated first and then mutated for the whole run,
   so under a generational collector they sit in the major heap while
   everything stored into them is born in the nursery -- the exact
   shape a remembered set exists for. A missed barrier does not crash
   here; it leaves a slot pointing into from-space, and the checksum
   (poison makes that loud) is what catches it. Every write shape the
   design lists gets a turn: record fields, refs, array stores, blit,
   fill, a hashtable, and a block big enough to go straight to the
   major heap, filled with young values afterwards. *)
let scale = try int_of_string Sys.argv.(1) with _ -> 1
type box = { mutable v : string list; mutable n : int }
let () =
  let boxes = Array.init 64 (fun i -> { v = []; n = i }) in
  let big = Array.make 2000 "" in          (* > 256 words: major at birth *)
  let small = Array.make 32 "" in
  let cell = ref [] in
  let table = Hashtbl.create 64 in
  let churn i = ignore (List.init 20 (fun j -> String.make 24 (Char.chr (97 + (i+j) mod 26)))) in
  for round = 1 to 300 * scale do
    for i = 0 to 63 do
      boxes.(i).v <- [ Printf.sprintf "r%d-%d" round i; String.make (i mod 17 + 1) 'x' ];
      boxes.(i).n <- boxes.(i).n + 1
    done;
    cell := List.init 10 (fun j -> (round, Printf.sprintf "c%d" j));
    Array.blit (Array.init 32 (fun i -> Printf.sprintf "b%d-%d" round i)) 0 small 0 32;
    Array.fill big (round mod 10 * 100) 100 (Printf.sprintf "fill-%d" round);
    for i = 0 to 19 do big.((round * 20 + i) mod 2000) <- Printf.sprintf "big-%d-%d" round i done;
    Hashtbl.replace table (round mod 50) (List.init 5 (fun j -> Printf.sprintf "h%d-%d" round j));
    churn round;
    (* Read some of it back mid-run, so a stale slot fails near its
       cause rather than only in the final sum. *)
    if round mod 50 = 0 then begin
      let s = List.hd boxes.(round mod 64).v in
      if String.length s = 0 then failwith "empty box";
      ignore (Hashtbl.find table (round mod 50))
    end
  done;
  let sum = ref 0 in
  Array.iter (fun b -> sum := !sum + b.n + List.fold_left (fun a s -> a + String.length s) 0 b.v) boxes;
  Array.iter (fun s -> sum := !sum + String.length s) big;
  Array.iter (fun s -> sum := !sum + String.length s) small;
  Hashtbl.iter (fun k v -> sum := !sum + k + List.length v) table;
  Printf.printf "old_young %d %s %s %s %d\n" !sum (List.hd boxes.(3).v)
    big.(1234) small.(7) (List.length !cell)
