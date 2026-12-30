#!/usr/bin/env python3
"""Function-level differential sweep over the vendored stdlib units.

The surface is enumerated from the stock 4.14.1 .mli files (val and
external declarations), each name gets a sample expression below,
and one generated program prints one line per case. Stock OCaml
4.14.1 and ocaml-sa run the same program; lines must match byte for
byte. The report is coverage (cases over the enumerated surface)
and pass rate (matching lines over cases), so a green corpus cannot
hide an unexercised corner of a module we claim to support.
"""
import json
import os
import re
import resource
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work", "sweep")
MODULES = ["List", "Seq", "Option", "Result", "Queue", "Stack",
           "Bool", "Int", "Char", "String", "Bytes", "Array", "Buffer",
           "Hashtbl", "Random", "Digest", "Sys", "Filename",
           "In_channel", "Out_channel", "Printf", "Format", "Arg",
           "Marshal", "Weak", "Obj", "Gc", "Scanf", "Atomic",
           "Printexc", "Fun"]
# Surfaces the top-level scan cannot see because they live inside a
# signature in the .mli: Map and Set keep everything in module type
# S, Hashtbl's two functors return S and SeededS beside its
# top-level values, and Random.State is a plain submodule whose
# vals are indented. Each entry is (module, regex locating the
# signature, key prefix); the prefix keeps Hashtbl.Make.create from
# colliding with the top-level Hashtbl.create, while Map and Set
# have no top level to collide with and keep the bare name. The
# expressions run against the instantiations in HEADER.
SIGNATURES = [
    ("Array", r"module Floatarray\s*:\s*sig\b", "Array.Floatarray"),
    ("Map", r"module type S\s*=\s*sig\b", "Map"),
    ("Set", r"module type S\s*=\s*sig\b", "Set"),
    ("Hashtbl", r"module type S\s*=\s*sig\b", "Hashtbl.Make"),
    ("Hashtbl", r"module type SeededS\s*=\s*sig\b", "Hashtbl.MakeSeeded"),
    ("Random", r"module State\s*:\s*sig\b", "Random.State"),
    ("Weak", r"module type S\s*=\s*sig\b", "Weak.Make"),
    ("Ephemeron", r"module type S\s*=\s*sig\b", "Ephemeron.K1.Make"),
    ("Ephemeron", r"module type SeededS\s*=\s*sig\b", "Ephemeron.K1.MakeSeeded"),
    ("Obj", r"module Ephemeron:\s*sig\b", "Obj.Ephemeron"),
    ("Obj", r"module Closure : sig\b", "Obj.Closure"),
    # Scanning's vals sit at the start of the line in scanf.mli,
    # unlike every other nested signature here, so surface() also
    # cuts this sig out of the top-level scan; without that the
    # enumeration invents Scanf.stdin and friends.
    ("Scanf", r"module Scanning\s*:\s*sig\b", "Scanf.Scanning"),
    ("Printexc", r"module Slot : sig\b", "Printexc.Slot"),
]

# Pinned totals, 2026-12-31: the enumerated surface, the covered
# cases and the recorded uncovered names.  Without these pins the
# sweep stayed green while shrinking -- deleting a case only added
# an "uncovered" line, dropping a module from MODULES shrank both
# sides of the coverage fraction, and a CASES key outside the
# enumerated surface silently never ran.  main() refuses to build
# when any total drifts, an uncovered name has no recorded reason,
# UNCOVERED is stale, or a case is orphaned; growing the surface
# means raising these numbers in the same commit, on purpose.
EXPECTED_SURFACE = 1363
EXPECTED_COVERED = 1342
EXPECTED_UNCOVERED = 21

# name -> OCaml expression evaluating to a string. Helpers si/sb/sl/ss
# are defined in the generated program.
CASES = {
    # List
    "List.length": "si (List.length [1;2;3])",
    "List.compare_lengths": "si (List.compare_lengths [1] [1;2])",
    "List.compare_length_with": "si (List.compare_length_with [1;2] 5)",
    "List.cons": "sl (List.cons 0 [1;2])",
    "List.hd": "si (List.hd [4;5])",
    "List.tl": "sl (List.tl [4;5;6])",
    "List.nth": "si (List.nth [4;5;6] 1)",
    "List.nth_opt": "so (List.nth_opt [4] 3)",
    "List.rev": "sl (List.rev [1;2;3])",
    "List.init": "sl (List.init 4 (fun i -> i * i))",
    "List.append": "sl (List.append [1] [2;3])",
    "List.rev_append": "sl (List.rev_append [1;2] [3])",
    "List.concat": "sl (List.concat [[1];[];[2;3]])",
    "List.flatten": "sl (List.flatten [[1;2];[3]])",
    "List.equal": "sb (List.equal (=) [1;2] [1;2])",
    "List.compare": "si (List.compare compare [1;2] [1;3])",
    "List.iter": "let r = ref 0 in List.iter (fun x -> r := !r + x) [1;2;3]; si !r",
    "List.iteri": "let r = ref 0 in List.iteri (fun i x -> r := !r + i * x) [1;2;3]; si !r",
    "List.map": "sl (List.map (fun x -> x + 1) [1;2])",
    "List.mapi": "sl (List.mapi (fun i x -> i + x) [10;10;10])",
    "List.rev_map": "sl (List.rev_map (fun x -> x + 1) [1;2])",
    "List.filter_map": "sl (List.filter_map (fun x -> if x > 1 then Some x else None) [1;2;3])",
    "List.concat_map": "sl (List.concat_map (fun x -> [x; -x]) [1;2])",
    "List.fold_left_map": "let a, b = List.fold_left_map (fun a x -> (a + x, a)) 0 [1;2;3] in si a ^ sl b",
    "List.fold_left": "si (List.fold_left (+) 0 [1;2;3])",
    "List.fold_right": "si (List.fold_right (-) [1;2;3] 0)",
    "List.iter2": "let r = ref 0 in List.iter2 (fun a b -> r := !r + a * b) [1;2] [3;4]; si !r",
    "List.map2": "sl (List.map2 (+) [1;2] [3;4])",
    "List.rev_map2": "sl (List.rev_map2 (+) [1;2] [3;4])",
    "List.fold_left2": "si (List.fold_left2 (fun a x y -> a + x * y) 0 [1;2] [3;4])",
    "List.fold_right2": "si (List.fold_right2 (fun x y a -> x * y + a) [1;2] [3;4] 0)",
    "List.for_all": "sb (List.for_all (fun x -> x > 0) [1;2])",
    "List.exists": "sb (List.exists (fun x -> x > 1) [1;2])",
    "List.for_all2": "sb (List.for_all2 (<) [1;2] [3;4])",
    "List.exists2": "sb (List.exists2 (=) [1;2] [3;2])",
    "List.mem": "sb (List.mem 2 [1;2])",
    "List.memq": "sb (List.memq 2 [1;2])",
    "List.find": "si (List.find (fun x -> x > 1) [1;2;3])",
    "List.find_opt": "so (List.find_opt (fun x -> x > 9) [1;2])",
    "List.find_map": "so (List.find_map (fun x -> if x > 1 then Some (x * 10) else None) [1;2])",
    "List.filter": "sl (List.filter (fun x -> x mod 2 = 0) [1;2;3;4])",
    "List.find_all": "sl (List.find_all (fun x -> x > 1) [1;2;3])",
    "List.filteri": "sl (List.filteri (fun i _ -> i mod 2 = 0) [10;11;12;13])",
    "List.partition": "let a, b = List.partition (fun x -> x < 3) [1;4;2;5] in sl a ^ sl b",
    "List.partition_map": "let a, b = List.partition_map (fun x -> if x < 3 then Either.Left x else Either.Right x) [1;4;2] in sl a ^ sl b",
    "List.assoc": "si (List.assoc 2 [(1,10);(2,20)])",
    "List.assoc_opt": "so (List.assoc_opt 3 [(1,10)])",
    "List.assq": "si (List.assq 2 [(1,10);(2,20)])",
    "List.assq_opt": "so (List.assq_opt 2 [(1,10);(2,20)])",
    "List.mem_assoc": "sb (List.mem_assoc 1 [(1,10)])",
    "List.mem_assq": "sb (List.mem_assq 3 [(1,10)])",
    "List.remove_assoc": "sl (List.map fst (List.remove_assoc 1 [(1,10);(2,20)]))",
    "List.remove_assq": "sl (List.map fst (List.remove_assq 2 [(1,10);(2,20)]))",
    "List.split": "let a, b = List.split [(1,2);(3,4)] in sl a ^ sl b",
    "List.combine": "sl (List.map (fun (a,b) -> a + b) (List.combine [1;2] [3;4]))",
    "List.sort": "sl (List.sort compare [3;1;2])",
    "List.stable_sort": "sl (List.stable_sort compare [3;1;2])",
    "List.fast_sort": "sl (List.fast_sort compare [3;1;2])",
    "List.sort_uniq": "sl (List.sort_uniq compare [3;1;3;2;1])",
    "List.merge": "sl (List.merge compare [1;3] [2;4])",
    "List.to_seq": "si (Seq.fold_left (+) 0 (List.to_seq [1;2;3]))",
    "List.of_seq": "sl (List.of_seq (Seq.take 3 (Seq.ints 5)))",
    # Seq
    "Seq.is_empty": "sb (Seq.is_empty Seq.empty)",
    "Seq.uncons": "match Seq.uncons (Seq.ints 5) with Some (x, _) -> si x | None -> \"none\"",
    "Seq.length": "si (Seq.length (Seq.take 4 (Seq.ints 0)))",
    "Seq.iter": "let r = ref 0 in Seq.iter (fun x -> r := !r + x) (Seq.take 4 (Seq.ints 1)); si !r",
    "Seq.fold_left": "si (Seq.fold_left (+) 0 (Seq.take 4 (Seq.ints 1)))",
    "Seq.iteri": "let r = ref 0 in Seq.iteri (fun i x -> r := !r + i * x) (Seq.take 3 (Seq.ints 1)); si !r",
    "Seq.fold_lefti": "si (Seq.fold_lefti (fun a i x -> a + i * x) 0 (Seq.take 3 (Seq.ints 1)))",
    "Seq.for_all": "sb (Seq.for_all (fun x -> x < 10) (Seq.take 3 (Seq.ints 0)))",
    "Seq.exists": "sb (Seq.exists (fun x -> x = 2) (Seq.take 5 (Seq.ints 0)))",
    "Seq.find": "so (Seq.find (fun x -> x > 2) (Seq.ints 0))",
    "Seq.find_map": "so (Seq.find_map (fun x -> if x > 1 then Some (x*10) else None) (Seq.ints 0))",
    "Seq.iter2": "let r = ref 0 in Seq.iter2 (fun a b -> r := !r + a * b) (Seq.take 2 (Seq.ints 1)) (Seq.take 2 (Seq.ints 3)); si !r",
    "Seq.fold_left2": "si (Seq.fold_left2 (fun a x y -> a + x * y) 0 (Seq.take 2 (Seq.ints 1)) (Seq.take 2 (Seq.ints 3)))",
    "Seq.for_all2": "sb (Seq.for_all2 (<) (Seq.take 2 (Seq.ints 0)) (Seq.take 2 (Seq.ints 5)))",
    "Seq.exists2": "sb (Seq.exists2 (=) (Seq.take 3 (Seq.ints 0)) (Seq.take 3 (Seq.ints 2)))",
    "Seq.equal": "sb (Seq.equal (=) (Seq.return 1) (Seq.return 1))",
    "Seq.compare": "si (Seq.compare compare (Seq.return 1) (Seq.return 2))",
    "Seq.empty": "si (Seq.length Seq.empty)",
    "Seq.return": "si (Seq.fold_left (+) 0 (Seq.return 7))",
    "Seq.cons": "si (Seq.fold_left (+) 0 (Seq.cons 1 (Seq.return 2)))",
    "Seq.init": "sl (List.of_seq (Seq.init 3 (fun i -> i * i)))",
    "Seq.unfold": "sl (List.of_seq (Seq.unfold (fun n -> if n > 3 then None else Some (n, n+1)) 1))",
    "Seq.repeat": "sl (List.of_seq (Seq.take 3 (Seq.repeat 9)))",
    "Seq.forever": "sl (List.of_seq (Seq.take 3 (Seq.forever (fun () -> 4))))",
    "Seq.cycle": "sl (List.of_seq (Seq.take 5 (Seq.cycle (List.to_seq [1;2]))))",
    "Seq.iterate": "sl (List.of_seq (Seq.take 4 (Seq.iterate (fun x -> x * 2) 1)))",
    "Seq.map": "sl (List.of_seq (Seq.map (fun x -> x + 1) (Seq.take 3 (Seq.ints 0))))",
    "Seq.mapi": "sl (List.of_seq (Seq.mapi (fun i x -> i + x) (Seq.take 3 (Seq.ints 10))))",
    "Seq.filter": "sl (List.of_seq (Seq.filter (fun x -> x mod 2 = 0) (Seq.take 6 (Seq.ints 0))))",
    "Seq.filter_map": "sl (List.of_seq (Seq.filter_map (fun x -> if x > 1 then Some x else None) (Seq.take 4 (Seq.ints 0))))",
    "Seq.scan": "sl (List.of_seq (Seq.scan (+) 0 (Seq.take 3 (Seq.ints 1))))",
    "Seq.take": "sl (List.of_seq (Seq.take 3 (Seq.ints 7)))",
    "Seq.drop": "sl (List.of_seq (Seq.take 2 (Seq.drop 3 (Seq.ints 0))))",
    "Seq.take_while": "sl (List.of_seq (Seq.take_while (fun x -> x < 3) (Seq.ints 0)))",
    "Seq.drop_while": "sl (List.of_seq (Seq.take 2 (Seq.drop_while (fun x -> x < 3) (Seq.ints 0))))",
    "Seq.group": "si (Seq.length (Seq.group (=) (List.to_seq [1;1;2;2;2;3])))",
    "Seq.memoize": "let m = Seq.memoize (Seq.take 3 (Seq.ints 1)) in si (Seq.fold_left (+) 0 m + Seq.fold_left (+) 0 m)",
    "Seq.once": "let o = Seq.once (Seq.take 2 (Seq.ints 1)) in si (Seq.fold_left (+) 0 o)",
    "Seq.transpose": "si (Seq.length (Seq.transpose (List.to_seq [List.to_seq [1;2]; List.to_seq [3;4]])))",
    "Seq.append": "sl (List.of_seq (Seq.append (Seq.return 1) (Seq.return 2)))",
    "Seq.concat": "sl (List.of_seq (Seq.concat (List.to_seq [Seq.return 1; Seq.return 2])))",
    "Seq.flat_map": "sl (List.of_seq (Seq.flat_map (fun x -> Seq.return (x*10)) (Seq.take 2 (Seq.ints 1))))",
    "Seq.concat_map": "sl (List.of_seq (Seq.concat_map (fun x -> Seq.return (x+1)) (Seq.take 2 (Seq.ints 0))))",
    "Seq.zip": "sl (List.of_seq (Seq.map (fun (a,b) -> a+b) (Seq.zip (Seq.take 2 (Seq.ints 0)) (Seq.take 2 (Seq.ints 10)))))",
    "Seq.map2": "sl (List.of_seq (Seq.map2 (+) (Seq.take 2 (Seq.ints 0)) (Seq.take 2 (Seq.ints 10))))",
    "Seq.interleave": "sl (List.of_seq (Seq.take 4 (Seq.interleave (Seq.ints 0) (Seq.ints 100))))",
    "Seq.sorted_merge": "sl (List.of_seq (Seq.sorted_merge compare (List.to_seq [1;3]) (List.to_seq [2;4])))",
    "Seq.product": "si (Seq.length (Seq.product (Seq.take 2 (Seq.ints 0)) (Seq.take 3 (Seq.ints 0))))",
    "Seq.map_product": "si (Seq.fold_left (+) 0 (Seq.map_product (+) (Seq.take 2 (Seq.ints 0)) (Seq.take 2 (Seq.ints 10))))",
    "Seq.unzip": "let a, b = Seq.unzip (List.to_seq [(1,2);(3,4)]) in sl (List.of_seq a) ^ sl (List.of_seq b)",
    "Seq.split": "let a, b = Seq.split (List.to_seq [(1,2);(3,4)]) in sl (List.of_seq a) ^ sl (List.of_seq b)",
    "Seq.partition_map": "let a, b = Seq.partition_map (fun x -> if x < 2 then Either.Left x else Either.Right x) (Seq.take 3 (Seq.ints 0)) in sl (List.of_seq a) ^ sl (List.of_seq b)",
    "Seq.partition": "let a, b = Seq.partition (fun x -> x mod 2 = 0) (Seq.take 5 (Seq.ints 0)) in sl (List.of_seq a) ^ sl (List.of_seq b)",
    "Seq.of_dispenser": "let r = ref 0 in sl (List.of_seq (Seq.of_dispenser (fun () -> incr r; if !r > 3 then None else Some !r)))",
    "Seq.to_dispenser": "let d = Seq.to_dispenser (Seq.ints 5) in so (d ())",
    "Seq.ints": "sl (List.of_seq (Seq.take 3 (Seq.ints 7)))",
    # Option
    "Option.none": "so Option.none",
    "Option.some": "so (Option.some 3)",
    "Option.value": "si (Option.value ~default:9 None)",
    "Option.get": "si (Option.get (Some 4))",
    "Option.bind": "so (Option.bind (Some 3) (fun x -> Some (x*2)))",
    "Option.join": "so (Option.join (Some (Some 5)))",
    "Option.map": "so (Option.map (fun x -> x+1) (Some 1))",
    "Option.fold": "si (Option.fold ~none:1 ~some:(fun x -> x+1) (Some 4))",
    "Option.iter": "let r = ref 0 in Option.iter (fun x -> r := x) (Some 8); si !r",
    "Option.is_none": "sb (Option.is_none None)",
    "Option.is_some": "sb (Option.is_some (Some 1))",
    "Option.equal": "sb (Option.equal (=) (Some 1) (Some 1))",
    "Option.compare": "si (Option.compare compare None (Some 1))",
    "Option.to_result": "match Option.to_result ~none:\"e\" (Some 5) with Ok n -> si n | Error s -> s",
    "Option.to_list": "sl (Option.to_list (Some 3))",
    "Option.to_seq": "sl (List.of_seq (Option.to_seq (Some 3)))",
    # Result
    "Result.ok": "match Result.ok 3 with Ok n -> si n | Error _ -> \"err\"",
    "Result.error": "match Result.error 3 with Ok _ -> \"ok\" | Error n -> si n",
    "Result.value": "si (Result.value ~default:9 (Error \"x\"))",
    "Result.get_ok": "si (Result.get_ok (Ok 4))",
    "Result.get_error": "si (Result.get_error (Error 4))",
    "Result.bind": "match Result.bind (Ok 3) (fun x -> Ok (x*2)) with Ok n -> si n | Error _ -> \"err\"",
    "Result.join": "match Result.join (Ok (Ok 5)) with Ok n -> si n | Error _ -> \"err\"",
    "Result.map": "match Result.map (fun x -> x+1) (Ok 1) with Ok n -> si n | Error _ -> \"err\"",
    "Result.map_error": "match Result.map_error (fun x -> x+1) (Error 1) with Ok _ -> \"ok\" | Error n -> si n",
    "Result.fold": "si (Result.fold ~ok:(fun x -> x) ~error:(fun _ -> -1) (Error \"e\"))",
    "Result.iter": "let r = ref 0 in Result.iter (fun x -> r := x) (Ok 8); si !r",
    "Result.iter_error": "let r = ref 0 in Result.iter_error (fun x -> r := x) (Error 8); si !r",
    "Result.is_ok": "sb (Result.is_ok (Ok 1))",
    "Result.is_error": "sb (Result.is_error (Error 1))",
    "Result.equal": "sb (Result.equal ~ok:(=) ~error:(=) (Ok 1) (Ok 1))",
    "Result.compare": "si (Result.compare ~ok:compare ~error:compare (Ok 1) (Error 1))",
    "Result.to_option": "so (Result.to_option (Ok 7))",
    "Result.to_list": "sl (Result.to_list (Ok 3))",
    "Result.to_seq": "sl (List.of_seq (Result.to_seq (Ok 3)))",
    # Queue
    "Queue.create": "si (Queue.length (Queue.create ()))",
    "Queue.add": "let q = Queue.create () in Queue.add 1 q; si (Queue.length q)",
    "Queue.push": "let q = Queue.create () in Queue.push 1 q; si (Queue.take q)",
    "Queue.take": "let q = Queue.of_seq (Seq.return 7) in si (Queue.take q)",
    "Queue.take_opt": "so (Queue.take_opt (Queue.create ()))",
    "Queue.pop": "let q = Queue.of_seq (Seq.return 7) in si (Queue.pop q)",
    "Queue.peek": "let q = Queue.of_seq (Seq.return 7) in si (Queue.peek q)",
    "Queue.peek_opt": "so (Queue.peek_opt (Queue.create ()))",
    "Queue.top": "let q = Queue.of_seq (Seq.return 7) in si (Queue.top q)",
    "Queue.clear": "let q = Queue.of_seq (Seq.take 2 (Seq.ints 0)) in Queue.clear q; si (Queue.length q)",
    "Queue.copy": "let q = Queue.of_seq (Seq.take 2 (Seq.ints 0)) in si (Queue.length (Queue.copy q))",
    "Queue.is_empty": "sb (Queue.is_empty (Queue.create ()))",
    "Queue.length": "si (Queue.length (Queue.of_seq (Seq.take 3 (Seq.ints 0))))",
    "Queue.iter": "let r = ref 0 in Queue.iter (fun x -> r := !r + x) (Queue.of_seq (Seq.take 3 (Seq.ints 1))); si !r",
    "Queue.fold": "si (Queue.fold (+) 0 (Queue.of_seq (Seq.take 3 (Seq.ints 1))))",
    "Queue.transfer": "let a = Queue.of_seq (Seq.return 1) in let b = Queue.create () in Queue.transfer a b; si (Queue.length b)",
    "Queue.to_seq": "sl (List.of_seq (Queue.to_seq (Queue.of_seq (Seq.take 3 (Seq.ints 0)))))",
    "Queue.add_seq": "let q = Queue.create () in Queue.add_seq q (Seq.take 2 (Seq.ints 5)); si (Queue.fold (+) 0 q)",
    "Queue.of_seq": "si (Queue.length (Queue.of_seq (Seq.take 3 (Seq.ints 0))))",
    # Stack
    "Stack.create": "si (Stack.length (Stack.create ()))",
    "Stack.push": "let s = Stack.create () in Stack.push 1 s; si (Stack.length s)",
    "Stack.pop": "let s = Stack.of_seq (Seq.return 7) in si (Stack.pop s)",
    "Stack.pop_opt": "so (Stack.pop_opt (Stack.create ()))",
    "Stack.top": "let s = Stack.of_seq (Seq.return 7) in si (Stack.top s)",
    "Stack.top_opt": "so (Stack.top_opt (Stack.create ()))",
    "Stack.clear": "let s = Stack.of_seq (Seq.take 2 (Seq.ints 0)) in Stack.clear s; si (Stack.length s)",
    "Stack.copy": "let s = Stack.of_seq (Seq.take 2 (Seq.ints 0)) in si (Stack.length (Stack.copy s))",
    "Stack.is_empty": "sb (Stack.is_empty (Stack.create ()))",
    "Stack.length": "si (Stack.length (Stack.of_seq (Seq.take 3 (Seq.ints 0))))",
    "Stack.iter": "let r = ref 0 in Stack.iter (fun x -> r := !r + x) (Stack.of_seq (Seq.take 3 (Seq.ints 1))); si !r",
    "Stack.fold": "si (Stack.fold (+) 0 (Stack.of_seq (Seq.take 3 (Seq.ints 1))))",
    "Stack.to_seq": "sl (List.of_seq (Stack.to_seq (Stack.of_seq (Seq.take 3 (Seq.ints 0)))))",
    "Stack.add_seq": "let s = Stack.create () in Stack.add_seq s (Seq.take 2 (Seq.ints 5)); si (Stack.fold (+) 0 s)",
    "Stack.of_seq": "si (Stack.length (Stack.of_seq (Seq.take 3 (Seq.ints 0))))",
    # Bool / Int / Char
    "Bool.not": "sb (Bool.not true)",
    "Bool.equal": "sb (Bool.equal true false)",
    "Bool.compare": "si (Bool.compare false true)",
    "Bool.to_int": "si (Bool.to_int true)",
    "Bool.to_float": "si (int_of_float (Bool.to_float true))",
    "Bool.to_string": "Bool.to_string false",
    "Int.zero": "si Int.zero",
    "Int.one": "si Int.one",
    "Int.minus_one": "si Int.minus_one",
    "Int.neg": "si (Int.neg 5)",
    "Int.add": "si (Int.add 2 3)",
    "Int.sub": "si (Int.sub 2 3)",
    "Int.mul": "si (Int.mul 6 7)",
    "Int.div": "si (Int.div (-7) 2)",
    "Int.rem": "si (Int.rem (-7) 2)",
    "Int.succ": "si (Int.succ 5)",
    "Int.pred": "si (Int.pred 5)",
    "Int.abs": "si (Int.abs (-5))",
    "Int.max_int": "sb (Int.max_int = max_int)",
    "Int.min_int": "sb (Int.min_int = min_int)",
    "Int.logand": "si (Int.logand 12 10)",
    "Int.logor": "si (Int.logor 12 10)",
    "Int.logxor": "si (Int.logxor 12 10)",
    "Int.lognot": "si (Int.lognot 0)",
    "Int.shift_left": "si (Int.shift_left 1 10)",
    "Int.shift_right": "si (Int.shift_right (-16) 2)",
    "Int.shift_right_logical": "si (Int.shift_right_logical (-1) 60)",
    "Int.equal": "sb (Int.equal 3 3)",
    "Int.compare": "si (Int.compare 2 1)",
    "Int.min": "si (Int.min 3 4)",
    "Int.max": "si (Int.max 3 4)",
    "Int.to_float": "si (int_of_float (Int.to_float 3))",
    "Int.of_float": "si (Int.of_float (-3.9))",
    "Int.to_string": "Int.to_string (-12345)",
    "Char.chr": "String.make 1 (Char.chr 98)",
    "Char.unsafe_chr": "String.make 1 (Char.unsafe_chr 99)",
    "Char.code": "si (Char.code 'a')",
    "Char.escaped": "Char.escaped '\\n'",
    "Char.lowercase": "String.make 1 (Char.lowercase 'A')",
    "Char.uppercase": "String.make 1 (Char.uppercase 'a')",
    "Char.lowercase_ascii": "String.make 1 (Char.lowercase_ascii 'A')",
    "Char.uppercase_ascii": "String.make 1 (Char.uppercase_ascii 'a')",
    "Char.compare": "si (Char.compare 'b' 'a')",
    "Char.equal": "sb (Char.equal 'a' 'b')",
    'String.make': "String.make 3 'x'",
    'String.init': 'String.init 4 (fun i -> Char.chr (97+i))',
    'String.empty': '"["^String.empty^"]"',
    'String.of_bytes': 'String.of_bytes (Bytes.of_string "hi")',
    'String.to_bytes': 'Bytes.to_string (String.to_bytes "hi")',
    'String.length': 'si (String.length "hello")',
    'String.get': 'String.make 1 (String.get "abc" 1)',
    'String.concat': 'String.concat "-" ["a";"";"b"]',
    'String.cat': 'String.cat "a" "b"',
    'String.equal': 'sb (String.equal "a" "a")',
    'String.compare': 'si (String.compare "b" "a")',
    'String.starts_with': 'sb (String.starts_with ~prefix:"Ab" "Abc")',
    'String.ends_with': 'sb (String.ends_with ~suffix:"bc" "Abc")',
    'String.contains_from': 'sb (String.contains_from "abcabc" 3 \'b\')',
    'String.rcontains_from': 'sb (String.rcontains_from "abcabc" 2 \'c\')',
    'String.contains': 'sb (String.contains "abc" \'z\')',
    'String.sub': 'String.sub "hello" 1 3',
    'String.split_on_char': 'String.concat "|" (String.split_on_char \',\' "a,,b,")',
    'String.map': 'String.map Char.uppercase_ascii "aBc"',
    'String.mapi': 'String.mapi (fun i c -> if i=1 then \'X\' else c) "abc"',
    'String.fold_left': 'si (String.fold_left (fun a c -> a+Char.code c) 0 "abc")',
    'String.fold_right': 'String.fold_right (fun c a -> String.make 1 c ^ a) "abc" "!"',
    'String.for_all': 'sb (String.for_all (fun c -> c<>\'z\') "abc")',
    'String.exists': 'sb (String.exists (fun c -> c=\'b\') "abc")',
    'String.trim': '"["^String.trim "  hi \\t\\n"^"]"',
    'String.escaped': 'String.escaped "a\\n\\"b\\\\"',
    'String.iter': 'let r=ref 0 in String.iter (fun c->r:=!r+Char.code c) "ab"; si !r',
    'String.iteri': 'let r=ref 0 in String.iteri (fun i c->r:=!r+i*Char.code c) "abc"; si !r',
    'String.index_from': 'si (String.index_from "abcabc" 2 \'b\')',
    'String.index_from_opt': 'so (String.index_from_opt "abc" 1 \'z\')',
    'String.rindex_from': 'si (String.rindex_from "abcabc" 4 \'b\')',
    'String.rindex_from_opt': 'so (String.rindex_from_opt "abc" 2 \'b\')',
    'String.index': 'si (String.index "abc" \'c\')',
    'String.index_opt': 'so (String.index_opt "abc" \'a\')',
    'String.rindex': 'si (String.rindex "abca" \'a\')',
    'String.rindex_opt': 'so (String.rindex_opt "abc" \'z\')',
    'String.to_seq': 'String.of_seq (String.to_seq "abc")',
    'String.to_seqi': 'si (Seq.fold_left (fun a (i,c)->a+i+Char.code c) 0 (String.to_seqi "ab"))',
    'String.of_seq': "String.of_seq (List.to_seq ['x';'y'])",
    'String.create': 'si (Bytes.length (String.create 3))',
    'String.set': 'let b=Bytes.of_string "abc" in String.set b 1 \'Z\'; Bytes.to_string b',
    'String.blit': 'let b=Bytes.of_string "...." in String.blit "abc" 0 b 1 2; Bytes.to_string b',
    'String.copy': 'String.copy "abc"',
    'String.fill': 'let b=Bytes.of_string "abcd" in String.fill b 1 2 \'x\'; Bytes.to_string b',
    'String.unsafe_get': 'String.make 1 (String.unsafe_get "abc" 2)',
    'String.unsafe_set': 'let b=Bytes.of_string "abc" in String.unsafe_set b 0 \'z\'; Bytes.to_string b',
    'String.unsafe_blit': 'let b=Bytes.of_string "...." in String.unsafe_blit "abc" 0 b 1 2; Bytes.to_string b',
    'String.unsafe_fill': 'let b=Bytes.of_string "abcd" in String.unsafe_fill b 1 2 \'x\'; Bytes.to_string b',
    'String.get_utf_8_uchar': 'dec (String.get_utf_8_uchar "\\195\\169x" 0)',
    'String.is_valid_utf_8': 'sb (String.is_valid_utf_8 "\\195\\169") ^ sb (String.is_valid_utf_8 "\\195")',
    'String.get_utf_16be_uchar': 'dec (String.get_utf_16be_uchar "\\000\\233" 0)',
    'String.is_valid_utf_16be': 'sb (String.is_valid_utf_16be "\\000a")',
    'String.get_utf_16le_uchar': 'dec (String.get_utf_16le_uchar "\\233\\000" 0)',
    'String.is_valid_utf_16le': 'sb (String.is_valid_utf_16le "a\\000")',
    'String.uppercase_ascii': 'String.uppercase_ascii "hELLO world"',
    'String.lowercase_ascii': 'String.lowercase_ascii "hELLO world"',
    'String.capitalize_ascii': 'String.capitalize_ascii "hELLO world"',
    'String.uncapitalize_ascii': 'String.uncapitalize_ascii "hELLO world"',
    'String.uppercase': 'String.uppercase "hELLO world"',
    'String.lowercase': 'String.lowercase "hELLO world"',
    'String.capitalize': 'String.capitalize "hELLO world"',
    'String.uncapitalize': 'String.uncapitalize "hELLO world"',
    'Bytes.length': 'si (Bytes.length (Bytes.of_string "hello"))',
    'Bytes.get': 'String.make 1 (Bytes.get (Bytes.of_string "abc") 1)',
    'Bytes.set': 'let b=Bytes.of_string "abc" in Bytes.set b 1 \'Z\'; Bytes.to_string b',
    'Bytes.create': 'hexb (Bytes.create 3)',
    'Bytes.make': "Bytes.to_string (Bytes.make 3 'x')",
    'Bytes.init': 'Bytes.to_string (Bytes.init 4 (fun i->Char.chr (97+i)))',
    'Bytes.empty': '"["^Bytes.to_string Bytes.empty^"]"',
    'Bytes.copy': 'Bytes.to_string (Bytes.copy (Bytes.of_string "abc"))',
    'Bytes.of_string': 'Bytes.to_string (Bytes.of_string "abc")',
    'Bytes.to_string': 'Bytes.to_string (Bytes.of_string "abc")',
    'Bytes.sub': 'Bytes.to_string (Bytes.sub (Bytes.of_string "hello") 1 3)',
    'Bytes.sub_string': 'Bytes.sub_string (Bytes.of_string "hello") 1 3',
    'Bytes.extend': 'hexb (Bytes.extend (Bytes.of_string "ab") 1 2)',
    'Bytes.fill': 'let b=Bytes.of_string "abcd" in Bytes.fill b 1 2 \'x\'; Bytes.to_string b',
    'Bytes.blit': 'let b=Bytes.of_string "abcdef" in Bytes.blit b 0 b 2 4; Bytes.to_string b',
    'Bytes.blit_string': 'let b=Bytes.of_string "...." in Bytes.blit_string "abc" 0 b 1 2; Bytes.to_string b',
    'Bytes.concat': 'Bytes.to_string (Bytes.concat (Bytes.of_string "-") [Bytes.of_string "a";Bytes.of_string "b"])',
    'Bytes.cat': 'Bytes.to_string (Bytes.cat (Bytes.of_string "a") (Bytes.of_string "b"))',
    'Bytes.iter': 'let r=ref 0 in Bytes.iter (fun c->r:=!r+Char.code c) (Bytes.of_string "ab"); si !r',
    'Bytes.iteri': 'let r=ref 0 in Bytes.iteri (fun i c->r:=!r+i*Char.code c) (Bytes.of_string "abc"); si !r',
    'Bytes.map': 'Bytes.to_string (Bytes.map Char.uppercase_ascii (Bytes.of_string "aBc"))',
    'Bytes.mapi': 'Bytes.to_string (Bytes.mapi (fun i c->if i=1 then \'X\' else c) (Bytes.of_string "abc"))',
    'Bytes.fold_left': 'si (Bytes.fold_left (fun a c->a+Char.code c) 0 (Bytes.of_string "abc"))',
    'Bytes.fold_right': 'Bytes.fold_right (fun c a->String.make 1 c^a) (Bytes.of_string "abc") "!"',
    'Bytes.for_all': 'sb (Bytes.for_all (fun c->c<>\'z\') (Bytes.of_string "abc"))',
    'Bytes.exists': 'sb (Bytes.exists (fun c->c=\'b\') (Bytes.of_string "abc"))',
    'Bytes.trim': '"["^Bytes.to_string (Bytes.trim (Bytes.of_string "  hi \\t"))^"]"',
    'Bytes.escaped': 'Bytes.to_string (Bytes.escaped (Bytes.of_string "a\\n\\"b"))',
    'Bytes.index': 'si (Bytes.index (Bytes.of_string "abcabc") \'c\')',
    'Bytes.index_opt': 'so (Bytes.index_opt (Bytes.of_string "abcabc") \'z\')',
    'Bytes.rindex': 'si (Bytes.rindex (Bytes.of_string "abcabc") \'a\')',
    'Bytes.rindex_opt': 'so (Bytes.rindex_opt (Bytes.of_string "abcabc") \'b\')',
    'Bytes.index_from': 'si (Bytes.index_from (Bytes.of_string "abcabc") 2 \'b\')',
    'Bytes.index_from_opt': 'so (Bytes.index_from_opt (Bytes.of_string "abcabc") 6 \'b\')',
    'Bytes.rindex_from': 'si (Bytes.rindex_from (Bytes.of_string "abcabc") 4 \'b\')',
    'Bytes.rindex_from_opt': 'so (Bytes.rindex_from_opt (Bytes.of_string "abcabc") 2 \'c\')',
    'Bytes.contains': 'sb (Bytes.contains (Bytes.of_string "abcabc") \'b\')',
    'Bytes.contains_from': 'sb (Bytes.contains_from (Bytes.of_string "abcabc") 4 \'a\')',
    'Bytes.rcontains_from': 'sb (Bytes.rcontains_from (Bytes.of_string "abcabc") 2 \'c\')',
    'Bytes.compare': 'si (Bytes.compare (Bytes.of_string "b") (Bytes.of_string "a"))',
    'Bytes.equal': 'sb (Bytes.equal (Bytes.of_string "a") (Bytes.of_string "a"))',
    'Bytes.starts_with': 'sb (Bytes.starts_with ~prefix:(Bytes.of_string "Ab") (Bytes.of_string "Abc"))',
    'Bytes.ends_with': 'sb (Bytes.ends_with ~suffix:(Bytes.of_string "bc") (Bytes.of_string "Abc"))',
    'Bytes.unsafe_to_string': 'Bytes.unsafe_to_string (Bytes.of_string "abc")',
    'Bytes.unsafe_of_string': 'Bytes.to_string (Bytes.unsafe_of_string "abc")',
    'Bytes.split_on_char': 'String.concat "|" (List.map Bytes.to_string (Bytes.split_on_char \',\' (Bytes.of_string "a,,b,")))',
    'Bytes.to_seq': 'String.of_seq (Bytes.to_seq (Bytes.of_string "abc"))',
    'Bytes.to_seqi': 'si (Seq.fold_left (fun a (i,c)->a+i+Char.code c) 0 (Bytes.to_seqi (Bytes.of_string "ab")))',
    'Bytes.of_seq': "Bytes.to_string (Bytes.of_seq (List.to_seq ['x';'y']))",
    'Bytes.get_utf_8_uchar': 'dec (Bytes.get_utf_8_uchar (Bytes.of_string "\\195\\169x") 0)',
    'Bytes.set_utf_8_uchar': 'let b=Bytes.create 4 in let n=Bytes.set_utf_8_uchar b 0 (Uchar.of_int 233) in si n^":"^hexb b',
    'Bytes.is_valid_utf_8': 'sb (Bytes.is_valid_utf_8 (Bytes.of_string "\\195\\169"))',
    'Bytes.get_utf_16be_uchar': 'dec (Bytes.get_utf_16be_uchar (Bytes.of_string "\\000\\233") 0)',
    'Bytes.set_utf_16be_uchar': 'let b=Bytes.create 4 in let n=Bytes.set_utf_16be_uchar b 0 (Uchar.of_int 233) in si n^":"^hexb b',
    'Bytes.is_valid_utf_16be': 'sb (Bytes.is_valid_utf_16be (Bytes.of_string "\\000a"))',
    'Bytes.get_utf_16le_uchar': 'dec (Bytes.get_utf_16le_uchar (Bytes.of_string "\\233\\000") 0)',
    'Bytes.set_utf_16le_uchar': 'let b=Bytes.create 4 in let n=Bytes.set_utf_16le_uchar b 0 (Uchar.of_int 233) in si n^":"^hexb b',
    'Bytes.is_valid_utf_16le': 'sb (Bytes.is_valid_utf_16le (Bytes.of_string "a\\000"))',
    'Bytes.unsafe_get': 'String.make 1 (Bytes.unsafe_get (Bytes.of_string "abc") 2)',
    'Bytes.unsafe_set': 'let b=Bytes.of_string "abc" in Bytes.unsafe_set b 0 \'z\'; Bytes.to_string b',
    'Bytes.unsafe_blit': 'let b=Bytes.of_string "abcdef" in Bytes.unsafe_blit b 2 b 0 4; Bytes.to_string b',
    'Bytes.unsafe_blit_string': 'let b=Bytes.of_string "...." in Bytes.unsafe_blit_string "abc" 0 b 1 2; Bytes.to_string b',
    'Bytes.unsafe_fill': 'let b=Bytes.of_string "abcd" in Bytes.unsafe_fill b 1 2 \'x\'; Bytes.to_string b',
    'Bytes.uppercase': 'Bytes.to_string (Bytes.uppercase (Bytes.of_string "hELLO"))',
    'Bytes.lowercase': 'Bytes.to_string (Bytes.lowercase (Bytes.of_string "hELLO"))',
    'Bytes.capitalize': 'Bytes.to_string (Bytes.capitalize (Bytes.of_string "hELLO"))',
    'Bytes.uncapitalize': 'Bytes.to_string (Bytes.uncapitalize (Bytes.of_string "hELLO"))',
    'Bytes.uppercase_ascii': 'Bytes.to_string (Bytes.uppercase_ascii (Bytes.of_string "hELLO"))',
    'Bytes.lowercase_ascii': 'Bytes.to_string (Bytes.lowercase_ascii (Bytes.of_string "hELLO"))',
    'Bytes.capitalize_ascii': 'Bytes.to_string (Bytes.capitalize_ascii (Bytes.of_string "hELLO"))',
    'Bytes.uncapitalize_ascii': 'Bytes.to_string (Bytes.uncapitalize_ascii (Bytes.of_string "hELLO"))',
    'String.get_uint8': 'si (String.get_uint8 "\\001\\002\\003\\004\\005\\006\\007\\200" 7)',
    'String.get_int8': 'si (String.get_int8 "\\001\\002\\003\\004\\005\\006\\007\\200" 7)',
    'String.get_uint16_ne': 'si (String.get_uint16_ne "\\001\\002\\003\\004\\005\\006\\007\\200" 6)',
    'String.get_uint16_be': 'si (String.get_uint16_be "\\001\\002\\003\\004\\005\\006\\007\\200" 6)',
    'String.get_uint16_le': 'si (String.get_uint16_le "\\001\\002\\003\\004\\005\\006\\007\\200" 6)',
    'String.get_int16_ne': 'si (String.get_int16_ne "\\001\\002\\003\\004\\005\\006\\007\\200" 6)',
    'String.get_int16_be': 'si (String.get_int16_be "\\001\\002\\003\\004\\005\\006\\007\\200" 6)',
    'String.get_int16_le': 'si (String.get_int16_le "\\001\\002\\003\\004\\005\\006\\007\\200" 6)',
    'String.get_int32_ne': 'Int32.to_string (String.get_int32_ne "\\001\\002\\003\\004\\005\\006\\007\\200" 4)',
    'String.get_int64_ne': 'Int64.to_string (String.get_int64_ne "\\001\\002\\003\\004\\005\\006\\007\\200" 0)',
    'String.get_int32_be': 'Int32.to_string (String.get_int32_be "\\001\\002\\003\\004\\005\\006\\007\\200" 4)',
    'String.get_int64_be': 'Int64.to_string (String.get_int64_be "\\001\\002\\003\\004\\005\\006\\007\\200" 0)',
    'String.get_int32_le': 'Int32.to_string (String.get_int32_le "\\001\\002\\003\\004\\005\\006\\007\\200" 4)',
    'String.get_int64_le': 'Int64.to_string (String.get_int64_le "\\001\\002\\003\\004\\005\\006\\007\\200" 0)',
    'Bytes.get_uint8': 'si (Bytes.get_uint8 (Bytes.of_string "\\001\\002\\003\\004\\005\\006\\007\\200") 7)',
    'Bytes.get_int8': 'si (Bytes.get_int8 (Bytes.of_string "\\001\\002\\003\\004\\005\\006\\007\\200") 7)',
    'Bytes.get_uint16_ne': 'si (Bytes.get_uint16_ne (Bytes.of_string "\\001\\002\\003\\004\\005\\006\\007\\200") 6)',
    'Bytes.get_uint16_be': 'si (Bytes.get_uint16_be (Bytes.of_string "\\001\\002\\003\\004\\005\\006\\007\\200") 6)',
    'Bytes.get_uint16_le': 'si (Bytes.get_uint16_le (Bytes.of_string "\\001\\002\\003\\004\\005\\006\\007\\200") 6)',
    'Bytes.get_int16_ne': 'si (Bytes.get_int16_ne (Bytes.of_string "\\001\\002\\003\\004\\005\\006\\007\\200") 6)',
    'Bytes.get_int16_be': 'si (Bytes.get_int16_be (Bytes.of_string "\\001\\002\\003\\004\\005\\006\\007\\200") 6)',
    'Bytes.get_int16_le': 'si (Bytes.get_int16_le (Bytes.of_string "\\001\\002\\003\\004\\005\\006\\007\\200") 6)',
    'Bytes.get_int32_ne': 'Int32.to_string (Bytes.get_int32_ne (Bytes.of_string "\\001\\002\\003\\004\\005\\006\\007\\200") 4)',
    'Bytes.get_int64_ne': 'Int64.to_string (Bytes.get_int64_ne (Bytes.of_string "\\001\\002\\003\\004\\005\\006\\007\\200") 0)',
    'Bytes.get_int32_be': 'Int32.to_string (Bytes.get_int32_be (Bytes.of_string "\\001\\002\\003\\004\\005\\006\\007\\200") 4)',
    'Bytes.get_int64_be': 'Int64.to_string (Bytes.get_int64_be (Bytes.of_string "\\001\\002\\003\\004\\005\\006\\007\\200") 0)',
    'Bytes.get_int32_le': 'Int32.to_string (Bytes.get_int32_le (Bytes.of_string "\\001\\002\\003\\004\\005\\006\\007\\200") 4)',
    'Bytes.get_int64_le': 'Int64.to_string (Bytes.get_int64_le (Bytes.of_string "\\001\\002\\003\\004\\005\\006\\007\\200") 0)',
    'Bytes.set_uint8': 'let b=Bytes.create 2 in Bytes.set_uint8 b 0 300; hexb b',
    'Bytes.set_int8': 'let b=Bytes.create 2 in Bytes.set_int8 b 0 (-2); hexb b',
    'Bytes.set_uint16_ne': 'let b=Bytes.create 3 in Bytes.set_uint16_ne b 0 4660; hexb b',
    'Bytes.set_uint16_be': 'let b=Bytes.create 3 in Bytes.set_uint16_be b 0 4660; hexb b',
    'Bytes.set_uint16_le': 'let b=Bytes.create 3 in Bytes.set_uint16_le b 0 4660; hexb b',
    'Bytes.set_int16_ne': 'let b=Bytes.create 3 in Bytes.set_int16_ne b 0 (-2); hexb b',
    'Bytes.set_int16_be': 'let b=Bytes.create 3 in Bytes.set_int16_be b 0 (-2); hexb b',
    'Bytes.set_int16_le': 'let b=Bytes.create 3 in Bytes.set_int16_le b 0 (-2); hexb b',
    'Bytes.set_int32_ne': 'let b=Bytes.create 5 in Bytes.set_int32_ne b 0 305419896l; hexb b',
    'Bytes.set_int64_ne': 'let b=Bytes.create 9 in Bytes.set_int64_ne b 0 72623859790382856L; hexb b',
    'Bytes.set_int32_be': 'let b=Bytes.create 5 in Bytes.set_int32_be b 0 305419896l; hexb b',
    'Bytes.set_int64_be': 'let b=Bytes.create 9 in Bytes.set_int64_be b 0 72623859790382856L; hexb b',
    'Bytes.set_int32_le': 'let b=Bytes.create 5 in Bytes.set_int32_le b 0 305419896l; hexb b',
    'Bytes.set_int64_le': 'let b=Bytes.create 9 in Bytes.set_int64_le b 0 72623859790382856L; hexb b',
    'Array.length': 'si (Array.length [|1;2;3|])',
    'Array.get': 'si (Array.get [|4;5|] 1)',
    'Array.set': 'let a=[|1;2|] in Array.set a 0 9; sa a',
    'Array.make': 'sa (Array.make 3 7)',
    'Array.create': 'sa (Array.create 2 7)',
    'Array.create_float': 'let a=Array.create_float 2 in a.(0)<-1.5; si (Array.length a)^string_of_float a.(0)',
    'Array.make_float': 'let a=Array.make_float 1 in a.(0)<-2.5; sf a',
    'Array.init': 'sa (Array.init 4 (fun i->i*i))',
    'Array.make_matrix': 'let m=Array.make_matrix 2 3 5 in m.(1).(2)<-9; sa m.(0)^sa m.(1)',
    'Array.create_matrix': 'sa (Array.create_matrix 1 2 3).(0)',
    'Array.append': 'sa (Array.append [|1|] [|2;3|])',
    'Array.concat': 'sa (Array.concat [[|1|];[||];[|2;3|]])',
    'Array.sub': 'sa (Array.sub [|1;2;3;4|] 1 2)',
    'Array.copy': 'let a=[|1;2|] in let b=Array.copy a in b.(0)<-9; sa a^sa b',
    'Array.fill': 'let a=[|1;2;3;4|] in Array.fill a 1 2 9; sa a',
    'Array.blit': 'let a=[|1;2;3;4;5|] in Array.blit a 0 a 2 3; sa a',
    'Array.to_list': 'sl (Array.to_list [|1;2|])',
    'Array.of_list': 'sa (Array.of_list [1;2;3])',
    'Array.iter': 'let r=ref 0 in Array.iter (fun x->r:=!r+x) [|1;2;3|]; si !r',
    'Array.iteri': 'let r=ref 0 in Array.iteri (fun i x->r:=!r+i*x) [|1;2;3|]; si !r',
    'Array.map': 'sa (Array.map (fun x->x+1) [|1;2|])',
    'Array.mapi': 'sa (Array.mapi (fun i x->i+x) [|10;10|])',
    'Array.fold_left': 'si (Array.fold_left (+) 0 [|1;2;3|])',
    'Array.fold_left_map': 'let a,b=Array.fold_left_map (fun a x->(a+x,a)) 0 [|1;2;3|] in si a^sa b',
    'Array.fold_right': 'si (Array.fold_right (-) [|1;2;3|] 0)',
    'Array.iter2': 'let r=ref 0 in Array.iter2 (fun a b->r:=!r+a*b) [|1;2|] [|3;4|]; si !r',
    'Array.map2': 'sa (Array.map2 (+) [|1;2|] [|3;4|])',
    'Array.for_all': 'sb (Array.for_all (fun x->x>0) [|1;2|])',
    'Array.exists': 'sb (Array.exists (fun x->x>1) [|1;2|])',
    'Array.for_all2': 'sb (Array.for_all2 (<) [|1;2|] [|3;4|])',
    'Array.exists2': 'sb (Array.exists2 (=) [|1;2|] [|3;2|])',
    'Array.mem': 'sb (Array.mem "b" [|"a";"b"|])',
    'Array.memq': 'let s="b" in sb (Array.memq s [|"a";s|])',
    'Array.find_opt': 'so (Array.find_opt (fun x->x>1) [|1;2;3|])',
    'Array.find_map': 'so (Array.find_map (fun x->if x>1 then Some (x*10) else None) [|1;2|])',
    'Array.split': 'let a,b=Array.split [|(1,"a");(2,"b")|] in sa a^String.concat "" (Array.to_list b)',
    'Array.combine': 'let a=Array.combine [|1;2|] [|3;4|] in si (fst a.(1))^si (snd a.(1))',
    'Array.sort': 'let a=[|5;1;4;1;3;9;2;6|] in Array.sort compare a; sa a',
    'Array.stable_sort': 'let a=[|(1,"a");(0,"b");(1,"c");(0,"d")|] in Array.stable_sort (fun x y->compare (fst x)(fst y)) a; String.concat "" (Array.to_list (Array.map snd a))',
    'Array.fast_sort': 'let a=[|5;1;4;3|] in Array.fast_sort compare a; sa a',
    'Array.to_seq': 'sl (List.of_seq (Array.to_seq [|1;2|]))',
    'Array.to_seqi': 'si (Seq.fold_left (fun a (i,x)->a+i*x) 0 (Array.to_seqi [|5;6;7|]))',
    'Array.of_seq': 'sa (Array.of_seq (List.to_seq [1;2;3]))',
    'Array.unsafe_get': 'si (Array.unsafe_get [|4;5|] 1)',
    'Array.unsafe_set': 'let a=[|1;2|] in Array.unsafe_set a 0 9; sa a',
    'Array.Floatarray.create': 'si (Array.Floatarray.length (Array.Floatarray.create 3))',
    'Array.Floatarray.length': 'si (Array.Floatarray.length (Array.Floatarray.create 2))',
    'Array.Floatarray.get': 'let a=Array.Floatarray.create 2 in Array.Floatarray.set a 1 2.5; string_of_float (Array.Floatarray.get a 1)',
    'Array.Floatarray.set': 'let a=Array.Floatarray.create 1 in Array.Floatarray.set a 0 1.5; string_of_float (Array.Floatarray.get a 0)',
    'Array.Floatarray.unsafe_get': 'let a=Array.Floatarray.create 1 in Array.Floatarray.set a 0 4.5; string_of_float (Array.Floatarray.unsafe_get a 0)',
    'Array.Floatarray.unsafe_set': 'let a=Array.Floatarray.create 1 in Array.Floatarray.unsafe_set a 0 3.5; string_of_float (Array.Floatarray.get a 0)',
    'Buffer.create': 'si (Buffer.length (Buffer.create 4))',
    'Buffer.contents': 'let b=Buffer.create 2 in Buffer.add_string b "hello"; Buffer.contents b',
    'Buffer.to_bytes': 'let b=Buffer.create 2 in Buffer.add_string b "hi"; Bytes.to_string (Buffer.to_bytes b)',
    'Buffer.sub': 'let b=Buffer.create 2 in Buffer.add_string b "hello"; Buffer.sub b 1 3',
    'Buffer.blit': 'let b=Buffer.create 2 in Buffer.add_string b "hello"; let d=Bytes.of_string "...." in Buffer.blit b 1 d 1 2; Bytes.to_string d',
    'Buffer.nth': 'let b=Buffer.create 2 in Buffer.add_string b "abc"; String.make 1 (Buffer.nth b 1)',
    'Buffer.length': 'let b=Buffer.create 2 in Buffer.add_string b "abc"; si (Buffer.length b)',
    'Buffer.clear': 'let b=Buffer.create 2 in Buffer.add_string b "abc"; Buffer.clear b; Buffer.add_char b \'x\'; Buffer.contents b',
    'Buffer.reset': 'let b=Buffer.create 2 in Buffer.add_string b "abcdefghij"; Buffer.reset b; Buffer.add_char b \'x\'; Buffer.contents b',
    'Buffer.output_buffer': 'let b=Buffer.create 2 in Buffer.add_string b "OUT"; Buffer.output_buffer stdout b; "done"',
    'Buffer.truncate': 'let b=Buffer.create 2 in Buffer.add_string b "hello"; Buffer.truncate b 2; Buffer.contents b',
    'Buffer.add_char': "let b=Buffer.create 1 in Buffer.add_char b 'a'; Buffer.add_char b 'b'; Buffer.contents b",
    'Buffer.add_utf_8_uchar': 'let b=Buffer.create 1 in Buffer.add_utf_8_uchar b (Uchar.of_int 233); hexb (Buffer.to_bytes b)',
    'Buffer.add_utf_16le_uchar': 'let b=Buffer.create 1 in Buffer.add_utf_16le_uchar b (Uchar.of_int 233); hexb (Buffer.to_bytes b)',
    'Buffer.add_utf_16be_uchar': 'let b=Buffer.create 1 in Buffer.add_utf_16be_uchar b (Uchar.of_int 233); hexb (Buffer.to_bytes b)',
    'Buffer.add_string': 'let b=Buffer.create 1 in Buffer.add_string b "hello world"; Buffer.contents b',
    'Buffer.add_bytes': 'let b=Buffer.create 1 in Buffer.add_bytes b (Bytes.of_string "hi"); Buffer.contents b',
    'Buffer.add_substring': 'let b=Buffer.create 1 in Buffer.add_substring b "hello" 1 3; Buffer.contents b',
    'Buffer.add_subbytes': 'let b=Buffer.create 1 in Buffer.add_subbytes b (Bytes.of_string "hello") 1 3; Buffer.contents b',
    'Buffer.add_substitute': 'let b=Buffer.create 1 in Buffer.add_substitute b (fun s->"<"^s^">") "a $(x) b $y"; Buffer.contents b',
    'Buffer.add_buffer': 'let a=Buffer.create 1 and b=Buffer.create 1 in Buffer.add_string a "hi"; Buffer.add_buffer b a; Buffer.contents b',
    'Buffer.add_channel': "let b=Buffer.create 1 in Buffer.add_channel b stdin 0; Buffer.add_char b 'x'; Buffer.contents b",
    'Buffer.to_seq': 'let b=Buffer.create 1 in Buffer.add_string b "abc"; String.of_seq (Buffer.to_seq b)',
    'Buffer.to_seqi': 'let b=Buffer.create 1 in Buffer.add_string b "ab"; si (Seq.fold_left (fun a (i,c)->a+i+Char.code c) 0 (Buffer.to_seqi b))',
    'Buffer.add_seq': "let b=Buffer.create 1 in Buffer.add_seq b (List.to_seq ['x';'y']); Buffer.contents b",
    'Buffer.of_seq': "Buffer.contents (Buffer.of_seq (List.to_seq ['x';'y']))",
    'Buffer.add_uint8': 'let b=Buffer.create 1 in Buffer.add_uint8 b 300; hexb (Buffer.to_bytes b)',
    'Buffer.add_int8': 'let b=Buffer.create 1 in Buffer.add_int8 b (-2); hexb (Buffer.to_bytes b)',
    'Buffer.add_uint16_ne': 'let b=Buffer.create 1 in Buffer.add_uint16_ne b 4660; hexb (Buffer.to_bytes b)',
    'Buffer.add_uint16_be': 'let b=Buffer.create 1 in Buffer.add_uint16_be b 4660; hexb (Buffer.to_bytes b)',
    'Buffer.add_uint16_le': 'let b=Buffer.create 1 in Buffer.add_uint16_le b 4660; hexb (Buffer.to_bytes b)',
    'Buffer.add_int16_ne': 'let b=Buffer.create 1 in Buffer.add_int16_ne b (-2); hexb (Buffer.to_bytes b)',
    'Buffer.add_int16_be': 'let b=Buffer.create 1 in Buffer.add_int16_be b (-2); hexb (Buffer.to_bytes b)',
    'Buffer.add_int16_le': 'let b=Buffer.create 1 in Buffer.add_int16_le b (-2); hexb (Buffer.to_bytes b)',
    'Buffer.add_int32_ne': 'let b=Buffer.create 1 in Buffer.add_int32_ne b 305419896l; hexb (Buffer.to_bytes b)',
    'Buffer.add_int64_ne': 'let b=Buffer.create 1 in Buffer.add_int64_ne b 72623859790382856L; hexb (Buffer.to_bytes b)',
    'Buffer.add_int32_be': 'let b=Buffer.create 1 in Buffer.add_int32_be b 305419896l; hexb (Buffer.to_bytes b)',
    'Buffer.add_int64_be': 'let b=Buffer.create 1 in Buffer.add_int64_be b 72623859790382856L; hexb (Buffer.to_bytes b)',
    'Buffer.add_int32_le': 'let b=Buffer.create 1 in Buffer.add_int32_le b 305419896l; hexb (Buffer.to_bytes b)',
    'Buffer.add_int64_le': 'let b=Buffer.create 1 in Buffer.add_int64_le b 72623859790382856L; hexb (Buffer.to_bytes b)',
    # Map (module type S, run as SweepMap = Map.Make (Int) on the
    # sweep_map / sweep_map2 fixtures in HEADER: keys 1,2,3,5,7,8,9
    # with value = key*10, and an overlapping 0,3,4,9,10, so merge,
    # union and split all meet real conflicts and gaps). A case that
    # must also raise prints its normal result first, then lets the
    # exception reach run's handler, which puts both on one line.
    "Map.empty": "smp SweepMap.empty ^ si (SweepMap.cardinal SweepMap.empty)",
    "Map.is_empty": "sb (SweepMap.is_empty SweepMap.empty) ^ \"/\" ^ sb (SweepMap.is_empty sweep_map)",
    "Map.mem": "sb (SweepMap.mem 7 sweep_map) ^ \"/\" ^ sb (SweepMap.mem 4 sweep_map) ^ \"/\" ^ sb (SweepMap.mem 1 SweepMap.empty)",
    "Map.add": "let m = SweepMap.add 4 40 (SweepMap.add 3 33 sweep_map) in smp m ^ \" old=\" ^ si (SweepMap.find 3 sweep_map)",
    "Map.update": "smp (SweepMap.update 7 (fun _ -> None) (SweepMap.update 4 (fun o -> match o with Some _ -> Some (-1) | None -> Some 44) (SweepMap.update 3 (fun o -> match o with Some v -> Some (v + 1) | None -> None) sweep_map)))",
    "Map.singleton": "smp (SweepMap.singleton 42 420) ^ si (SweepMap.cardinal (SweepMap.singleton 42 420))",
    "Map.remove": "smp (SweepMap.remove 4 (SweepMap.remove 1 (SweepMap.remove 9 sweep_map))) ^ \" old=\" ^ si (SweepMap.cardinal sweep_map)",
    "Map.merge": "smp (SweepMap.merge (fun k a b -> match a, b with Some x, Some y -> Some (x + y) | Some x, None -> if k mod 2 = 0 then Some x else None | None, Some y -> Some (y + 1) | None, None -> None) sweep_map sweep_map2)",
    "Map.union": "smp (SweepMap.union (fun k a b -> if k = 9 then None else Some (a + b + k)) sweep_map sweep_map2)",
    "Map.compare": "si (SweepMap.compare compare sweep_map sweep_map) ^ \"/\" ^ si (SweepMap.compare compare sweep_map sweep_map2) ^ \"/\" ^ si (SweepMap.compare compare sweep_map2 sweep_map) ^ \"/\" ^ si (SweepMap.compare compare (SweepMap.add 3 31 sweep_map) sweep_map) ^ \"/\" ^ si (SweepMap.compare compare SweepMap.empty sweep_map)",
    "Map.equal": "sb (SweepMap.equal (=) sweep_map (SweepMap.of_seq (SweepMap.to_rev_seq sweep_map))) ^ \"/\" ^ sb (SweepMap.equal (=) sweep_map sweep_map2) ^ \"/\" ^ sb (SweepMap.equal (fun a b -> a / 10 = b / 10) sweep_map (SweepMap.add 3 39 sweep_map))",
    "Map.iter": "let r = ref \"\" in SweepMap.iter (fun k v -> r := !r ^ si k ^ \":\" ^ si v ^ \",\") sweep_map; !r",
    "Map.fold": "SweepMap.fold (fun k v a -> a ^ si k ^ \":\" ^ si v ^ \",\") sweep_map \"<\" ^ \">\"",
    "Map.for_all": "sb (SweepMap.for_all (fun k v -> v = k * 10) sweep_map) ^ \"/\" ^ sb (SweepMap.for_all (fun k _ -> k < 9) sweep_map) ^ \"/\" ^ sb (SweepMap.for_all (fun _ _ -> false) SweepMap.empty)",
    "Map.exists": "sb (SweepMap.exists (fun k v -> k = 7 && v = 70) sweep_map) ^ \"/\" ^ sb (SweepMap.exists (fun k _ -> k = 4) sweep_map)",
    "Map.filter": "smp (SweepMap.filter (fun k v -> k mod 2 = 1 && v > 20) sweep_map)",
    "Map.filter_map": "smp (SweepMap.filter_map (fun k v -> if k mod 2 = 0 then Some (v / 10 + k) else None) sweep_map)",
    "Map.partition": "let a, b = SweepMap.partition (fun k _ -> k mod 2 = 0) sweep_map in smp a ^ smp b",
    "Map.cardinal": "si (SweepMap.cardinal sweep_map) ^ \"/\" ^ si (SweepMap.cardinal SweepMap.empty) ^ \"/\" ^ si (SweepMap.cardinal (SweepMap.add 3 33 sweep_map))",
    "Map.bindings": "sbindings (SweepMap.bindings sweep_map2)",
    "Map.min_binding": "print_string (spair (SweepMap.min_binding sweep_map) ^ \"/\"); spair (SweepMap.min_binding SweepMap.empty)",
    "Map.min_binding_opt": "spairopt (SweepMap.min_binding_opt sweep_map2) ^ \"/\" ^ spairopt (SweepMap.min_binding_opt SweepMap.empty)",
    "Map.max_binding": "print_string (spair (SweepMap.max_binding sweep_map) ^ \"/\"); spair (SweepMap.max_binding SweepMap.empty)",
    "Map.max_binding_opt": "spairopt (SweepMap.max_binding_opt sweep_map2) ^ \"/\" ^ spairopt (SweepMap.max_binding_opt SweepMap.empty)",
    # choose needs no special care: the official source both sides
    # run defines it as min_binding, so the choice is deterministic
    # even where the .mli only promises an arbitrary binding.
    "Map.choose": "spair (SweepMap.choose sweep_map) ^ \"/\" ^ spair (SweepMap.choose (SweepMap.remove 5 sweep_map)) ^ \"/\" ^ spair (SweepMap.choose (SweepMap.singleton 42 420))",
    "Map.choose_opt": "spairopt (SweepMap.choose_opt sweep_map2) ^ \"/\" ^ spairopt (SweepMap.choose_opt SweepMap.empty)",
    "Map.split": "let l, o, r = SweepMap.split 5 sweep_map in let l2, o2, r2 = SweepMap.split 4 sweep_map in smp l ^ so o ^ smp r ^ \"|\" ^ smp l2 ^ so o2 ^ smp r2",
    "Map.find": "print_string (si (SweepMap.find 7 sweep_map) ^ \"/\" ^ si (SweepMap.find 1 sweep_map) ^ \"/\"); si (SweepMap.find 4 sweep_map)",
    "Map.find_opt": "so (SweepMap.find_opt 8 sweep_map) ^ \"/\" ^ so (SweepMap.find_opt 6 sweep_map)",
    "Map.find_first": "print_string (spair (SweepMap.find_first (fun k -> k >= 4) sweep_map) ^ \"/\"); spair (SweepMap.find_first (fun k -> k > 100) sweep_map)",
    "Map.find_first_opt": "spairopt (SweepMap.find_first_opt (fun k -> k >= 9) sweep_map) ^ \"/\" ^ spairopt (SweepMap.find_first_opt (fun k -> k > 100) sweep_map)",
    "Map.find_last": "print_string (spair (SweepMap.find_last (fun k -> k <= 6) sweep_map) ^ \"/\"); spair (SweepMap.find_last (fun k -> k < 0) sweep_map)",
    "Map.find_last_opt": "spairopt (SweepMap.find_last_opt (fun k -> k <= 1) sweep_map) ^ \"/\" ^ spairopt (SweepMap.find_last_opt (fun k -> k < 0) sweep_map)",
    "Map.map": "smp (SweepMap.map (fun v -> v + 1) sweep_map)",
    "Map.mapi": "smp (SweepMap.mapi (fun k v -> k * 1000 + v) sweep_map)",
    "Map.to_seq": "sbindings (List.of_seq (SweepMap.to_seq sweep_map))",
    "Map.to_rev_seq": "sbindings (List.of_seq (SweepMap.to_rev_seq sweep_map))",
    "Map.to_seq_from": "sbindings (List.of_seq (SweepMap.to_seq_from 4 sweep_map)) ^ \"|\" ^ sbindings (List.of_seq (SweepMap.to_seq_from 9 sweep_map)) ^ \"|\" ^ sbindings (List.of_seq (SweepMap.to_seq_from 100 sweep_map))",
    "Map.add_seq": "smp (SweepMap.add_seq (List.to_seq [(4, 40); (3, 33); (11, 110); (4, 44)]) sweep_map)",
    "Map.of_seq": "smp (SweepMap.of_seq (List.to_seq [(5, 50); (1, 10); (5, 55); (-2, 20)]))",
    # Set (module type S, run as SweepSet = Set.Make (Int) on
    # sweep_set = 1,2,3,5,7,8,9 and sweep_set2 = 0,3,4,9,10).
    "Set.empty": "sst SweepSet.empty ^ si (SweepSet.cardinal SweepSet.empty)",
    "Set.is_empty": "sb (SweepSet.is_empty SweepSet.empty) ^ \"/\" ^ sb (SweepSet.is_empty sweep_set)",
    "Set.mem": "sb (SweepSet.mem 7 sweep_set) ^ \"/\" ^ sb (SweepSet.mem 4 sweep_set) ^ \"/\" ^ sb (SweepSet.mem 1 SweepSet.empty)",
    "Set.add": "let s = SweepSet.add 4 (SweepSet.add 3 sweep_set) in sst s ^ \" old=\" ^ si (SweepSet.cardinal sweep_set)",
    "Set.singleton": "sst (SweepSet.singleton 42) ^ si (SweepSet.cardinal (SweepSet.singleton 42))",
    "Set.remove": "sst (SweepSet.remove 4 (SweepSet.remove 1 (SweepSet.remove 9 sweep_set))) ^ \" old=\" ^ si (SweepSet.cardinal sweep_set)",
    "Set.union": "sst (SweepSet.union sweep_set sweep_set2)",
    "Set.inter": "sst (SweepSet.inter sweep_set sweep_set2) ^ sst (SweepSet.inter sweep_set (SweepSet.of_list [100; 200]))",
    "Set.disjoint": "sb (SweepSet.disjoint sweep_set sweep_set2) ^ \"/\" ^ sb (SweepSet.disjoint sweep_set (SweepSet.of_list [0; 4; 6])) ^ \"/\" ^ sb (SweepSet.disjoint SweepSet.empty sweep_set)",
    "Set.diff": "sst (SweepSet.diff sweep_set sweep_set2) ^ sst (SweepSet.diff sweep_set2 sweep_set)",
    "Set.compare": "si (SweepSet.compare sweep_set sweep_set) ^ \"/\" ^ si (SweepSet.compare sweep_set sweep_set2) ^ \"/\" ^ si (SweepSet.compare sweep_set2 sweep_set) ^ \"/\" ^ si (SweepSet.compare (SweepSet.remove 9 sweep_set) sweep_set) ^ \"/\" ^ si (SweepSet.compare SweepSet.empty sweep_set)",
    "Set.equal": "sb (SweepSet.equal sweep_set (SweepSet.of_seq (SweepSet.to_rev_seq sweep_set))) ^ \"/\" ^ sb (SweepSet.equal sweep_set sweep_set2) ^ \"/\" ^ sb (SweepSet.equal (SweepSet.add 3 sweep_set) sweep_set)",
    "Set.subset": "sb (SweepSet.subset (SweepSet.inter sweep_set sweep_set2) sweep_set) ^ \"/\" ^ sb (SweepSet.subset sweep_set sweep_set2) ^ \"/\" ^ sb (SweepSet.subset sweep_set sweep_set) ^ \"/\" ^ sb (SweepSet.subset SweepSet.empty sweep_set)",
    "Set.iter": "let r = ref \"\" in SweepSet.iter (fun x -> r := !r ^ si x ^ \",\") sweep_set; !r",
    # map and filter_map divide by two on purpose: distinct elements
    # collide, so the cardinal proves the rebuild deduplicates.
    "Set.map": "sst (SweepSet.map (fun x -> x / 2) sweep_set) ^ sst (SweepSet.map (fun x -> -x) sweep_set2)",
    "Set.fold": "SweepSet.fold (fun x a -> a ^ si x ^ \",\") sweep_set \"<\" ^ \">\"",
    "Set.for_all": "sb (SweepSet.for_all (fun x -> x > 0) sweep_set) ^ \"/\" ^ sb (SweepSet.for_all (fun x -> x < 9) sweep_set) ^ \"/\" ^ sb (SweepSet.for_all (fun _ -> false) SweepSet.empty)",
    "Set.exists": "sb (SweepSet.exists (fun x -> x = 7) sweep_set) ^ \"/\" ^ sb (SweepSet.exists (fun x -> x = 4) sweep_set)",
    "Set.filter": "sst (SweepSet.filter (fun x -> x mod 2 = 1 && x > 2) sweep_set)",
    "Set.filter_map": "sst (SweepSet.filter_map (fun x -> if x > 2 then Some (x / 2) else None) sweep_set)",
    "Set.partition": "let a, b = SweepSet.partition (fun x -> x mod 2 = 0) sweep_set in sst a ^ sst b",
    "Set.cardinal": "si (SweepSet.cardinal sweep_set) ^ \"/\" ^ si (SweepSet.cardinal SweepSet.empty) ^ \"/\" ^ si (SweepSet.cardinal (SweepSet.add 3 sweep_set))",
    "Set.elements": "sl (SweepSet.elements sweep_set2)",
    "Set.min_elt": "print_string (si (SweepSet.min_elt sweep_set) ^ \"/\"); si (SweepSet.min_elt SweepSet.empty)",
    "Set.min_elt_opt": "so (SweepSet.min_elt_opt sweep_set2) ^ \"/\" ^ so (SweepSet.min_elt_opt SweepSet.empty)",
    "Set.max_elt": "print_string (si (SweepSet.max_elt sweep_set) ^ \"/\"); si (SweepSet.max_elt SweepSet.empty)",
    "Set.max_elt_opt": "so (SweepSet.max_elt_opt sweep_set2) ^ \"/\" ^ so (SweepSet.max_elt_opt SweepSet.empty)",
    "Set.choose": "si (SweepSet.choose sweep_set) ^ \"/\" ^ si (SweepSet.choose (SweepSet.remove 5 sweep_set)) ^ \"/\" ^ si (SweepSet.choose (SweepSet.singleton 42))",
    "Set.choose_opt": "so (SweepSet.choose_opt sweep_set2) ^ \"/\" ^ so (SweepSet.choose_opt SweepSet.empty)",
    "Set.split": "let l, p, r = SweepSet.split 5 sweep_set in let l2, p2, r2 = SweepSet.split 4 sweep_set in sst l ^ sb p ^ sst r ^ \"|\" ^ sst l2 ^ sb p2 ^ sst r2",
    "Set.find": "print_string (si (SweepSet.find 7 sweep_set) ^ \"/\" ^ si (SweepSet.find 1 sweep_set) ^ \"/\"); si (SweepSet.find 4 sweep_set)",
    "Set.find_opt": "so (SweepSet.find_opt 8 sweep_set) ^ \"/\" ^ so (SweepSet.find_opt 6 sweep_set)",
    "Set.find_first": "print_string (si (SweepSet.find_first (fun x -> x >= 4) sweep_set) ^ \"/\"); si (SweepSet.find_first (fun x -> x > 100) sweep_set)",
    "Set.find_first_opt": "so (SweepSet.find_first_opt (fun x -> x >= 9) sweep_set) ^ \"/\" ^ so (SweepSet.find_first_opt (fun x -> x > 100) sweep_set)",
    "Set.find_last": "print_string (si (SweepSet.find_last (fun x -> x <= 6) sweep_set) ^ \"/\"); si (SweepSet.find_last (fun x -> x < 0) sweep_set)",
    "Set.find_last_opt": "so (SweepSet.find_last_opt (fun x -> x <= 1) sweep_set) ^ \"/\" ^ so (SweepSet.find_last_opt (fun x -> x < 0) sweep_set)",
    "Set.of_list": "sst (SweepSet.of_list [5; 1; 5; (-2); 1; 9])",
    "Set.to_seq_from": "sl (List.of_seq (SweepSet.to_seq_from 4 sweep_set)) ^ \"|\" ^ sl (List.of_seq (SweepSet.to_seq_from 9 sweep_set)) ^ \"|\" ^ sl (List.of_seq (SweepSet.to_seq_from 100 sweep_set))",
    "Set.to_seq": "sl (List.of_seq (SweepSet.to_seq sweep_set))",
    "Set.to_rev_seq": "sl (List.of_seq (SweepSet.to_rev_seq sweep_set))",
    "Set.add_seq": "sst (SweepSet.add_seq (List.to_seq [4; 3; 11; 4]) sweep_set)",
    "Set.of_seq": "sst (SweepSet.of_seq (List.to_seq [5; 1; 5; (-2)]))",
    # Random. Every case seeds itself first, so cases cannot
    # contaminate each other through the default state, and every
    # draw is bound with let before any string gets built: the
    # evaluation order of ^ operands is unspecified, so draws
    # written inline in a concatenation could legitimately come
    # out in a different order on the two compilers. Sequences go
    # through sdraws for the same reason (List.init calls its
    # function back to front). The entropy-seeded entry points
    # check ranges only, never values.
    #
    # Random.init also draws from the default state first, before
    # seeding. It is the first case in run order to touch that
    # state -- the Hashtbl cases before it only use their private
    # Random.State -- so those two values pin the vendored default
    # seed array. A future case placed before this one that draws
    # from the default generator would break that, loudly.
    "Random.init": "let d1 = Random.bits () in let d2 = Random.int 1000 in Random.init 42; let a = sdraws 6 (fun () -> Random.int 1000) in Random.init 42; let b = sdraws 6 (fun () -> Random.int 1000) in Random.init (-12345); let c = sdraws 4 (fun () -> Random.int 100) in Random.init 0; let e = sdraws 4 (fun () -> Random.int 100) in si d1 ^ \"/\" ^ si d2 ^ \"|\" ^ sl a ^ sl b ^ sl c ^ sl e",
    # The empty seed array becomes [|0|] in the official source, so
    # the second and third sequences have to agree; the hundred-
    # element seed runs past the 55-word state.
    "Random.full_init": "Random.full_init [|1; 2; 3|]; let a = sdraws 5 (fun () -> Random.int 1000) in Random.full_init [||]; let b = sdraws 5 (fun () -> Random.int 1000) in Random.full_init [|0|]; let c = sdraws 5 (fun () -> Random.int 1000) in Random.full_init (Array.init 100 (fun i -> i * 7 - 50)); let d = sdraws 5 (fun () -> Random.int 1000) in sl a ^ sl b ^ sl c ^ sl d",
    "Random.self_init": "Random.self_init (); let xs = sdraws 100 (fun () -> Random.int 1000) in let b = Random.bits () in let f = Random.float 1. in let i32 = Random.int32 100l in let i64 = Random.int64 100L in sb (List.for_all (fun x -> x >= 0 && x < 1000) xs) ^ \"/\" ^ sb (b >= 0 && b < 1073741824) ^ \"/\" ^ sb (f >= 0. && f <= 1.) ^ \"/\" ^ sb (i32 >= 0l && i32 < 100l) ^ \"/\" ^ sb (i64 >= 0L && i64 < 100L)",
    "Random.bits": "Random.init 42; let a = sdraws 8 (fun () -> Random.bits ()) in sl a ^ sb (List.for_all (fun x -> x >= 0 && x < 1073741824) a)",
    # The exceptions are part of the sample, and the draw after
    # them proves a refused bound does not advance the state.
    "Random.int": "Random.init 42; let a = sdraws 6 (fun () -> Random.int 100) in let b = Random.int 1 in let c = Random.int 0x3FFFFFFF in let e1 = sinvalid (fun () -> si (Random.int 0)) in let e2 = sinvalid (fun () -> si (Random.int (-5))) in let e3 = sinvalid (fun () -> si (Random.int 0x40000000)) in let d = Random.int 100 in sl a ^ si b ^ \"/\" ^ si c ^ \"|\" ^ e1 ^ \",\" ^ e2 ^ \",\" ^ e3 ^ \"|\" ^ si d",
    # Bounds chosen around the source's branches: plain intaux up
    # to 0x3FFFFFFF, the 31-bit path up to 0x7FFFFFFF, and the
    # 62-bit path past it, max_int included.
    "Random.full_int": "Random.init 42; let a = Random.full_int 100 in let b = Random.full_int 0x3FFFFFFF in let c = Random.full_int 0x40000000 in let d = Random.full_int 0x7FFFFFFF in let e = Random.full_int 0x80000000 in let f = Random.full_int 5000000000 in let g = Random.full_int max_int in let h = Random.full_int 1 in let e1 = sinvalid (fun () -> si (Random.full_int 0)) in let e2 = sinvalid (fun () -> si (Random.full_int (-1))) in let i = Random.full_int max_int in sl [a; b; c; d; e; f; g; h; i] ^ \"|\" ^ e1 ^ \",\" ^ e2",
    "Random.int32": "Random.init 42; let a = sdraws 4 (fun () -> Random.int32 1000l) in let b = Random.int32 1l in let c = Random.int32 Int32.max_int in let e1 = sinvalid (fun () -> Int32.to_string (Random.int32 0l)) in let e2 = sinvalid (fun () -> Int32.to_string (Random.int32 (-5l))) in sjoin Int32.to_string a ^ Int32.to_string b ^ \"/\" ^ Int32.to_string c ^ \"|\" ^ e1 ^ \",\" ^ e2",
    # On 64-bit nativeint routes through int64, exception message
    # included, and the sample says so rather than hiding it.
    "Random.nativeint": "Random.init 42; let a = sdraws 4 (fun () -> Random.nativeint 1000n) in let b = Random.nativeint 1n in let c = Random.nativeint Nativeint.max_int in let e1 = sinvalid (fun () -> Nativeint.to_string (Random.nativeint 0n)) in sjoin Nativeint.to_string a ^ Nativeint.to_string b ^ \"/\" ^ Nativeint.to_string c ^ \"|\" ^ e1",
    "Random.int64": "Random.init 42; let a = sdraws 4 (fun () -> Random.int64 1000L) in let b = Random.int64 1L in let c = Random.int64 Int64.max_int in let e1 = sinvalid (fun () -> Int64.to_string (Random.int64 0L)) in let e2 = sinvalid (fun () -> Int64.to_string (Random.int64 (-5L))) in sjoin Int64.to_string a ^ Int64.to_string b ^ \"/\" ^ Int64.to_string c ^ \"|\" ^ e1 ^ \",\" ^ e2",
    # Floats print with their exact bits beside the decimal:
    # string_of_float keeps twelve significant digits, which is
    # not enough to catch a last-bit difference in the draw.
    "Random.float": "Random.init 42; let a = sdraws 3 (fun () -> Random.float 1.) in let b = Random.float 100. in let c = Random.float 0. in let d = Random.float (-2.5) in let e = Random.float 1e300 in sjoin sfl a ^ sfl b ^ \"|\" ^ sfl c ^ \"|\" ^ sfl d ^ \"|\" ^ sfl e",
    "Random.bool": "Random.init 42; sbools (sdraws 24 (fun () -> Random.bool ()))",
    "Random.bits32": "Random.init 42; sjoin Int32.to_string (sdraws 5 (fun () -> Random.bits32 ()))",
    "Random.bits64": "Random.init 42; sjoin Int64.to_string (sdraws 5 (fun () -> Random.bits64 ()))",
    "Random.nativebits": "Random.init 42; sjoin Nativeint.to_string (sdraws 5 (fun () -> Random.nativebits ()))",
    # get_state hands back a copy: the default generator moves on
    # without touching it, set_state replays the same sequence,
    # and the saved state itself still yields that sequence's head.
    "Random.get_state": "Random.init 42; let _ = sdraws 3 (fun () -> Random.int 1000) in let s = Random.get_state () in let a = sdraws 5 (fun () -> Random.int 1000) in Random.set_state s; let b = sdraws 5 (fun () -> Random.int 1000) in let c = Random.State.int s 1000 in sl a ^ sl b ^ si c",
    "Random.set_state": "let s = Random.State.make [|7; 8|] in let a = sdraws 5 (fun () -> Random.State.int s 1000) in Random.set_state (Random.State.make [|7; 8|]); let b = sdraws 5 (fun () -> Random.int 1000) in Random.init 42; let saved = Random.get_state () in let _ = sdraws 10 (fun () -> Random.int 1000) in Random.set_state saved; let c = sdraws 5 (fun () -> Random.int 1000) in Random.set_state saved; let d = sdraws 5 (fun () -> Random.int 1000) in sl a ^ sl b ^ sl c ^ sl d",
    # Random.State: independent states on a different seed from
    # the default-state cases, interleaved where independence is
    # the point.
    "Random.State.make": "let a = Random.State.make [|1234567|] in let b = Random.State.make [|1; 2; 3|] in let a1 = sdraws 3 (fun () -> Random.State.int a 1000) in let b1 = sdraws 3 (fun () -> Random.State.int b 1000) in let a2 = sdraws 3 (fun () -> Random.State.int a 1000) in let e = Random.State.make [||] in let e1 = sdraws 3 (fun () -> Random.State.int e 1000) in let big = Random.State.make (Array.init 100 (fun i -> i * 13 + 1)) in let g = sdraws 3 (fun () -> Random.State.int big 1000) in sl a1 ^ sl b1 ^ sl a2 ^ sl e1 ^ sl g",
    "Random.State.make_self_init": "let s = Random.State.make_self_init () in let t = Random.State.make_self_init () in let xs = sdraws 100 (fun () -> Random.State.int s 100) in let b = Random.State.bits t in let f = Random.State.float t 10. in sb (List.for_all (fun x -> x >= 0 && x < 100) xs) ^ \"/\" ^ sb (b >= 0 && b < 1073741824) ^ \"/\" ^ sb (f >= 0. && f <= 10.)",
    "Random.State.copy": "let s = Random.State.make [|1234567|] in let _ = sdraws 3 (fun () -> Random.State.int s 1000) in let c = Random.State.copy s in let a = sdraws 5 (fun () -> Random.State.int s 1000) in let b = sdraws 5 (fun () -> Random.State.int c 1000) in let _ = sdraws 10 (fun () -> Random.State.int s 1000) in let d = Random.State.int c 1000 in sl a ^ sl b ^ si d",
    "Random.State.bits": "let s = Random.State.make [|1234567|] in sl (sdraws 8 (fun () -> Random.State.bits s))",
    "Random.State.int": "let s = Random.State.make [|1234567|] in let a = sdraws 6 (fun () -> Random.State.int s 100) in let b = Random.State.int s 0x3FFFFFFF in let e1 = sinvalid (fun () -> si (Random.State.int s 0)) in let e2 = sinvalid (fun () -> si (Random.State.int s (-5))) in let e3 = sinvalid (fun () -> si (Random.State.int s 0x40000000)) in let d = Random.State.int s 100 in sl a ^ si b ^ \"|\" ^ e1 ^ \",\" ^ e2 ^ \",\" ^ e3 ^ \"|\" ^ si d",
    "Random.State.full_int": "let s = Random.State.make [|1234567|] in let a = Random.State.full_int s 100 in let b = Random.State.full_int s 0x40000000 in let c = Random.State.full_int s 0x80000000 in let d = Random.State.full_int s max_int in let e1 = sinvalid (fun () -> si (Random.State.full_int s 0)) in let e2 = sinvalid (fun () -> si (Random.State.full_int s (-1))) in sl [a; b; c; d] ^ \"|\" ^ e1 ^ \",\" ^ e2",
    "Random.State.int32": "let s = Random.State.make [|1234567|] in let a = sdraws 4 (fun () -> Random.State.int32 s 1000l) in let b = Random.State.int32 s Int32.max_int in let e1 = sinvalid (fun () -> Int32.to_string (Random.State.int32 s 0l)) in sjoin Int32.to_string a ^ Int32.to_string b ^ \"|\" ^ e1",
    "Random.State.nativeint": "let s = Random.State.make [|1234567|] in let a = sdraws 4 (fun () -> Random.State.nativeint s 1000n) in let b = Random.State.nativeint s Nativeint.max_int in let e1 = sinvalid (fun () -> Nativeint.to_string (Random.State.nativeint s 0n)) in sjoin Nativeint.to_string a ^ Nativeint.to_string b ^ \"|\" ^ e1",
    "Random.State.int64": "let s = Random.State.make [|1234567|] in let a = sdraws 4 (fun () -> Random.State.int64 s 1000L) in let b = Random.State.int64 s Int64.max_int in let e1 = sinvalid (fun () -> Int64.to_string (Random.State.int64 s 0L)) in sjoin Int64.to_string a ^ Int64.to_string b ^ \"|\" ^ e1",
    "Random.State.float": "let s = Random.State.make [|1234567|] in let a = sdraws 3 (fun () -> Random.State.float s 1.) in let b = Random.State.float s (-2.5) in sjoin sfl a ^ sfl b",
    "Random.State.bool": "let s = Random.State.make [|1234567|] in sbools (sdraws 24 (fun () -> Random.State.bool s))",
    "Random.State.bits32": "let s = Random.State.make [|1234567|] in sjoin Int32.to_string (sdraws 5 (fun () -> Random.State.bits32 s))",
    "Random.State.bits64": "let s = Random.State.make [|1234567|] in sjoin Int64.to_string (sdraws 5 (fun () -> Random.State.bits64 s))",
    "Random.State.nativebits": "let s = Random.State.make [|1234567|] in sjoin Nativeint.to_string (sdraws 5 (fun () -> Random.State.nativebits s))",
    # Digest's string face. channel, file and input live with the
    # rest of the file work further down, where the sandbox helpers
    # they need are introduced.
    "Digest.compare": "sl [Digest.compare (Digest.string \"a\") (Digest.string \"b\"); Digest.compare (Digest.string \"b\") (Digest.string \"a\"); Digest.compare (Digest.string \"a\") (Digest.string \"a\"); Digest.compare (Digest.from_hex \"00000000000000000000000000000000\") (Digest.from_hex \"ff000000000000000000000000000000\"); Digest.compare (Digest.from_hex \"01000000000000000000000000000000\") (Digest.from_hex \"00000000000000000000000000000000\"); Digest.compare (Digest.from_hex \"00000000000000000000000000000001\") (Digest.from_hex \"00000000000000000000000000000000\")]",
    "Digest.equal": "sb (Digest.equal (Digest.string \"abc\") (Digest.string \"abc\")) ^ \"/\" ^ sb (Digest.equal (Digest.string \"abc\") (Digest.string \"abd\")) ^ \"/\" ^ sb (Digest.equal (Digest.string \"\") (Digest.from_hex \"d41d8cd98f00b204e9800998ecf8427e\"))",
    # Lengths sit on MD5's padding boundaries (55/56, 63/64/65,
    # 119/120/128), and the byte patterns cover NULs and every
    # byte value, since a digest that stops at a NUL or pads a
    # block wrong still looks right on \"abc\".
    "Digest.string": "sjoin (fun n -> Digest.to_hex (Digest.string (String.make n 'x'))) [0; 1; 3; 55; 56; 57; 63; 64; 65; 119; 120; 128; 1000] ^ Digest.to_hex (Digest.string \"a\\000b\\000\") ^ \"/\" ^ Digest.to_hex (Digest.string (String.init 256 Char.chr)) ^ \"/\" ^ Digest.to_hex (Digest.string \"The quick brown fox jumps over the lazy dog\")",
    "Digest.bytes": "let b = Bytes.of_string \"abc\" in let a = Digest.to_hex (Digest.bytes b) in Bytes.set b 0 'z'; a ^ \"/\" ^ Digest.to_hex (Digest.bytes b) ^ \"/\" ^ Digest.to_hex (Digest.bytes (Bytes.create 0)) ^ \"/\" ^ Digest.to_hex (Digest.bytes (Bytes.init 200 (fun i -> Char.chr (i mod 256))))",
    "Digest.substring": "Digest.to_hex (Digest.substring \"hello world\" 6 5) ^ \"/\" ^ Digest.to_hex (Digest.substring \"hello\" 0 5) ^ \"/\" ^ Digest.to_hex (Digest.substring \"hello\" 5 0) ^ \"/\" ^ Digest.to_hex (Digest.substring \"hello\" 2 0) ^ \"|\" ^ sinvalid (fun () -> Digest.to_hex (Digest.substring \"abc\" (-1) 1)) ^ \",\" ^ sinvalid (fun () -> Digest.to_hex (Digest.substring \"abc\" 0 (-1))) ^ \",\" ^ sinvalid (fun () -> Digest.to_hex (Digest.substring \"abc\" 2 2)) ^ \",\" ^ sinvalid (fun () -> Digest.to_hex (Digest.substring \"abc\" 4 0))",
    # Stock routes subbytes through substring, so its exception
    # says Digest.substring on both sides.
    "Digest.subbytes": "let b = Bytes.of_string \"hello world\" in Digest.to_hex (Digest.subbytes b 6 5) ^ \"/\" ^ Digest.to_hex (Digest.subbytes b 11 0) ^ \"/\" ^ Digest.to_hex (Digest.subbytes b 0 11) ^ \"|\" ^ sinvalid (fun () -> Digest.to_hex (Digest.subbytes b 10 2)) ^ \",\" ^ sinvalid (fun () -> Digest.to_hex (Digest.subbytes b (-1) 2))",
    # output writes the raw sixteen bytes, and a real MD5's bytes
    # are binary: they would break the one-line-per-case format
    # and the harness's text decoding of the captured output,
    # stdout and stderr alike. Digest.t is exposed as a string,
    # though, so the sample outputs a known digest whose bytes
    # happen to be printable (the hex below spells
    # "raw-digest-bytes") and the line still proves output writes
    # the digest verbatim rather than its hex.
    "Digest.output": "print_string \"[\"; Digest.output stdout (Digest.from_hex \"7261772d6469676573742d6279746573\"); \"]\"",
    "Digest.to_hex": "Digest.to_hex (Digest.string \"abc\") ^ \"/\" ^ Digest.to_hex (Digest.string \"\") ^ \"|\" ^ sinvalid (fun () -> Digest.to_hex (String.make 15 'a')) ^ \",\" ^ sinvalid (fun () -> Digest.to_hex (String.make 17 'a')) ^ \",\" ^ sinvalid (fun () -> Digest.to_hex \"\")",
    "Digest.from_hex": "Digest.to_hex (Digest.from_hex \"900150983cd24fb0d6963f7d28e17f72\") ^ \"/\" ^ Digest.to_hex (Digest.from_hex \"900150983CD24FB0D6963F7D28E17F72\") ^ \"/\" ^ Digest.to_hex (Digest.from_hex \"900150983cD24Fb0d6963F7d28E17f72\") ^ \"|\" ^ sinvalid (fun () -> Digest.to_hex (Digest.from_hex \"abcd\")) ^ \",\" ^ sinvalid (fun () -> Digest.to_hex (Digest.from_hex \"900150983cd24fb0d6963f7d28e17f7200\")) ^ \",\" ^ sinvalid (fun () -> Digest.to_hex (Digest.from_hex \"900150983cd24fb0d6963f7d28e17f7z\")) ^ \",\" ^ sinvalid (fun () -> Digest.to_hex (Digest.from_hex \"900150983cd24fb0d6963f7d28e17f7 \"))",
}


# Hashtbl's three interfaces -- the generic top level, Make, and
# MakeSeeded -- declare the same twenty-two operations, so one
# generator writes their samples against the three instantiations
# in HEADER and the interfaces cannot drift apart in coverage. The
# samples print traversal order in full and never sort: both sides
# run the official bucket array over a caml_hash that matches value
# for value, so iter, fold and to_seq order is exactly what this is
# here to prove, and sorting would hide a bucket-layout bug behind
# a green line. Randomised tables are the exception and check
# function only (length, find, mem, an order-free sum), because
# their seed is real entropy on both sides.
#
# Every mutation is sequenced with ; or let before a string gets
# built, for the same unspecified-evaluation-order reason as the
# Random cases. The fixture has real collisions at sixteen buckets
# (date, lemon and mango share one, elder and nut another) and a
# shadowed "fig", so head insertion, in-place replace and remove
# restoring the hidden binding all show up in the order. The big
# table starts at sixteen buckets and takes three hundred
# bindings, which resizes it four times.
def _hashtbl_interface(mod, fixture, big, show, create):
    buckets = "; ".join(
        f"({mod}.stats ({create(n)})).Hashtbl.num_buckets"
        for n in (-5, 0, 1, 16, 17, 32, 33, 100, 1000))
    return {
        "create": f"sl [{buckets}] ^ {show} ({create(16)}) ^ si ({mod}.length ({create(16)}))",
        # clear keeps the bucket array the resizes grew; reset
        # shrinks back to the initial size. The stats lines say
        # which is which, and both tables get reused afterwards.
        "clear": f"let h = {big} in {mod}.clear h; let t = {fixture} in {mod}.clear t; {mod}.add t \"new\" 5; sstats ({mod}.stats h) ^ \"|\" ^ {show} t ^ si ({mod}.length t)",
        "reset": f"let h = {big} in {mod}.reset h; let t = {fixture} in {mod}.reset t; {mod}.add t \"fig\" 51; {mod}.add t \"apple\" 1; sstats ({mod}.stats h) ^ \"|\" ^ {show} t",
        # Mutating the copy and then the original: neither may see
        # the other's edits, including the in-place replaces.
        "copy": f"let h = {fixture} in let c = {mod}.copy h in {mod}.replace c \"fig\" 7; {mod}.remove c \"apple\"; {mod}.add c \"pear\" 121; {mod}.replace h \"nut\" 8; {show} h ^ \"|\" ^ {show} c ^ sl ({mod}.find_all c \"fig\")",
        "add": f"let h = {fixture} in {mod}.add h \"pear\" 121; {mod}.add h \"apple\" 1000; {show} h ^ si ({mod}.length h) ^ \"/\" ^ si ({mod}.find h \"apple\") ^ sl ({mod}.find_all h \"apple\")",
        "find": f"let h = {fixture} in print_string (si ({mod}.find h \"fig\") ^ \"/\" ^ si ({mod}.find h \"apple\") ^ \"/\" ^ si ({mod}.find h \"olive\") ^ \"/\"); si ({mod}.find h \"pear\")",
        "find_opt": f"let h = {fixture} in so ({mod}.find_opt h \"fig\") ^ \"/\" ^ so ({mod}.find_opt h \"pear\") ^ \"/\" ^ so ({mod}.find_opt ({create(16)}) \"fig\")",
        "find_all": f"let h = {fixture} in {mod}.add h \"fig\" 1000; sl ({mod}.find_all h \"fig\") ^ sl ({mod}.find_all h \"apple\") ^ sl ({mod}.find_all h \"pear\")",
        "mem": f"let h = {fixture} in let a = {mod}.mem h \"fig\" in let b = {mod}.mem h \"pear\" in {mod}.remove h \"fig\"; let c = {mod}.mem h \"fig\" in {mod}.remove h \"fig\"; sb a ^ \"/\" ^ sb b ^ \"/\" ^ sb c ^ \"/\" ^ sb ({mod}.mem h \"fig\")",
        # Removing the shadowing "fig" restores the hidden 51;
        # removing an absent key does nothing; "date" sits at the
        # tail of a three-long bucket.
        "remove": f"let h = {fixture} in {mod}.remove h \"fig\"; let a = {mod}.find h \"fig\" in {mod}.remove h \"pear\"; {mod}.remove h \"apple\"; {mod}.remove h \"date\"; si a ^ \"|\" ^ {show} h ^ si ({mod}.length h)",
        # "lemon" is the middle of its bucket and "fig" has a hidden
        # binding: replace rewrites the cell it finds, so positions
        # and the hidden value survive, while "pear" arrives new.
        "replace": f"let h = {fixture} in {mod}.replace h \"lemon\" 888; {mod}.replace h \"fig\" 777; {mod}.replace h \"pear\" 121; {show} h ^ sl ({mod}.find_all h \"fig\") ^ si ({mod}.length h)",
        "iter": f"let r = ref \"\" and n = ref 0 in {mod}.iter (fun k v -> incr n; r := !r ^ k ^ \":\" ^ si v ^ \";\") {fixture}; !r ^ si !n",
        # Drops "fig" (both bindings) and "nut", rewrites the rest.
        "filter_map_inplace": f"let h = {fixture} in {mod}.filter_map_inplace (fun k v -> if String.length k <= 3 then None else if k = \"apple\" then Some (v + 1000) else Some (v * 2)) h; {show} h ^ si ({mod}.length h)",
        # Full order for the fixture, plus an order-sensitive
        # rolling code over the resized table: three hundred
        # bindings printed whole would bury the report when it
        # mismatches, but the code still changes if any two
        # bindings swap places.
        "fold": f"{mod}.fold (fun k v a -> a ^ k ^ \":\" ^ si v ^ \";\") {fixture} \"<\" ^ \">|\" ^ si ({mod}.fold (fun _ v a -> (a * 31 + v) land 0xffffffff) {big} 0) ^ \"/\" ^ si ({mod}.fold (fun _ v a -> a + v) {fixture} 0)",
        "length": f"let h = {fixture} in let a = {mod}.length h in {mod}.add h \"fig\" 1; let b = {mod}.length h in {mod}.remove h \"fig\"; {mod}.remove h \"pear\"; si a ^ \"/\" ^ si ({mod}.length ({create(16)})) ^ \"/\" ^ si b ^ \"/\" ^ si ({mod}.length h)",
        "stats": f"sstats ({mod}.stats {fixture}) ^ \"|\" ^ sstats ({mod}.stats ({create(16)})) ^ \"|\" ^ sstats ({mod}.stats {big})",
        "to_seq": f"skvs (List.of_seq ({mod}.to_seq {fixture}))",
        "to_seq_keys": f"String.concat \",\" (List.of_seq ({mod}.to_seq_keys {fixture}))",
        "to_seq_values": f"sl (List.of_seq ({mod}.to_seq_values {fixture}))",
        "add_seq": f"let h = {fixture} in {mod}.add_seq h (List.to_seq [(\"pear\", 121); (\"fig\", 1000); (\"plum\", 131); (\"pear\", 122)]); {show} h ^ sl ({mod}.find_all h \"pear\") ^ si ({mod}.length h)",
        "replace_seq": f"let h = {fixture} in {mod}.replace_seq h (List.to_seq [(\"lemon\", 888); (\"pear\", 121); (\"lemon\", 889); (\"fig\", 777)]); {show} h ^ si ({mod}.length h)",
        # of_seq replaces as it goes, so the late "fig" and "apple"
        # rewrite the cells the early ones made instead of shadowing
        # them -- the order differs from the fixture's on purpose.
        "of_seq": f"let h = {mod}.of_seq (List.to_seq (sweep_words @ [(\"fig\", 999); (\"pear\", 121); (\"apple\", 1000)])) in {show} h ^ sstats ({mod}.stats h)",
    }


def _hashtbl_functional(mod, h="h"):
    """What a randomised table can honestly be asked: everything
    that does not depend on bucket order. find_all stays in because
    the bindings of one key are promised in reverse introduction
    order however the buckets fell."""
    return (f"si ({mod}.length {h}) ^ \"/\" ^ si ({mod}.find {h} \"fig\") "
            f"^ sl ({mod}.find_all {h} \"fig\") ^ \"/\" "
            f"^ sb ({mod}.mem {h} \"apple\") ^ sb ({mod}.mem {h} \"pear\") "
            f"^ \"/\" ^ si ({mod}.fold (fun _ v a -> a + v) {h} 0)")


for _prefix, _args in (
        ("Hashtbl", ("Hashtbl", "(sweep_ht ())", "(sweep_ht_big ())", "sht",
                     lambda n: f"Hashtbl.create ~random:false ({n})")),
        ("Hashtbl.Make", ("SweepHash", "(sweep_make ())", "(sweep_make_big ())",
                          "shmake", lambda n: f"SweepHash.create ({n})")),
        ("Hashtbl.MakeSeeded",
         ("SweepSeeded", "(sweep_seeded ())", "(sweep_seeded_big ())", "shseeded",
          lambda n: f"SweepSeeded.create ~random:false ({n})"))):
    CASES.update({f"{_prefix}.{name}": expr
                  for name, expr in _hashtbl_interface(*_args).items()})

# The two interfaces with a ~random parameter also show the default
# table in full order -- before randomize runs, the default is the
# deterministic one -- and a ~random:true table checked for
# function only. Make has no parameter to show; its tables are
# never randomised, which the randomize case proves at the end.
CASES["Hashtbl.create"] += (
    " ^ \"|\" ^ sht (sweep_ht_fill (Hashtbl.create 16))"
    " ^ \"|\" ^ (let h = sweep_ht_fill (Hashtbl.create ~random:true 16) in "
    + _hashtbl_functional("Hashtbl") + ")")
CASES["Hashtbl.MakeSeeded.create"] += (
    " ^ \"|\" ^ shseeded (sweep_seeded_fill (SweepSeeded.create 16))"
    " ^ \"|\" ^ (let h = sweep_seeded_fill (SweepSeeded.create ~random:true 16) in "
    + _hashtbl_functional("SweepSeeded") + ")")
# Only the generic table takes arbitrary keys, so the key shapes
# live here: ints across the range, tuples, and floats, where
# compare makes nan findable and -0. shadows 0.
CASES["Hashtbl.add"] += (
    " ^ \"|\" ^ sbindings (List.of_seq (Hashtbl.to_seq (sweep_ht_int ())))"
    " ^ \"|\" ^ sweep_ht_tuple () ^ \"|\" ^ sweep_ht_float ()")

CASES.update({
    # False here because randomize runs last (see main) and the
    # harness scrubs OCAMLRUNPARAM; the randomize case shows the
    # transition itself.
    "Hashtbl.is_randomized": "sb (Hashtbl.is_randomized ())",
    # Process-wide and one-way, so main moves this case to the very
    # end of the program. After it, default generic and seeded
    # tables get real entropy and answer functional questions only,
    # while ~random:false and Make -- whose hash takes no seed --
    # still print their full deterministic order.
    "Hashtbl.randomize":
        "let before = Hashtbl.is_randomized () in Hashtbl.randomize (); "
        "let h = sweep_ht_fill (Hashtbl.create 16) in "
        "let s = sweep_seeded_fill (SweepSeeded.create 16) in "
        "sb before ^ \"->\" ^ sb (Hashtbl.is_randomized ()) ^ \"|\" ^ "
        + _hashtbl_functional("Hashtbl") + " ^ \"|\" ^ "
        + _hashtbl_functional("SweepSeeded", "s")
        + " ^ \"|\" ^ sht (sweep_ht ()) ^ \"|\" ^ shmake (sweep_make ())",
    # rebuild rehashes into a fresh array of the same size, tail-
    # appending each bucket, so order and histogram survive; the
    # rolling codes check that on the resized table too, and the
    # ~random:true rebuild answers for function only.
    "Hashtbl.rebuild":
        "let h = sweep_ht () in let r = Hashtbl.rebuild ~random:false h in "
        "let d = Hashtbl.rebuild h in Hashtbl.replace r \"fig\" 7; "
        "let b = sweep_ht_big () in let rb = Hashtbl.rebuild ~random:false b in "
        "let code = fun t -> Hashtbl.fold (fun _ v a -> (a * 31 + v) land 0xffffffff) t 0 in "
        "let x = Hashtbl.rebuild ~random:true h in "
        "sht d ^ \"|\" ^ si (Hashtbl.find h \"fig\") ^ \"/\" ^ si (Hashtbl.find r \"fig\") "
        "^ \"|\" ^ si (code b) ^ \"/\" ^ si (code rb) ^ sstats (Hashtbl.stats rb) "
        "^ \"|\" ^ " + _hashtbl_functional("Hashtbl", "x"),
    # The polymorphic hash, value for value. Labels keep a mismatch
    # readable. No closures: their hash takes in a code pointer, so
    # the value is not reproducible across compilers and a sample
    # would be testing addresses, not caml_hash. Cyclic structures
    # do belong here -- the .mli promises termination, and the
    # count budget is what delivers it.
    "Hashtbl.hash": """shashes [
      ("i0", Hashtbl.hash 0); ("i1", Hashtbl.hash 1);
      ("i-1", Hashtbl.hash (-1)); ("i42", Hashtbl.hash 42);
      ("i-999", Hashtbl.hash (-999)); ("imax", Hashtbl.hash max_int);
      ("imin", Hashtbl.hash min_int);
      ("s-empty", Hashtbl.hash ""); ("s-a", Hashtbl.hash "a");
      ("s-abc", Hashtbl.hash "abc"); ("s-nul", Hashtbl.hash "a\\000b");
      ("s-nulonly", Hashtbl.hash "\\000\\000\\000");
      ("s-ff", Hashtbl.hash "\\255\\254\\253");
      ("s31", Hashtbl.hash (String.make 31 'x'));
      ("s32", Hashtbl.hash (String.make 32 'x'));
      ("s33", Hashtbl.hash (String.make 33 'x'));
      ("s-long", Hashtbl.hash (String.init 200 (fun i -> Char.chr (i mod 251))));
      ("s-1000", Hashtbl.hash (String.make 1000 'x'));
      ("f0", Hashtbl.hash 0.); ("f-0", Hashtbl.hash (-0.));
      ("f-nan", Hashtbl.hash nan); ("f1.5", Hashtbl.hash 1.5);
      ("f-1.5", Hashtbl.hash (-1.5)); ("f-inf", Hashtbl.hash infinity);
      ("f--inf", Hashtbl.hash neg_infinity);
      ("f-big", Hashtbl.hash 1e300); ("f-denorm", Hashtbl.hash 5e-324);
      ("true", Hashtbl.hash true); ("false", Hashtbl.hash false);
      ("unit", Hashtbl.hash ()); ("char", Hashtbl.hash 'a');
      ("char0", Hashtbl.hash '\\000');
      ("none", Hashtbl.hash None); ("some1", Hashtbl.hash (Some 1));
      ("some-s", Hashtbl.hash (Some "a"));
      ("pair", Hashtbl.hash (1, 2)); ("pair-s", Hashtbl.hash (1, "a"));
      ("triple", Hashtbl.hash (1, "a", 3.5));
      ("pair-ss", Hashtbl.hash ("a", "b"));
      ("tuple5", Hashtbl.hash (1, 2, 3, 4, 5));
      ("list-empty", Hashtbl.hash []); ("list1", Hashtbl.hash [1]);
      ("list3", Hashtbl.hash [1; 2; 3]);
      ("list-s", Hashtbl.hash ["a"; "b"]);
      ("list-f", Hashtbl.hash [1.5; 2.5]);
      ("rec", Hashtbl.hash { sx = 1; sy = "a"; sz = 1.5 });
      ("frec", Hashtbl.hash { fa = 1.5; fb = 2.5 });
      ("varA", Hashtbl.hash SweepA); ("varD", Hashtbl.hash SweepD);
      ("varB", Hashtbl.hash (SweepB 1));
      ("varC", Hashtbl.hash (SweepC ("a", 2)));
      ("arr-empty", Hashtbl.hash ([||] : int array));
      ("arr", Hashtbl.hash [|1; 2; 3|]);
      ("arr-f", Hashtbl.hash [|1.5; 2.5|]);
      ("arr-f-empty", Hashtbl.hash ([||] : float array));
      ("arr-s", Hashtbl.hash [|"a"; "b"|]);
      ("arr-nested", Hashtbl.hash [|[|1|]; [|2; 3|]|]);
      ("i32-0", Hashtbl.hash 0l); ("i32", Hashtbl.hash 123456l);
      ("i32-1", Hashtbl.hash (-1l));
      ("i32max", Hashtbl.hash Int32.max_int);
      ("i64-0", Hashtbl.hash 0L);
      ("i64", Hashtbl.hash 1234567890123L);
      ("i64-1", Hashtbl.hash (-1L));
      ("i64min", Hashtbl.hash Int64.min_int);
      ("native", Hashtbl.hash 123456n);
      ("bytes", Hashtbl.hash (Bytes.of_string "abc"));
      ("ref", Hashtbl.hash (ref 1));
      ("exn-failure", Hashtbl.hash (Failure "x"));
      ("exn-notfound", Hashtbl.hash Not_found);
      ("exn-invalid", Hashtbl.hash (Invalid_argument "y"));
      ("lazy", Hashtbl.hash (Lazy.from_val 42));
      ("cyclic", sweep_cyclic_hash ());
      ("list50", Hashtbl.hash (List.init 50 (fun i -> i)));
      ("list50-late", Hashtbl.hash (List.init 50 (fun i -> if i = 49 then 999 else i)));
      ("list50-early", Hashtbl.hash (List.init 50 (fun i -> if i = 0 then 999 else i)));
      ("tree8", Hashtbl.hash (sweep_tree 8 0));
      ("chain200", Hashtbl.hash (sweep_chain 200));
      ("nested", Hashtbl.hash [[[[1; 2]; [3]]; [[4]]]; [[[5; 6]]]]);
      ("f0-eq", if Hashtbl.hash 0. = Hashtbl.hash (-0.) then 1 else 0)]""",
    # hash is hash_param 10 100, so that pair repeats values from
    # the case above on purpose. A total past 256 caps at 256, a
    # zero or negative budget hashes nothing, and the deep list
    # and tree separate the meaningful budget from the total one:
    # list50-late above collides with list50 at the default budget
    # and stops colliding once the budget reaches the tail.
    "Hashtbl.hash_param": """shashes [
      ("0-0", Hashtbl.hash_param 0 0 [1; 2; 3]);
      ("0-100", Hashtbl.hash_param 0 100 [1; 2; 3]);
      ("neg", Hashtbl.hash_param (-1) (-1) [1; 2; 3]);
      ("1-1", Hashtbl.hash_param 1 1 (List.init 50 (fun i -> i)));
      ("1-100", Hashtbl.hash_param 1 100 (List.init 50 (fun i -> i)));
      ("2-100", Hashtbl.hash_param 2 100 (List.init 50 (fun i -> i)));
      ("5-10", Hashtbl.hash_param 5 10 (List.init 50 (fun i -> i)));
      ("10-3", Hashtbl.hash_param 10 3 (List.init 50 (fun i -> i)));
      ("3-0", Hashtbl.hash_param 3 0 (List.init 50 (fun i -> i)));
      ("10-100", Hashtbl.hash_param 10 100 (List.init 50 (fun i -> i)));
      ("10-256", Hashtbl.hash_param 10 256 (List.init 50 (fun i -> i)));
      ("10-1000", Hashtbl.hash_param 10 1000 (List.init 50 (fun i -> i)));
      ("100-100", Hashtbl.hash_param 100 100 (List.init 50 (fun i -> i)));
      ("1000-1000", Hashtbl.hash_param 1000 1000 (List.init 50 (fun i -> i)));
      ("deep-late", Hashtbl.hash_param 1000 1000 (List.init 50 (fun i -> if i = 49 then 999 else i)));
      ("str-1-1", Hashtbl.hash_param 1 1 "abcdefghijklmnopqrstuvwxyz");
      ("str-0-100", Hashtbl.hash_param 0 100 "abcdefghijklmnopqrstuvwxyz");
      ("nested-4-8", Hashtbl.hash_param 4 8 [List.init 20 (fun i -> i); List.init 20 (fun i -> i + 100)]);
      ("nested-100-256", Hashtbl.hash_param 100 256 [List.init 20 (fun i -> i); List.init 20 (fun i -> i + 100)]);
      ("tree-1000", Hashtbl.hash_param 1000 1000 (sweep_tree 8 0));
      ("tree-4-8", Hashtbl.hash_param 4 8 (sweep_tree 8 0));
      ("chain-1000", Hashtbl.hash_param 1000 1000 (sweep_chain 200));
      ("tuple-2-2", Hashtbl.hash_param 2 2 (1, "a", 3.5, [1; 2; 3]));
      ("farr-1-1", Hashtbl.hash_param 1 1 [|1.5; 2.5; 3.5|])]""",
    "Hashtbl.seeded_hash": """shashes [
      ("0-abc", Hashtbl.seeded_hash 0 "abc");
      ("42-abc", Hashtbl.seeded_hash 42 "abc");
      ("-1-abc", Hashtbl.seeded_hash (-1) "abc");
      ("neg", Hashtbl.seeded_hash (-12345) "abc");
      ("max", Hashtbl.seeded_hash max_int (1, "a"));
      ("min", Hashtbl.seeded_hash min_int (1, "a"));
      ("42-int", Hashtbl.seeded_hash 42 12345);
      ("42-list", Hashtbl.seeded_hash 42 [1; 2; 3]);
      ("12345-fig", Hashtbl.seeded_hash 12345 "fig");
      ("42-empty", Hashtbl.seeded_hash 42 "");
      ("42-nan", Hashtbl.seeded_hash 42 nan);
      ("42-tree", Hashtbl.seeded_hash 42 (sweep_tree 8 0))]""",
    "Hashtbl.seeded_hash_param": """shashes [
      ("10-100-42", Hashtbl.seeded_hash_param 10 100 42 "abc");
      ("10-100-0", Hashtbl.seeded_hash_param 10 100 0 "abc");
      ("1-1-42", Hashtbl.seeded_hash_param 1 1 42 (List.init 50 (fun i -> i)));
      ("0-0-42", Hashtbl.seeded_hash_param 0 0 42 [1; 2; 3]);
      ("1000-1000-neg", Hashtbl.seeded_hash_param 1000 1000 (-7) (List.init 50 (fun i -> i)));
      ("4-8-12345", Hashtbl.seeded_hash_param 4 8 12345 (sweep_tree 8 0));
      ("10-100-max", Hashtbl.seeded_hash_param 10 100 max_int (1, "a", 3.5))]""",
})

# Files, channels and the operating system: Digest's file trio,
# Sys, Filename, In_channel, Out_channel, and Stdlib's own
# input/output section (see surface() for where that list comes
# from). Both runs get the same working directory (main() pins it
# to the sweep work dir), the same arguments after argv.(0), the
# same environment additions, the same stdin script and the same
# umask, and they run one after the other in that one directory.
# Every case that touches the filesystem therefore starts with
# sreset (), which chdirs back to where the program started and
# rebuilds a clean "sandbox" directory from scratch. That one
# habit is what makes the cases re-entrant: a case builds every
# file it reads, overwriting whatever the previous run -- ours or
# stock's -- left behind, and nothing depends on leftovers or on
# which side ran first. Relative paths also keep Sys_error
# messages stable, because the path in the message is the path the
# case wrote, not an absolute one that happens to match today.
#
# What gets compared verbatim and what only gets its shape checked
# follows one rule: a value is shape-checked only where the two
# processes cannot honestly hold the same value, and the case says
# why at the point of use. The reference is `ocaml sweep.ml`, a
# bytecode script, so argv.(0) names the script on one side and
# the binary on the other and executable_name names the
# interpreter on one side; everything after argv.(0) is real
# input the harness chose, so that part compares exactly. Time
# and temporary names are genuinely different every run. Values
# the .mli itself calls unspecified -- pos_out on an append
# channel, positions of closed channels, negative seeks -- stay
# out entirely rather than pinning down one runtime's garbage.
# Sys.backend_type is the one deliberate semantic difference and
# it does not get a case at all: see UNCOVERED below.
CASES.update({
    # Digest over real files. channel's length argument gets its
    # whole contract: zero hashes nothing and consumes nothing, a
    # positive length consumes exactly that much and leaves the
    # rest readable, any negative length runs to end of input (not
    # just -1, which is all the .mli promises), and a short
    # channel raises End_of_file having consumed what there was.
    # The content crosses MD5 padding boundaries and, at 70000
    # bytes, the channel's own 65536-byte buffer too, with NULs
    # throughout so a read that stops at a NUL cannot pass.
    "Digest.channel": r"""sreset ();
      swrite "sandbox/d" "0123456789";
      let ic = open_in_bin "sandbox/d" in
      let zero = Digest.to_hex (Digest.channel ic 0) in
      let p0 = pos_in ic in
      let four = Digest.to_hex (Digest.channel ic 4) in
      let p4 = pos_in ic in
      let rest = Digest.to_hex (Digest.channel ic (-2)) in
      let at_eof = Digest.to_hex (Digest.channel ic (-1)) in
      close_in ic;
      let ic = open_in_bin "sandbox/d" in
      let short = scaught (fun () -> Digest.to_hex (Digest.channel ic 20)) in
      let p_short = pos_in ic in
      close_in ic;
      let big = String.init 70000 (fun i -> Char.chr (i mod 256)) in
      swrite "sandbox/big" big;
      let ic = open_in_bin "sandbox/big" in
      let big_hex = Digest.to_hex (Digest.channel ic (-1)) in
      close_in ic;
      zero ^ "/" ^ si p0 ^ "/" ^ four ^ "/" ^ si p4 ^ "/" ^ rest ^ "/"
      ^ at_eof ^ "|" ^ short ^ "/" ^ si p_short ^ "|" ^ big_hex
      ^ "/" ^ sb (big_hex = Digest.to_hex (Digest.string big))""",
    "Digest.file": r"""sreset ();
      swrite "sandbox/empty" "";
      swrite "sandbox/text" "The quick brown fox\n";
      swrite "sandbox/bin" "a\000b\255\000c";
      let big = String.init 70000 (fun i -> Char.chr ((i * 7) mod 256)) in
      swrite "sandbox/big" big;
      Digest.to_hex (Digest.file "sandbox/empty") ^ "/"
      ^ Digest.to_hex (Digest.file "sandbox/text") ^ "/"
      ^ Digest.to_hex (Digest.file "sandbox/bin") ^ "/"
      ^ Digest.to_hex (Digest.file "sandbox/big") ^ "|"
      ^ scaught (fun () -> Digest.to_hex (Digest.file "sandbox/missing"))""",
    # input reads back what output wrote -- sixteen raw bytes,
    # no more -- so the bytes after the digest are still there to
    # read, and a file with fewer than sixteen bytes is End_of_file
    # rather than a padded digest.
    "Digest.input": r"""sreset ();
      let oc = open_out_bin "sandbox/d" in
      Digest.output oc (Digest.string "abc");
      Digest.output oc (Digest.string "");
      output_string oc "tail";
      close_out oc;
      let ic = open_in_bin "sandbox/d" in
      let a = Digest.to_hex (Digest.input ic) in
      let p = pos_in ic in
      let b = Digest.to_hex (Digest.input ic) in
      let tail = really_input_string ic 4 in
      close_in ic;
      swrite "sandbox/short" "fifteen bytes!!";
      let ic = open_in_bin "sandbox/short" in
      let short = scaught (fun () -> Digest.to_hex (Digest.input ic)) in
      close_in ic;
      a ^ "/" ^ si p ^ "/" ^ b ^ "/" ^ tail ^ "|" ^ short""",

    # Sys. The harness passes both processes the same arguments
    # after argv.(0) -- a flag-like one, one with a space and an
    # empty one -- so the tail compares exactly while argv.(0)
    # itself, the script path for stock and the binary for us,
    # only has to be non-empty and name a file that exists.
    "Sys.argv": r"""si (Array.length Sys.argv) ^ "/"
      ^ sb (Sys.argv.(0) <> "") ^ "/" ^ sb (Sys.file_exists Sys.argv.(0))
      ^ "/" ^ sstrs (List.tl (Array.to_list Sys.argv))""",
    # /usr/bin/ocaml on one side, the sweep binary on the other:
    # all that must hold on both is that it is a path to a real
    # file.
    "Sys.executable_name": r"""sb (Sys.executable_name <> "") ^ "/"
      ^ sb (String.contains Sys.executable_name '/') ^ "/"
      ^ sb (Sys.file_exists Sys.executable_name)""",
    "Sys.file_exists": r"""sreset ();
      swrite "sandbox/f" "x"; Sys.mkdir "sandbox/d" 0o755;
      sstrs (List.map (fun p -> sb (Sys.file_exists p))
               ["sandbox/f"; "sandbox/d"; "sandbox/missing"; "";
                "sandbox/f/sub"; "."; "sandbox/f/"])""",
    "Sys.is_directory": r"""sreset ();
      swrite "sandbox/f" "x"; Sys.mkdir "sandbox/d" 0o755;
      sb (Sys.is_directory "sandbox/d") ^ "/"
      ^ sb (Sys.is_directory "sandbox/f") ^ "/"
      ^ sb (Sys.is_directory ".") ^ "|"
      ^ scaught (fun () -> sb (Sys.is_directory "sandbox/missing"))""",
    "Sys.remove": r"""sreset ();
      swrite "sandbox/f" "x"; Sys.mkdir "sandbox/d" 0o755;
      Sys.remove "sandbox/f";
      sb (Sys.file_exists "sandbox/f") ^ "|"
      ^ scaught (fun () -> Sys.remove "sandbox/f"; "gone") ^ "|"
      ^ scaught (fun () -> Sys.remove "sandbox/d"; "removed-dir") ^ "/"
      ^ sb (Sys.file_exists "sandbox/d")""",
    # rename replaces an existing destination and moves between
    # directories; its error message carries neither path, which
    # the missing-source sample pins down.
    "Sys.rename": r"""sreset ();
      swrite "sandbox/a" "aaa"; swrite "sandbox/b" "bbb";
      Sys.mkdir "sandbox/d" 0o755;
      Sys.rename "sandbox/a" "sandbox/b";
      let replaced = sread "sandbox/b" in
      let a_gone = Sys.file_exists "sandbox/a" in
      Sys.rename "sandbox/b" "sandbox/d/moved";
      Sys.mkdir "sandbox/e" 0o755; swrite "sandbox/e/inner" "i";
      Sys.rename "sandbox/e" "sandbox/e2";
      replaced ^ "/" ^ sb a_gone ^ "/" ^ sread "sandbox/d/moved" ^ "/"
      ^ sread "sandbox/e2/inner" ^ "|"
      ^ scaught (fun () -> Sys.rename "sandbox/missing" "sandbox/x"; "ok") ^ "|"
      ^ scaught (fun () -> Sys.rename "sandbox/d/moved" "sandbox/no/x"; "ok")""",
    # The harness sets OCAML_SA_SWEEP and an empty-valued sibling,
    # and scrubs the absent one, because empty and absent are the
    # pair getenv implementations get wrong.
    "Sys.getenv": r"""Sys.getenv "OCAML_SA_SWEEP" ^ "/["
      ^ Sys.getenv "OCAML_SA_SWEEP_EMPTY" ^ "]|"
      ^ scaught (fun () -> Sys.getenv "OCAML_SA_SWEEP_ABSENT") ^ "|"
      ^ scaught (fun () -> Sys.getenv "")""",
    "Sys.getenv_opt": r"""soptstr (Sys.getenv_opt "OCAML_SA_SWEEP") ^ "/"
      ^ soptstr (Sys.getenv_opt "OCAML_SA_SWEEP_EMPTY") ^ "/"
      ^ soptstr (Sys.getenv_opt "OCAML_SA_SWEEP_ABSENT")""",
    # Exit codes compare for real; anything the child prints goes
    # to a file or /dev/null, never into the one-line-per-case
    # stdout. The redirected samples also prove the child inherits
    # this process's directory and environment, and a shell killed
    # by a signal answers 255, not 128+n.
    "Sys.command": r"""sreset ();
      let codes = List.map Sys.command
        ["true"; "false"; "exit 3"; "exit 255"; "";
         "no-such-command-xyz 2>/dev/null"; "kill -9 $$";
         "kill -TERM $$"] in
      let c1 = Sys.command "printf %s child-output > sandbox/out.txt" in
      let c2 = Sys.command "printf %s \"$OCAML_SA_SWEEP\" > sandbox/env.txt" in
      let c3 = Sys.command "printf %s to-stderr 2> sandbox/err.txt >&2; exit 7" in
      sl codes ^ "/" ^ si c1 ^ ":" ^ sread "sandbox/out.txt" ^ "/"
      ^ si c2 ^ ":" ^ sread "sandbox/env.txt" ^ "/"
      ^ si c3 ^ ":" ^ sread "sandbox/err.txt" """,
    # CPU seconds: non-negative, nowhere near a day, and a busy
    # loop never moves it backwards. The values themselves are
    # the one thing about Sys no two runs share.
    "Sys.time": r"""let t1 = Sys.time () in
      let r = ref 0 in
      for i = 1 to 2000000 do r := !r + i mod 7 done;
      let t2 = Sys.time () in
      sb (t1 >= 0.) ^ "/" ^ sb (t2 >= t1) ^ "/" ^ sb (t2 < 86400.)
      ^ "/" ^ sb (!r > 0)""",
    # chdir moves relative paths with it and the case puts the
    # directory back before it returns, though sreset would catch
    # it anyway. getcwd after the move is the one absolute path
    # both sides really do share, so it compares in full.
    "Sys.chdir": r"""sreset ();
      Sys.mkdir "sandbox/sub" 0o755; swrite "sandbox/f" "x";
      let missing = scaught (fun () -> Sys.chdir "sandbox/missing"; "ok") in
      let afile = scaught (fun () -> Sys.chdir "sandbox/f"; "ok") in
      Sys.chdir "sandbox/sub";
      let here = Sys.getcwd () in
      swrite "made-here" "deep";
      let parent = Sys.file_exists "../f" in
      Sys.chdir sroot;
      here ^ "/" ^ sread "sandbox/sub/made-here" ^ "/" ^ sb parent
      ^ "|" ^ missing ^ "|" ^ afile""",
    "Sys.mkdir": r"""sreset ();
      Sys.mkdir "sandbox/d" 0o755;
      Sys.mkdir "sandbox/tight" 0o711;
      Sys.mkdir "sandbox/d/inner" 0o755;
      sb (Sys.is_directory "sandbox/d/inner") ^ "/"
      ^ sperm "sandbox/d" ^ "/" ^ sperm "sandbox/tight" ^ "|"
      ^ scaught (fun () -> Sys.mkdir "sandbox/d" 0o755; "ok") ^ "|"
      ^ scaught (fun () -> Sys.mkdir "sandbox/no/inner" 0o755; "ok")""",
    "Sys.rmdir": r"""sreset ();
      Sys.mkdir "sandbox/d" 0o755; Sys.mkdir "sandbox/full" 0o755;
      swrite "sandbox/full/f" "x"; swrite "sandbox/f" "x";
      Sys.rmdir "sandbox/d";
      sb (Sys.file_exists "sandbox/d") ^ "|"
      ^ scaught (fun () -> Sys.rmdir "sandbox/full"; "ok") ^ "|"
      ^ scaught (fun () -> Sys.rmdir "sandbox/missing"; "ok") ^ "|"
      ^ scaught (fun () -> Sys.rmdir "sandbox/f"; "ok")""",
    # main() pins both runs to the sweep work directory, so this
    # is a real comparison, not a shape check.
    "Sys.getcwd": r"""sreset (); Sys.getcwd () ^ "/" ^ sb (Sys.getcwd () = sroot)""",
    # Directory order is the filesystem's business and the sandbox
    # gets rebuilt between runs, so the names sort before they
    # print; what the case proves is the set, dotfiles included
    # and . and .. excluded.
    "Sys.readdir": r"""sreset ();
      Sys.mkdir "sandbox/empty" 0o755;
      List.iter (fun n -> swrite ("sandbox/" ^ n) "x")
        ["b.txt"; "a"; ".hidden"; "with space"; "z"];
      Sys.mkdir "sandbox/subdir" 0o755;
      sstrs (List.sort compare (Array.to_list (Sys.readdir "sandbox")))
      ^ "/" ^ si (Array.length (Sys.readdir "sandbox/empty")) ^ "|"
      ^ scaught (fun () -> si (Array.length (Sys.readdir "sandbox/missing"))) ^ "|"
      ^ scaught (fun () -> si (Array.length (Sys.readdir "sandbox/a")))""",
    # False in a script and false in a binary, and the ref really
    # is writable -- the case restores it before returning.
    "Sys.interactive": r"""let before = !Sys.interactive in
      Sys.interactive := true;
      let during = !Sys.interactive in
      Sys.interactive := before;
      sb before ^ "/" ^ sb during ^ "/" ^ sb !Sys.interactive""",
    "Sys.os_type": r"""Sys.os_type""",
    "Sys.unix": r"""sb Sys.unix""",
    "Sys.win32": r"""sb Sys.win32""",
    "Sys.cygwin": r"""sb Sys.cygwin""",
    "Sys.word_size": r"""si Sys.word_size""",
    "Sys.int_size": r"""si Sys.int_size ^ "/" ^ sb (Sys.int_size = Sys.word_size - 1)""",
    "Sys.big_endian": r"""sb Sys.big_endian""",
    "Sys.max_string_length": r"""si Sys.max_string_length""",
    "Sys.max_array_length": r"""si Sys.max_array_length""",
    "Sys.max_floatarray_length": r"""si Sys.max_floatarray_length""",
    "Sys.runtime_variant": r""" "[" ^ Sys.runtime_variant () ^ "]" """,
    # Every field compares verbatim except l, the stack limit,
    # which is where the reference itself gives the game away:
    # bytecode `ocaml` reports l=1048576 and a stock native binary
    # reports l=0, and ours matches the native one (checked with
    # ocamlopt when this case was written). Masking that one value
    # while still requiring it to be a non-negative number keeps
    # the case honest about the twelve fields that must agree.
    "Sys.runtime_parameters": r"""String.concat ","
        (List.map
           (fun f ->
             match String.split_on_char '=' f with
             | ["l"; v] -> "l=" ^ (if int_of_string v >= 0 then "<n>" else "<neg>")
             | _ -> f)
           (String.split_on_char ',' (Sys.runtime_parameters ())))""",
    "Sys.ocaml_version": r"""Sys.ocaml_version""",
    "Sys.development_version": r"""sb Sys.development_version""",
    "Sys.ocaml_release": r"""let r = Sys.ocaml_release in
      si r.Sys.major ^ "." ^ si r.Sys.minor ^ "." ^ si r.Sys.patchlevel
      ^ "/" ^ (match r.Sys.extra with
               | None -> "None"
               | Some (Sys.Plus, s) -> "+" ^ s
               | Some (Sys.Tilde, s) -> "~" ^ s)""",
    # Both warning cases restore the default before returning, so
    # neither depends on the order the .mli declares them in.
    "Sys.enable_runtime_warnings": r"""let a = Sys.runtime_warnings_enabled () in
      Sys.enable_runtime_warnings true;
      let b = Sys.runtime_warnings_enabled () in
      Sys.enable_runtime_warnings false;
      sb a ^ "/" ^ sb b ^ "/" ^ sb (Sys.runtime_warnings_enabled ())""",
    "Sys.runtime_warnings_enabled": r"""Sys.enable_runtime_warnings false;
      let a = Sys.runtime_warnings_enabled () in
      Sys.enable_runtime_warnings true;
      let b = Sys.runtime_warnings_enabled () in
      Sys.enable_runtime_warnings false;
      sb a ^ "/" ^ sb b""",
    "Sys.opaque_identity": r"""let s = "op" ^ "aque" in
      let r = ref 7 in
      si (Sys.opaque_identity 42) ^ "/" ^ Sys.opaque_identity s ^ "/"
      ^ sb (Sys.opaque_identity s == s) ^ "/"
      ^ sb (Sys.opaque_identity r == r) ^ "/"
      ^ sb (Sys.opaque_identity (fun x -> x + 1) 41 = 42)""",

    # Filename, vendored from the official source. The pure path
    # functions get the inputs path code gets wrong -- trailing
    # slashes, the root, dotfiles, empty extensions, doubled
    # separators -- rather than one well-behaved sample each.
    "Filename.current_dir_name": r"""Filename.current_dir_name""",
    "Filename.parent_dir_name": r"""Filename.parent_dir_name""",
    "Filename.dir_sep": r"""Filename.dir_sep""",
    "Filename.concat": r"""sstrs (List.map (fun (a, b) -> Filename.concat a b)
        [("a", "b"); ("a/", "b"); ("", "b"); ("a", "/b"); ("/", "b");
         (".", "b"); ("a//", "b"); ("a", ""); ("a/b", "c/d")])""",
    "Filename.is_relative": r"""sstrs (List.map (fun s -> sb (Filename.is_relative s))
        ["a/b"; "/a"; ""; "./a"; "../a"; "/"; "a"])""",
    "Filename.is_implicit": r"""sstrs (List.map (fun s -> sb (Filename.is_implicit s))
        ["a/b"; "/a"; "./a"; "../a"; "."; ".."; ""; ".hidden"; "a"])""",
    "Filename.check_suffix": r"""sstrs (List.map (fun (a, b) -> sb (Filename.check_suffix a b))
        [("x.ml", ".ml"); ("x.ml", "ml"); ("x.ml", ""); ("x", ".ml");
         (".ml", ".ml"); ("x.ML", ".ml"); ("", ""); ("x.ml", "x.ml")])""",
    "Filename.chop_suffix": r"""Filename.chop_suffix "dir/x.ml" ".ml" ^ "/["
      ^ Filename.chop_suffix "x.ml" "x.ml" ^ "]/"
      ^ Filename.chop_suffix "x" "" ^ "|"
      ^ scaught (fun () -> Filename.chop_suffix "x.ml" ".mli")""",
    "Filename.chop_suffix_opt": r"""sstrs (List.map
        (fun (suff, s) -> soptstr (Filename.chop_suffix_opt ~suffix:suff s))
        [(".ml", "x.ml"); (".mli", "x.ml"); ("", "x"); ("x", "x")])""",
    "Filename.extension": r"""sstrs (List.map (fun s -> "[" ^ Filename.extension s ^ "]")
        ["a.tar.gz"; "a."; ".hidden"; ".hidden.ml"; "a"; "dir.x/file";
         "dir/file.ml"; "..ml"; "."; ".."; "a..b"; ""])""",
    "Filename.remove_extension": r"""sstrs (List.map Filename.remove_extension
        ["a.tar.gz"; "a."; ".hidden"; "a"; "dir.x/file"; "dir/f.ml"; "..ml"])""",
    "Filename.chop_extension": r"""Filename.chop_extension "dir/f.tar.gz" ^ "|"
      ^ scaught (fun () -> Filename.chop_extension "noext") ^ "|"
      ^ scaught (fun () -> Filename.chop_extension ".hidden")""",
    "Filename.basename": r"""sstrs (List.map (fun s -> "[" ^ Filename.basename s ^ "]")
        ["/a/b/c"; "/a/b/"; "/"; "a"; "a/"; "."; ".."; "a//b"; "//";
         "/a"; "a/b.c"])""",
    "Filename.dirname": r"""sstrs (List.map (fun s -> "[" ^ Filename.dirname s ^ "]")
        ["/a/b/c"; "/a/b/"; "/"; "a"; "a/"; "."; ".."; "a//b"; "//";
         "/a"; "a/b"])""",
    "Filename.null": r"""let ic = open_in_bin Filename.null in
      let r = scaught (fun () -> si (input_byte ic)) in
      close_in ic;
      let oc = open_out_bin Filename.null in
      output_string oc "discarded"; close_out oc;
      Filename.null ^ "/" ^ r""",
    # Temporary names carry real randomness, so only the contract
    # prints: the directory asked for, the prefix and suffix kept
    # with something between them, an empty file that exists with
    # 0600 permissions, and a second call that does not reuse the
    # first name. The default directory is the harness's TMPDIR,
    # so the default-directory sample is contained too, and every
    # file a case creates here it also removes.
    "Filename.temp_file": r"""sreset ();
      let p = Filename.temp_file ~temp_dir:"sandbox" "pre-" ".tmp" in
      let q = Filename.temp_file ~temp_dir:"sandbox" "pre-" ".tmp" in
      let shape x =
        Filename.dirname x ^ ":"
        ^ sb (String.starts_with ~prefix:"pre-"
                (Filename.basename x))
        ^ sb (Filename.check_suffix x ".tmp")
        ^ sb (String.length (Filename.basename x)
              > String.length "pre-.tmp")
      in
      let d = Filename.temp_file "sweep-" ".tmp" in
      let r = shape p ^ "/" ^ sb (Sys.file_exists p) ^ "/["
              ^ sread p ^ "]/" ^ sperm p ^ "/" ^ sb (p <> q) ^ "/"
              ^ sb (Filename.dirname d = Filename.get_temp_dir_name ())
              ^ "/" ^ sperm d in
      Sys.remove p; Sys.remove q; Sys.remove d; r""",
    "Filename.open_temp_file": r"""sreset ();
      let p, oc = Filename.open_temp_file ~temp_dir:"sandbox" "op-" ".dat" in
      output_string oc "written"; close_out oc;
      let p2, oc2 = Filename.open_temp_file ~mode:[Open_binary]
                      ~perms:0o640 ~temp_dir:"sandbox" "op-" "" in
      output_string oc2 "a\000b"; close_out oc2;
      let r = Filename.dirname p ^ ":" ^ sb (Filename.check_suffix p ".dat")
              ^ "/" ^ sread p ^ "/" ^ sperm p ^ "/" ^ sesc (sread p2)
              ^ "/" ^ sperm p2 ^ "|"
              ^ (try
                   let x, c =
                     Filename.open_temp_file ~temp_dir:"sandbox/no" "x" "" in
                   close_out_noerr c; x
                 with Sys_error e ->
                   (* The random name it tried is in the message, so
                      only the error itself can print. *)
                   let i = String.rindex e ':' in
                   "Sys_error<temp-path>"
                   ^ String.sub e i (String.length e - i)) in
      Sys.remove p; Sys.remove p2; r""",
    "Filename.get_temp_dir_name": r"""Filename.get_temp_dir_name () ^ "/"
      ^ sb (Filename.get_temp_dir_name () = Sys.getenv "TMPDIR")""",
    "Filename.set_temp_dir_name": r"""sreset ();
      let old = Filename.get_temp_dir_name () in
      let mine = sroot ^ "/sandbox" in
      Filename.set_temp_dir_name mine;
      let during = Filename.get_temp_dir_name () in
      let p = Filename.temp_file "set-" ".tmp" in
      let landed = Filename.dirname p in
      Sys.remove p;
      Filename.set_temp_dir_name old;
      sb (during = mine) ^ "/" ^ sb (landed = mine) ^ "/"
      ^ sb (Filename.get_temp_dir_name () = old)""",
    # Deprecated, and a snapshot from startup rather than a view of
    # set_temp_dir_name -- both sides started under the harness's
    # TMPDIR, so the value itself compares.
    "Filename.temp_dir_name": r"""Filename.temp_dir_name ^ "/"
      ^ sb (Filename.temp_dir_name = Sys.getenv "TMPDIR")""",
    "Filename.quote": r"""sstrs (List.map Filename.quote
        [""; "abc"; "a b"; "a'b"; "a\"b"; "$HOME"; "a;b"; "a\\b";
         "'"; "a'b'c"; "-n"; "~user"])""",
    "Filename.quote_command": r"""sstrs
        [Filename.quote_command "echo" [];
         Filename.quote_command "echo" ["a b"; "c"];
         Filename.quote_command "cat" ~stdin:"in.txt" [];
         Filename.quote_command "echo" ~stdout:"out.txt" ["x"];
         Filename.quote_command "echo" ~stderr:"err.txt" ["x"];
         Filename.quote_command "echo" ~stdout:"both.txt"
           ~stderr:"both.txt" ["x"];
         Filename.quote_command "echo" ~stdout:"o" ~stderr:"e" ["x"];
         Filename.quote_command "my cmd" ["a'b"]]""",

    # In_channel, also vendored, so most of these prove the
    # official wrappers sit correctly on our channels: options at
    # end of input instead of exceptions, int64 positions, and
    # with_open closing the channel even when the body raises.
    "In_channel.stdin": r"""sb (In_channel.stdin == stdin)""",
    "In_channel.open_bin": r"""sreset ();
      swrite "sandbox/f" "a\r\nb\000c";
      let ic = In_channel.open_bin "sandbox/f" in
      let s = In_channel.input_all ic in
      In_channel.close ic;
      sesc s ^ "|"
      ^ scaught (fun () -> ignore (In_channel.open_bin "sandbox/missing"); "ok")""",
    "In_channel.open_text": r"""sreset ();
      swrite "sandbox/f" "a\r\nb\n";
      let ic = In_channel.open_text "sandbox/f" in
      let a = In_channel.input_line ic in
      let b = In_channel.input_line ic in
      In_channel.close ic;
      sesc (Option.get a) ^ "/" ^ soptstr b""",
    "In_channel.open_gen": r"""sreset ();
      swrite "sandbox/f" "data";
      let ic = In_channel.open_gen [Open_rdonly; Open_binary] 0 "sandbox/f" in
      let s = In_channel.input_all ic in
      In_channel.close ic;
      let ic = In_channel.open_gen [Open_creat; Open_rdonly] 0o640 "sandbox/new" in
      let n = In_channel.length ic in
      In_channel.close ic;
      s ^ "/" ^ Int64.to_string n ^ "/" ^ sb (Sys.file_exists "sandbox/new")
      ^ "/" ^ sperm "sandbox/new" """,
    "In_channel.with_open_bin": r"""sreset ();
      swrite "sandbox/f" "hello";
      let s = In_channel.with_open_bin "sandbox/f" In_channel.input_all in
      let saved = ref stdin in
      let r = scaught (fun () ->
                In_channel.with_open_bin "sandbox/f"
                  (fun ic -> saved := ic; failwith "body")) in
      s ^ "|" ^ r ^ "|"
      ^ scaught (fun () -> ignore (input_char !saved); "still-open")""",
    "In_channel.with_open_text": r"""sreset ();
      swrite "sandbox/f" "one\ntwo\n";
      In_channel.with_open_text "sandbox/f" (fun ic ->
        let a = In_channel.input_line ic in
        let b = In_channel.input_line ic in
        soptstr a ^ "/" ^ soptstr b)""",
    "In_channel.with_open_gen": r"""sreset ();
      swrite "sandbox/f" "xyz";
      In_channel.with_open_gen [Open_rdonly; Open_binary] 0 "sandbox/f"
        (fun ic -> Int64.to_string (In_channel.length ic) ^ ":"
                   ^ In_channel.input_all ic)""",
    "In_channel.seek": r"""sreset ();
      swrite "sandbox/f" "0123456789";
      let ic = In_channel.open_bin "sandbox/f" in
      In_channel.seek ic 4L;
      let a = In_channel.really_input_string ic 3 in
      In_channel.seek ic 0L;
      let b = In_channel.input_char ic in
      In_channel.seek ic 100L;
      let p = In_channel.pos ic in
      let e = In_channel.input_char ic in
      In_channel.close ic;
      soptstr a ^ "/" ^ (match b with Some c -> String.make 1 c | None -> "None")
      ^ "/" ^ Int64.to_string p ^ "/"
      ^ (match e with Some _ -> "Some" | None -> "None")""",
    "In_channel.pos": r"""sreset ();
      swrite "sandbox/f" "0123456789";
      let ic = In_channel.open_bin "sandbox/f" in
      let p0 = In_channel.pos ic in
      ignore (In_channel.input_line ic);
      let p1 = In_channel.pos ic in
      In_channel.seek ic 3L;
      ignore (In_channel.input_char ic);
      let p2 = In_channel.pos ic in
      In_channel.close ic;
      sjoin Int64.to_string [p0; p1; p2]""",
    "In_channel.length": r"""sreset ();
      swrite "sandbox/f" "0123456789"; swrite "sandbox/e" "";
      let ic = In_channel.open_bin "sandbox/f" in
      ignore (In_channel.input_char ic);
      let n = In_channel.length ic in
      In_channel.close ic;
      let ic = In_channel.open_bin "sandbox/e" in
      let m = In_channel.length ic in
      In_channel.close ic;
      Int64.to_string n ^ "/" ^ Int64.to_string m""",
    "In_channel.close": r"""sreset ();
      swrite "sandbox/f" "x";
      let ic = In_channel.open_bin "sandbox/f" in
      In_channel.close ic;
      In_channel.close ic;
      "double-ok|"
      ^ scaught (fun () -> ignore (input_char ic); "read-closed") ^ "|"
      ^ scaught (fun () -> Int64.to_string (In_channel.length ic))""",
    "In_channel.close_noerr": r"""sreset ();
      swrite "sandbox/f" "x";
      let ic = In_channel.open_bin "sandbox/f" in
      In_channel.close_noerr ic;
      In_channel.close_noerr ic;
      "ok" """,
    "In_channel.input_char": r"""sreset ();
      swrite "sandbox/f" "a\000";
      let ic = In_channel.open_bin "sandbox/f" in
      let show = function Some c -> si (Char.code c) | None -> "None" in
      let a = show (In_channel.input_char ic) in
      let b = show (In_channel.input_char ic) in
      let c = show (In_channel.input_char ic) in
      In_channel.close ic; a ^ "/" ^ b ^ "/" ^ c""",
    "In_channel.input_byte": r"""sreset ();
      swrite "sandbox/f" "\255\000\127";
      let ic = In_channel.open_bin "sandbox/f" in
      let a = In_channel.input_byte ic in
      let b = In_channel.input_byte ic in
      let c = In_channel.input_byte ic in
      let d = In_channel.input_byte ic in
      In_channel.close ic;
      sjoin so [a; b; c; d]""",
    "In_channel.input_line": r"""sreset ();
      swrite "sandbox/f" "one\n\nlast-no-newline";
      let ic = In_channel.open_bin "sandbox/f" in
      let a = In_channel.input_line ic in
      let b = In_channel.input_line ic in
      let c = In_channel.input_line ic in
      let d = In_channel.input_line ic in
      In_channel.close ic;
      sjoin soptstr [a; b; c; d]""",
    "In_channel.input": r"""sreset ();
      swrite "sandbox/f" "0123456789";
      let ic = In_channel.open_bin "sandbox/f" in
      let buf = Bytes.of_string "......" in
      let n = In_channel.input ic buf 1 4 in
      let m = In_channel.input ic buf 0 6 in
      let e = In_channel.input ic buf 0 6 in
      In_channel.close ic;
      si n ^ "/" ^ si m ^ "/" ^ si e ^ "/" ^ Bytes.to_string buf""",
    "In_channel.really_input": r"""sreset ();
      swrite "sandbox/f" "0123456789";
      let ic = In_channel.open_bin "sandbox/f" in
      let buf = Bytes.of_string "...................." in
      let a = In_channel.really_input ic buf 2 4 in
      let b = In_channel.really_input ic buf 0 20 in
      In_channel.close ic;
      sb (a = Some ()) ^ "/" ^ sb (b = None) ^ "/" ^ Bytes.to_string buf""",
    "In_channel.really_input_string": r"""sreset ();
      swrite "sandbox/f" "0123456789";
      let ic = In_channel.open_bin "sandbox/f" in
      let a = In_channel.really_input_string ic 4 in
      let b = In_channel.really_input_string ic 0 in
      let c = In_channel.really_input_string ic 20 in
      In_channel.close ic;
      soptstr a ^ "/" ^ soptstr b ^ "/" ^ soptstr c""",
    # 70000 bytes again, because input_all's growth path only runs
    # when the first buffer was not the whole story, and a digest
    # keeps the printed line short while still checking every byte.
    "In_channel.input_all": r"""sreset ();
      swrite "sandbox/e" "";
      let big = String.init 70000 (fun i -> Char.chr ((i * 13) mod 256)) in
      swrite "sandbox/big" big;
      let ic = In_channel.open_bin "sandbox/e" in
      let e = In_channel.input_all ic in
      In_channel.close ic;
      let ic = In_channel.open_bin "sandbox/big" in
      ignore (In_channel.really_input_string ic 100);
      let s = In_channel.input_all ic in
      let again = In_channel.input_all ic in
      In_channel.close ic;
      "[" ^ e ^ "]/" ^ si (String.length s) ^ ":"
      ^ Digest.to_hex (Digest.string s) ^ "/[" ^ again ^ "]" """,
    # Unix makes no distinction, so what this can prove is that
    # the call is accepted mid-stream and changes nothing.
    "In_channel.set_binary_mode": r"""sreset ();
      swrite "sandbox/f" "a\r\nb";
      let ic = In_channel.open_text "sandbox/f" in
      In_channel.set_binary_mode ic true;
      let s = In_channel.input_all ic in
      In_channel.set_binary_mode ic false;
      In_channel.close ic; sesc s""",

    # Out_channel, vendored the same way. Buffering gets observed
    # through a second channel on the same file rather than taken
    # on faith: buffered bytes are not there yet, flushed and
    # unbuffered ones are.
    "Out_channel.stdout": r"""output_string Out_channel.stdout "[oc-stdout]";
      sb (Out_channel.stdout == stdout)""",
    "Out_channel.stderr": r"""output_string Out_channel.stderr "";
      sb (Out_channel.stderr == stderr)""",
    "Out_channel.open_bin": r"""sreset ();
      swrite "sandbox/f" "old longer content";
      let oc = Out_channel.open_bin "sandbox/f" in
      Out_channel.output_string oc "new\000";
      Out_channel.close oc;
      sesc (sread "sandbox/f") ^ "|"
      ^ scaught (fun () -> ignore (Out_channel.open_bin "sandbox/no/f"); "ok")""",
    "Out_channel.open_text": r"""sreset ();
      let oc = Out_channel.open_text "sandbox/f" in
      Out_channel.output_string oc "a\r\nb\n";
      Out_channel.close oc;
      sesc (sread "sandbox/f") ^ "/" ^ sperm "sandbox/f" """,
    "Out_channel.open_gen": r"""sreset ();
      swrite "sandbox/f" "start-";
      let oc = Out_channel.open_gen [Open_append; Open_binary] 0o644 "sandbox/f" in
      Out_channel.output_string oc "appended";
      Out_channel.close oc;
      let oc = Out_channel.open_gen [Open_creat; Open_excl; Open_wronly] 0o600 "sandbox/new" in
      Out_channel.output_string oc "x";
      Out_channel.close oc;
      sread "sandbox/f" ^ "/" ^ sperm "sandbox/new" ^ "|"
      ^ scaught (fun () ->
          ignore (Out_channel.open_gen [Open_creat; Open_excl; Open_wronly]
                    0o600 "sandbox/new"); "ok")""",
    "Out_channel.with_open_bin": r"""sreset ();
      let n = Out_channel.with_open_bin "sandbox/f" (fun oc ->
                Out_channel.output_string oc "body"; 42) in
      let saved = ref stdout in
      let r = scaught (fun () ->
                Out_channel.with_open_bin "sandbox/g"
                  (fun oc -> saved := oc;
                             Out_channel.output_string oc "partial";
                             failwith "body")) in
      si n ^ "/" ^ sread "sandbox/f" ^ "|" ^ r ^ "/" ^ sread "sandbox/g"
      ^ "|" ^ scaught (fun () -> output_string !saved "x"; "still-open")""",
    "Out_channel.with_open_text": r"""sreset ();
      Out_channel.with_open_text "sandbox/f"
        (fun oc -> Out_channel.output_string oc "text\n");
      sesc (sread "sandbox/f")""",
    "Out_channel.with_open_gen": r"""sreset ();
      swrite "sandbox/f" "a-";
      Out_channel.with_open_gen [Open_append; Open_binary] 0o644 "sandbox/f"
        (fun oc -> Out_channel.output_string oc "b");
      sread "sandbox/f" """,
    # A seek past the end and a write there leaves a hole of NULs,
    # and seeking back overwrites in place without truncating.
    "Out_channel.seek": r"""sreset ();
      let oc = Out_channel.open_bin "sandbox/f" in
      Out_channel.output_string oc "0123456789";
      Out_channel.seek oc 3L;
      Out_channel.output_string oc "XYZ";
      Out_channel.seek oc 14L;
      Out_channel.output_char oc '!';
      Out_channel.close oc;
      sesc (sread "sandbox/f")""",
    "Out_channel.pos": r"""sreset ();
      let oc = Out_channel.open_bin "sandbox/f" in
      let p0 = Out_channel.pos oc in
      Out_channel.output_string oc "hello";
      let p1 = Out_channel.pos oc in
      Out_channel.flush oc;
      let p2 = Out_channel.pos oc in
      Out_channel.seek oc 2L;
      let p3 = Out_channel.pos oc in
      Out_channel.close oc;
      sjoin Int64.to_string [p0; p1; p2; p3]""",
    # length reports the file, not the buffer, so unflushed bytes
    # do not count until they land.
    "Out_channel.length": r"""sreset ();
      let oc = Out_channel.open_bin "sandbox/f" in
      Out_channel.output_string oc "hello";
      let a = Out_channel.length oc in
      Out_channel.flush oc;
      let b = Out_channel.length oc in
      Out_channel.seek oc 0L;
      let c = Out_channel.length oc in
      Out_channel.close oc;
      sjoin Int64.to_string [a; b; c]""",
    "Out_channel.close": r"""sreset ();
      let oc = Out_channel.open_bin "sandbox/f" in
      Out_channel.output_string oc "x";
      Out_channel.close oc;
      Out_channel.close oc;
      Out_channel.flush oc;
      sread "sandbox/f" ^ "|"
      ^ scaught (fun () -> Out_channel.output_string oc "y"; "wrote-closed")
      ^ "|" ^ scaught (fun () ->
                let c = open_out_bin "/dev/full" in
                output_string c "x"; Out_channel.close c; "full-ok")""",
    "Out_channel.close_noerr": r"""sreset ();
      let oc = open_out_bin "/dev/full" in
      output_string oc "x";
      Out_channel.close_noerr oc;
      Out_channel.close_noerr oc;
      "ok" """,
    "Out_channel.flush": r"""sreset ();
      let oc = Out_channel.open_bin "sandbox/f" in
      Out_channel.output_string oc "hi";
      let before = sread "sandbox/f" in
      Out_channel.flush oc;
      let after = sread "sandbox/f" in
      Out_channel.close oc;
      "[" ^ before ^ "]/" ^ after ^ "|"
      ^ scaught (fun () ->
          let c = open_out_bin "/dev/full" in
          output_string c "x";
          let r = scaught (fun () -> Out_channel.flush c; "ok") in
          close_out_noerr c; r)""",
    # flush_all reaches every open channel and swallows the
    # /dev/full error instead of letting it stop the others.
    "Out_channel.flush_all": r"""sreset ();
      let a = Out_channel.open_bin "sandbox/a" in
      let b = Out_channel.open_bin "sandbox/b" in
      let full = open_out_bin "/dev/full" in
      Out_channel.output_string a "aaa";
      Out_channel.output_string b "bbb";
      output_string full "x";
      Out_channel.flush_all ();
      let r = sread "sandbox/a" ^ "/" ^ sread "sandbox/b" in
      close_out_noerr full; Out_channel.close a; Out_channel.close b; r""",
    "Out_channel.output_char": r"""sreset ();
      let oc = Out_channel.open_bin "sandbox/f" in
      List.iter (Out_channel.output_char oc) ['a'; '\000'; '\255'; '\n'];
      Out_channel.close oc; sesc (sread "sandbox/f")""",
    "Out_channel.output_byte": r"""sreset ();
      let oc = Out_channel.open_bin "sandbox/f" in
      List.iter (Out_channel.output_byte oc) [0; 65; 255; 300; -1];
      Out_channel.close oc; sesc (sread "sandbox/f")""",
    "Out_channel.output_string": r"""sreset ();
      let oc = Out_channel.open_bin "sandbox/f" in
      Out_channel.output_string oc "";
      Out_channel.output_string oc (String.make 70000 's');
      Out_channel.output_string oc "end";
      Out_channel.close oc;
      let s = sread "sandbox/f" in
      si (String.length s) ^ ":" ^ Digest.to_hex (Digest.string s)""",
    "Out_channel.output_bytes": r"""sreset ();
      let oc = Out_channel.open_bin "sandbox/f" in
      Out_channel.output_bytes oc (Bytes.of_string "by\000tes");
      Out_channel.close oc; sesc (sread "sandbox/f")""",
    "Out_channel.output": r"""sreset ();
      let oc = Out_channel.open_bin "sandbox/f" in
      Out_channel.output oc (Bytes.of_string "0123456789") 2 4;
      Out_channel.output oc (Bytes.of_string "abc") 3 0;
      let bad = scaught (fun () ->
                  Out_channel.output oc (Bytes.of_string "abc") 2 5; "ok") in
      Out_channel.close oc;
      sread "sandbox/f" ^ "|" ^ bad""",
    "Out_channel.output_substring": r"""sreset ();
      let oc = Out_channel.open_bin "sandbox/f" in
      Out_channel.output_substring oc "0123456789" 7 3;
      let bad = scaught (fun () ->
                  Out_channel.output_substring oc "abc" (-1) 1; "ok") in
      Out_channel.close oc;
      sread "sandbox/f" ^ "|" ^ bad""",
    "Out_channel.set_binary_mode": r"""sreset ();
      let oc = Out_channel.open_text "sandbox/f" in
      Out_channel.set_binary_mode oc true;
      Out_channel.output_string oc "a\r\nb";
      Out_channel.set_binary_mode oc false;
      Out_channel.close oc; sesc (sread "sandbox/f")""",
    # Turning buffering off flushes what was pending, and writes
    # after that are visible through another channel at once.
    "Out_channel.set_buffered": r"""sreset ();
      let oc = Out_channel.open_bin "sandbox/f" in
      Out_channel.output_string oc "pending";
      Out_channel.set_buffered oc false;
      let flushed = sread "sandbox/f" in
      Out_channel.output_string oc "+direct";
      let direct = sread "sandbox/f" in
      Out_channel.set_buffered oc true;
      Out_channel.output_string oc "+hidden";
      let hidden = sread "sandbox/f" in
      Out_channel.close oc;
      flushed ^ "/" ^ direct ^ "/" ^ hidden ^ "/" ^ sread "sandbox/f" """,
    "Out_channel.is_buffered": r"""sreset ();
      let oc = Out_channel.open_bin "sandbox/f" in
      let a = Out_channel.is_buffered oc in
      Out_channel.set_buffered oc false;
      let b = Out_channel.is_buffered oc in
      Out_channel.set_buffered oc true;
      let c = Out_channel.is_buffered oc in
      Out_channel.close oc;
      sb a ^ "/" ^ sb b ^ "/" ^ sb c ^ "/"
      ^ sb (Out_channel.is_buffered stdout) ^ "/"
      ^ sb (Out_channel.is_buffered stderr)""",

    # Stdlib's own input/output section, enumerated from
    # stdlib.mli between its {1 Input/output} and {1 References}
    # headings, LargeFile included. These are the channels
    # themselves rather than wrappers, so the cases go after the
    # buffer: positions that account for buffered bytes, short
    # reads that keep what they got, error text, and the standard
    # streams as the pipes the harness really gave us.
    #
    # stdin is a pipe carrying the harness's script, and the
    # read_* cases below consume it in .mli order -- read_line,
    # then read_int_opt twice, then read_int three times, the last
    # at end of input. Nothing before them may read stdin, which
    # is why this case only asks a pipe for its length and takes
    # the Illegal seek both sides owe it.
    "Stdlib.stdin": r"""sb (stdin == In_channel.stdin) ^ "|"
      ^ scaught (fun () -> si (in_channel_length stdin))""",
    "Stdlib.stdout": r"""output_string stdout "[stdout]";
      sb (stdout == Out_channel.stdout) ^ "|"
      ^ scaught (fun () -> si (out_channel_length stdout))""",
    "Stdlib.stderr": r"""sb (stderr == Out_channel.stderr) ^ "/"
      ^ sb (stderr != stdout)""",
    # The print family writes to the real stdout, in the middle of
    # the case's own line, and returns a marker after it. The two
    # newline cases are the exception the format has to absorb:
    # each one really does end a line early, so the sweep prints
    # two more lines than it has cases, and main() reports lines
    # and cases as the different numbers they are.
    "Stdlib.print_char": r"""print_char 'P'; print_char 'c'; ":done" """,
    "Stdlib.print_string": r"""print_string "printed "; print_string ""; ":done" """,
    "Stdlib.print_bytes": r"""print_bytes (Bytes.of_string "bytes-out"); ":done" """,
    "Stdlib.print_int": r"""print_int 42; print_char '/'; print_int (-7);
      print_char '/'; print_int max_int; print_char '/';
      print_int min_int; ":done" """,
    "Stdlib.print_float": r"""print_float 1.5; print_char '/'; print_float (-0.25);
      print_char '/'; print_float 1e20; print_char '/';
      print_float infinity; ":done" """,
    "Stdlib.print_endline": r"""print_endline "endline-text"; "after-endline" """,
    "Stdlib.print_newline": r"""print_string "before"; print_newline ();
      "after-newline" """,
    # The prerr family can only prove here that it accepts its
    # argument and returns, because the sweep compares stdout and
    # stock's stderr carries its script warnings besides. The IO
    # harness is where stderr gets compared byte for byte; these
    # cases keep the enumeration honest about the names existing
    # and not crashing, and no more than that.
    "Stdlib.prerr_char": r"""prerr_char 'e'; "unit" """,
    "Stdlib.prerr_string": r"""prerr_string "sweep-stderr "; "unit" """,
    "Stdlib.prerr_bytes": r"""prerr_bytes (Bytes.of_string "bytes "); "unit" """,
    "Stdlib.prerr_int": r"""prerr_int (-42); "unit" """,
    "Stdlib.prerr_float": r"""prerr_float 2.5; "unit" """,
    "Stdlib.prerr_endline": r"""prerr_endline "sweep-stderr-endline"; "unit" """,
    "Stdlib.prerr_newline": r"""prerr_newline (); "unit" """,
    # The stdin script, in the order main() writes it:
    # "hello stdin", "not-an-int", "0x2a", "-17", "12x", "2.5e2",
    # "not-a-float", "3.25", and then the Scanf tail that main()
    # moves to the end of the run. Each reader takes the lines the
    # comments here promise it, so changing one case means changing
    # the script. read_float used to end at end of input; it reads a
    # real float now, and the Scanf cases own the end of the script
    # and the End_of_file past it.
    "Stdlib.read_line": r"""let s = read_line () in
      "[" ^ s ^ "]/" ^ si (String.length s)""",
    "Stdlib.read_int_opt": r"""let a = read_int_opt () in
      let b = read_int_opt () in
      so a ^ "/" ^ so b""",
    "Stdlib.read_int": r"""let a = read_int () in
      let b = scaught (fun () -> si (read_int ())) in
      si a ^ "|" ^ b""",
    "Stdlib.read_float_opt": r"""(match read_float_opt () with Some x -> sfl x | None -> "none")""",
    "Stdlib.read_float": r"""scaught (fun () -> sfl (read_float ())) ^ "|" ^ scaught (fun () -> sfl (read_float ()))""",
    "Stdlib.open_out": r"""sreset ();
      swrite "sandbox/f" "old longer";
      let oc = open_out "sandbox/f" in
      output_string oc "a\r\nb";
      close_out oc;
      sesc (sread "sandbox/f") ^ "/" ^ sperm "sandbox/f" ^ "|"
      ^ scaught (fun () -> ignore (open_out "sandbox"); "ok")""",
    "Stdlib.open_out_bin": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      output_string oc "x";
      close_out oc;
      sperm "sandbox/f" ^ "|"
      ^ scaught (fun () -> ignore (open_out_bin "sandbox/no/f"); "ok")""",
    # The flags that change what a program can observe without
    # the Unix module: append against truncate, excl refusing an
    # existing file, creat with permissions (read back through
    # stat, under the harness's fixed umask), and wronly without
    # creat refusing a missing one.
    "Stdlib.open_out_gen": r"""sreset ();
      let oc = open_out_gen [Open_wronly; Open_creat; Open_trunc; Open_binary]
                 0o640 "sandbox/f" in
      output_string oc "first";
      close_out oc;
      let perms = sperm "sandbox/f" in
      let oc = open_out_gen [Open_append; Open_binary] 0o644 "sandbox/f" in
      output_string oc "-appended";
      close_out oc;
      let oc = open_out_gen [Open_wronly; Open_binary] 0o644 "sandbox/f" in
      output_string oc "XX";
      close_out oc;
      perms ^ "/" ^ sread "sandbox/f" ^ "|"
      ^ scaught (fun () ->
          ignore (open_out_gen [Open_wronly] 0o644 "sandbox/missing"); "ok")
      ^ "|"
      ^ scaught (fun () ->
          ignore (open_out_gen [Open_wronly; Open_creat; Open_excl]
                    0o644 "sandbox/f"); "ok")""",
    "Stdlib.flush": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      output_string oc "buffered";
      let before = sread "sandbox/f" in
      flush oc;
      flush oc;
      let after = sread "sandbox/f" in
      close_out oc;
      flush oc;
      "[" ^ before ^ "]/" ^ after""",
    "Stdlib.flush_all": r"""sreset ();
      let a = open_out_bin "sandbox/a" in
      let full = open_out_bin "/dev/full" in
      output_string a "landed";
      output_string full "x";
      flush_all ();
      let r = sread "sandbox/a" in
      close_out_noerr full; close_out a; r""",
    "Stdlib.output_char": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      for i = 0 to 255 do output_char oc (Char.chr i) done;
      close_out oc;
      let s = sread "sandbox/f" in
      si (String.length s) ^ ":" ^ Digest.to_hex (Digest.string s)""",
    "Stdlib.output_string": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      output_string oc (String.make 65535 'a');
      output_string oc (String.make 65537 'b');
      close_out oc;
      let s = sread "sandbox/f" in
      si (String.length s) ^ ":" ^ Digest.to_hex (Digest.string s)""",
    "Stdlib.output_bytes": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      output_bytes oc (Bytes.init 1000 (fun i -> Char.chr (i mod 256)));
      close_out oc;
      Digest.to_hex (Digest.file "sandbox/f")""",
    "Stdlib.output": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      let b = Bytes.of_string "0123456789" in
      output oc b 0 10;
      output oc b 10 0;
      let e1 = scaught (fun () -> output oc b (-1) 1; "ok") in
      let e2 = scaught (fun () -> output oc b 0 11; "ok") in
      let e3 = scaught (fun () -> output oc b 5 (-1); "ok") in
      close_out oc;
      sread "sandbox/f" ^ "|" ^ e1 ^ "," ^ e2 ^ "," ^ e3""",
    "Stdlib.output_substring": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      output_substring oc "0123456789" 3 4;
      let e = scaught (fun () -> output_substring oc "abc" 2 2; "ok") in
      close_out oc;
      sread "sandbox/f" ^ "|" ^ e""",
    "Stdlib.output_byte": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      List.iter (output_byte oc) [65; 256; -256; 511; -1];
      close_out oc; sesc (sread "sandbox/f")""",
    # Four big-endian bytes, truncated to 32 bits, read back raw
    # so the byte order itself is what prints.
    "Stdlib.output_binary_int": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      List.iter (output_binary_int oc)
        [0x01020304; -1; 0; (1 lsl 32) + 5; -0x80000000];
      close_out oc; sesc (sread "sandbox/f")""",
    "Stdlib.seek_out": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      output_string oc "0123456789";
      seek_out oc 0;
      output_string oc "AB";
      seek_out oc 20;
      output_char oc 'z';
      close_out oc;
      sesc (sread "sandbox/f")""",
    "Stdlib.pos_out": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      output_string oc (String.make 70000 'x');
      let a = pos_out oc in
      output_string oc "y";
      let b = pos_out oc in
      seek_out oc 10;
      let c = pos_out oc in
      close_out oc;
      sl [a; b; c]""",
    "Stdlib.out_channel_length": r"""sreset ();
      swrite "sandbox/f" "0123456789";
      let oc = open_out_gen [Open_wronly; Open_binary] 0o644 "sandbox/f" in
      let a = out_channel_length oc in
      output_string oc "xy";
      let b = out_channel_length oc in
      flush oc;
      let c = out_channel_length oc in
      close_out oc;
      sl [a; b; c]""",
    "Stdlib.close_out": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      output_string oc "flushed-by-close";
      close_out oc;
      close_out oc;
      sread "sandbox/f" ^ "|"
      ^ scaught (fun () -> output_char oc 'x'; "ok") ^ "|"
      ^ scaught (fun () ->
          let c = open_out_bin "/dev/full" in
          output_string c "x"; close_out c; "ok")""",
    "Stdlib.close_out_noerr": r"""let oc = open_out_bin "/dev/full" in
      output_string oc "x";
      close_out_noerr oc;
      close_out_noerr oc;
      "ok" """,
    "Stdlib.set_binary_mode_out": r"""sreset ();
      let oc = open_out "sandbox/f" in
      set_binary_mode_out oc true;
      output_string oc "a\r\nb";
      set_binary_mode_out oc false;
      close_out oc; sesc (sread "sandbox/f")""",
    "Stdlib.open_in": r"""sreset ();
      swrite "sandbox/f" "a\r\nb\n";
      let ic = open_in "sandbox/f" in
      let a = input_line ic in
      close_in ic;
      si (String.length a) ^ "|"
      ^ scaught (fun () -> ignore (open_in "sandbox/missing"); "ok")""",
    # A directory opens and then refuses the read, which is the
    # shape of error a program that trusts open_in gets.
    "Stdlib.open_in_bin": r"""sreset ();
      swrite "sandbox/f" "x"; Sys.mkdir "sandbox/d" 0o755;
      let ic = open_in_bin "sandbox/d" in
      let r = scaught (fun () -> si (input_byte ic)) in
      close_in_noerr ic;
      r ^ "|"
      ^ scaught (fun () -> ignore (open_in_bin "sandbox/missing"); "ok")""",
    "Stdlib.open_in_gen": r"""sreset ();
      swrite "sandbox/f" "data";
      let ic = open_in_gen [Open_rdonly; Open_binary] 0 "sandbox/f" in
      let s = really_input_string ic 4 in
      close_in ic;
      let ic = open_in_gen [Open_creat; Open_rdonly] 0o600 "sandbox/new" in
      let n = in_channel_length ic in
      close_in ic;
      s ^ "/" ^ si n ^ "/" ^ sperm "sandbox/new" ^ "|"
      ^ scaught (fun () ->
          ignore (open_in_gen [Open_rdonly] 0 "sandbox/missing"); "ok")""",
    "Stdlib.input_char": r"""sreset ();
      swrite "sandbox/f" "ab";
      let ic = open_in_bin "sandbox/f" in
      let a = input_char ic in
      let b = input_char ic in
      let e = scaught (fun () -> String.make 1 (input_char ic)) in
      let e2 = scaught (fun () -> String.make 1 (input_char ic)) in
      close_in ic;
      String.make 1 a ^ String.make 1 b ^ "|" ^ e ^ "," ^ e2""",
    # CRLF keeps its carriage return on Unix, an empty line is a
    # line, a final line without a newline still returns, and only
    # the read after that is End_of_file. A line longer than the
    # channel buffer comes through the slow path whole.
    "Stdlib.input_line": r"""sreset ();
      swrite "sandbox/f" ("a\r\nb\n\n" ^ String.make 70000 'L' ^ "\nlast");
      let ic = open_in_bin "sandbox/f" in
      let a = input_line ic in
      let b = input_line ic in
      let c = input_line ic in
      let big = input_line ic in
      let last = input_line ic in
      let e = scaught (fun () -> input_line ic) in
      close_in ic;
      sesc a ^ "/" ^ b ^ "/[" ^ c ^ "]/" ^ si (String.length big) ^ ":"
      ^ Digest.to_hex (Digest.string big) ^ "/" ^ last ^ "|" ^ e""",
    "Stdlib.input": r"""sreset ();
      swrite "sandbox/f" (String.make 70000 'i');
      let ic = open_in_bin "sandbox/f" in
      let buf = Bytes.create 70000 in
      let rec drain n =
        let r = input ic buf n (70000 - n) in
        if r = 0 then n else drain (n + r)
      in
      let total = drain 0 in
      let eof = input ic buf 0 10 in
      let zero = input ic buf 0 0 in
      let e1 = scaught (fun () -> si (input ic buf (-1) 1)) in
      let e2 = scaught (fun () -> si (input ic buf 0 70001)) in
      close_in ic;
      si total ^ "/" ^ si eof ^ "/" ^ si zero ^ ":"
      ^ Digest.to_hex (Digest.bytes buf) ^ "|" ^ e1 ^ "," ^ e2""",
    # A short really_input raises End_of_file with the bytes it
    # did get already in the buffer and the position at the end,
    # which is observable and worth pinning.
    "Stdlib.really_input": r"""sreset ();
      swrite "sandbox/f" "0123456789";
      let ic = open_in_bin "sandbox/f" in
      let buf = Bytes.of_string "...................." in
      really_input ic buf 2 4;
      let mid = Bytes.to_string buf in
      let e = scaught (fun () -> really_input ic buf 0 20; "ok") in
      let p = pos_in ic in
      close_in ic;
      mid ^ "|" ^ e ^ "/" ^ Bytes.to_string buf ^ "/" ^ si p""",
    "Stdlib.really_input_string": r"""sreset ();
      swrite "sandbox/f" "0123456789";
      let ic = open_in_bin "sandbox/f" in
      let a = really_input_string ic 4 in
      let z = really_input_string ic 0 in
      let e = scaught (fun () -> really_input_string ic 20) in
      let p = pos_in ic in
      close_in ic;
      a ^ "/[" ^ z ^ "]|" ^ e ^ "/" ^ si p ^ "|"
      ^ scaught (fun () ->
          let c = open_in_bin "sandbox/f" in
          let r = scaught (fun () -> really_input_string c (-1)) in
          close_in c; r)""",
    "Stdlib.input_byte": r"""sreset ();
      swrite "sandbox/f" "\000\127\128\255";
      let ic = open_in_bin "sandbox/f" in
      let a = input_byte ic in
      let b = input_byte ic in
      let c = input_byte ic in
      let d = input_byte ic in
      let e = scaught (fun () -> si (input_byte ic)) in
      close_in ic;
      sl [a; b; c; d] ^ "|" ^ e""",
    # Sign-extended from 32 bits, and a partial int at the end is
    # End_of_file rather than a short value.
    "Stdlib.input_binary_int": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      List.iter (output_binary_int oc) [0x01020304; -1; -0x80000000; 0];
      output_string oc "ab";
      close_out oc;
      let ic = open_in_bin "sandbox/f" in
      let a = input_binary_int ic in
      let b = input_binary_int ic in
      let c = input_binary_int ic in
      let d = input_binary_int ic in
      let e = scaught (fun () -> si (input_binary_int ic)) in
      close_in ic;
      sl [a; b; c; d] ^ "|" ^ e""",
    "Stdlib.seek_in": r"""sreset ();
      swrite "sandbox/f" "0123456789";
      let ic = open_in_bin "sandbox/f" in
      ignore (really_input_string ic 10);
      seek_in ic 5;
      let a = really_input_string ic 2 in
      seek_in ic 100;
      let p = pos_in ic in
      let e = scaught (fun () -> si (input_byte ic)) in
      seek_in ic 0;
      let b = input_char ic in
      close_in ic;
      a ^ "/" ^ si p ^ "|" ^ e ^ "/" ^ String.make 1 b""",
    # pos_in accounts for bytes sitting in the buffer, so reading
    # one byte from a big file moves it by one, not by a bufferful.
    "Stdlib.pos_in": r"""sreset ();
      swrite "sandbox/f" (String.make 70000 'p');
      let ic = open_in_bin "sandbox/f" in
      let p0 = pos_in ic in
      ignore (input_char ic);
      let p1 = pos_in ic in
      ignore (really_input_string ic 69999);
      let p2 = pos_in ic in
      seek_in ic 65536;
      let p3 = pos_in ic in
      close_in ic;
      sl [p0; p1; p2; p3]""",
    "Stdlib.in_channel_length": r"""sreset ();
      swrite "sandbox/f" "0123456789";
      let ic = open_in_bin "sandbox/f" in
      ignore (input_char ic);
      let a = in_channel_length ic in
      let p = pos_in ic in
      close_in ic;
      si a ^ "/" ^ si p ^ "|"
      ^ scaught (fun () -> si (in_channel_length ic))""",
    "Stdlib.close_in": r"""sreset ();
      swrite "sandbox/f" "x";
      let ic = open_in_bin "sandbox/f" in
      close_in ic;
      close_in ic;
      "double-ok|" ^ scaught (fun () -> si (input_byte ic))""",
    "Stdlib.close_in_noerr": r"""sreset ();
      swrite "sandbox/f" "x";
      let ic = open_in_bin "sandbox/f" in
      close_in_noerr ic;
      close_in_noerr ic;
      "ok" """,
    "Stdlib.set_binary_mode_in": r"""sreset ();
      swrite "sandbox/f" "a\r\nb";
      let ic = open_in "sandbox/f" in
      set_binary_mode_in ic true;
      let s = really_input_string ic 4 in
      set_binary_mode_in ic false;
      close_in ic; sesc s""",
    # LargeFile is the int64 spelling of the same positions, so
    # the cases check the two spellings agree on one channel
    # rather than repeating the file work.
    "Stdlib.LargeFile.seek_out": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      output_string oc "0123456789";
      LargeFile.seek_out oc 4L;
      output_string oc "XX";
      LargeFile.seek_out oc 12L;
      output_char oc '!';
      close_out oc; sesc (sread "sandbox/f")""",
    "Stdlib.LargeFile.pos_out": r"""sreset ();
      let oc = open_out_bin "sandbox/f" in
      output_string oc "hello";
      let a = LargeFile.pos_out oc in
      let b = pos_out oc in
      close_out oc;
      Int64.to_string a ^ "/" ^ si b""",
    "Stdlib.LargeFile.out_channel_length": r"""sreset ();
      swrite "sandbox/f" "0123456789";
      let oc = open_out_gen [Open_wronly; Open_binary] 0o644 "sandbox/f" in
      let a = LargeFile.out_channel_length oc in
      close_out oc; Int64.to_string a""",
    "Stdlib.LargeFile.seek_in": r"""sreset ();
      swrite "sandbox/f" "0123456789";
      let ic = open_in_bin "sandbox/f" in
      LargeFile.seek_in ic 7L;
      let a = really_input_string ic 3 in
      LargeFile.seek_in ic 0L;
      let b = input_char ic in
      close_in ic;
      a ^ "/" ^ String.make 1 b""",
    "Stdlib.LargeFile.pos_in": r"""sreset ();
      swrite "sandbox/f" "0123456789";
      let ic = open_in_bin "sandbox/f" in
      ignore (really_input_string ic 3);
      let a = LargeFile.pos_in ic in
      let b = pos_in ic in
      close_in ic;
      Int64.to_string a ^ "/" ^ si b""",
    "Stdlib.LargeFile.in_channel_length": r"""sreset ();
      swrite "sandbox/f" (String.make 70000 'x');
      let ic = open_in_bin "sandbox/f" in
      let a = LargeFile.in_channel_length ic in
      close_in ic; Int64.to_string a""",
})

# The signal constants are abstract negative numbers in sys.ml and
# a program can print them, so each one gets its own line even
# though handlers refuse by name. One generator, because twenty-
# eight hand-written copies of the same case would only invite a
# typo the enumeration would then report as a gap.
for _sig in ["sigabrt", "sigalrm", "sigfpe", "sighup", "sigill",
             "sigint", "sigkill", "sigpipe", "sigquit", "sigsegv",
             "sigterm", "sigusr1", "sigusr2", "sigchld", "sigcont",
             "sigstop", "sigtstp", "sigttin", "sigttou", "sigvtalrm",
             "sigprof", "sigbus", "sigpoll", "sigsys", "sigtrap",
             "sigurg", "sigxcpu", "sigxfsz"]:
    CASES[f"Sys.{_sig}"] = f"si Sys.{_sig}"

# Printf and Format. The conversions themselves live in
# printf_matrix.py, which can run two hundred thousand floats;
# these cases cover the named surface. Format's pp_ family and its
# unprefixed mirror on std_formatter are the same operations, so
# one table of bodies generates both -- the mirror redirects
# std_formatter into a buffer and puts everything back, geometry
# and tag settings included, because a case that sets the margin
# to 12 must not decide how the next case breaks its boxes.
_FORMAT_BODIES = {
    "open_box": 'Format.pp_open_box fmt 2; Format.pp_print_string fmt "a b"; Format.pp_close_box fmt (); ""',
    "close_box": 'Format.pp_open_hvbox fmt 2; Format.pp_print_string fmt "x"; Format.pp_print_space fmt (); Format.pp_print_string fmt "y"; Format.pp_close_box fmt (); ""',
    "open_hbox": 'Format.pp_set_margin fmt 8; Format.pp_open_hbox fmt (); Format.pp_print_string fmt "aaaa"; Format.pp_print_space fmt (); Format.pp_print_string fmt "bbbb"; Format.pp_close_box fmt (); ""',
    "open_vbox": 'Format.pp_open_vbox fmt 3; Format.pp_print_string fmt "a"; Format.pp_print_space fmt (); Format.pp_print_string fmt "b"; Format.pp_close_box fmt (); ""',
    "open_hvbox": 'Format.pp_set_margin fmt 10; Format.pp_open_hvbox fmt 2; Format.pp_print_string fmt "aaaa"; Format.pp_print_space fmt (); Format.pp_print_string fmt "bbbb"; Format.pp_print_space fmt (); Format.pp_print_string fmt "cccc"; Format.pp_close_box fmt (); ""',
    "open_hovbox": 'Format.pp_set_margin fmt 10; Format.pp_open_hovbox fmt 2; Format.pp_print_string fmt "aaaa"; Format.pp_print_space fmt (); Format.pp_print_string fmt "bbbb"; Format.pp_print_space fmt (); Format.pp_print_string fmt "cccc"; Format.pp_close_box fmt (); ""',
    "print_string": 'Format.pp_print_string fmt "hi there"; ""',
    "print_bytes": 'Format.pp_print_bytes fmt (Bytes.of_string "bytes"); ""',
    "print_as": 'Format.pp_set_margin fmt 10; Format.pp_open_hvbox fmt 0; Format.pp_print_as fmt 1 "longstring"; Format.pp_print_space fmt (); Format.pp_print_string fmt "x"; Format.pp_close_box fmt (); ""',
    "print_int": 'Format.pp_print_int fmt (-42); ""',
    "print_float": 'Format.pp_print_float fmt 1.5; Format.pp_print_string fmt "/"; Format.pp_print_float fmt (-0.25); ""',
    "print_char": "Format.pp_print_char fmt 'q'; \"\"",
    "print_bool": 'Format.pp_print_bool fmt true; Format.pp_print_string fmt "/"; Format.pp_print_bool fmt false; ""',
    "print_space": 'Format.pp_print_string fmt "a"; Format.pp_print_space fmt (); Format.pp_print_string fmt "b"; ""',
    "print_cut": 'Format.pp_print_string fmt "a"; Format.pp_print_cut fmt (); Format.pp_print_string fmt "b"; ""',
    "print_break": 'Format.pp_set_margin fmt 8; Format.pp_open_hvbox fmt 2; Format.pp_print_string fmt "aaaa"; Format.pp_print_break fmt 1 4; Format.pp_print_string fmt "bbbb"; Format.pp_close_box fmt (); ""',
    "force_newline": 'Format.pp_print_string fmt "a"; Format.pp_force_newline fmt (); Format.pp_print_string fmt "b"; ""',
    "print_if_newline": 'Format.pp_print_string fmt "a"; Format.pp_print_if_newline fmt (); Format.pp_force_newline fmt (); Format.pp_print_string fmt "b"; ""',
    "print_flush": 'Format.pp_print_string fmt "a"; Format.pp_print_flush fmt (); Format.pp_print_string fmt "b"; ""',
    "print_newline": 'Format.pp_print_string fmt "a"; Format.pp_print_newline fmt (); ""',
    "set_margin": 'Format.pp_set_margin fmt 33; si (Format.pp_get_margin fmt ())',
    "get_margin": 'si (Format.pp_get_margin fmt ())',
    "set_max_indent": 'Format.pp_set_max_indent fmt 9; si (Format.pp_get_max_indent fmt ())',
    "get_max_indent": 'si (Format.pp_get_max_indent fmt ())',
    "set_geometry": 'Format.pp_set_geometry fmt ~max_indent:10 ~margin:50; let g = Format.pp_get_geometry fmt () in si g.Format.max_indent ^ "/" ^ si g.Format.margin ^ "|" ^ scaught (fun () -> Format.pp_set_geometry fmt ~max_indent:60 ~margin:50; "ok")',
    "safe_set_geometry": 'Format.pp_safe_set_geometry fmt ~max_indent:60 ~margin:50; Format.pp_safe_set_geometry fmt ~max_indent:0 ~margin:0; let g = Format.pp_get_geometry fmt () in si g.Format.max_indent ^ "/" ^ si g.Format.margin',
    "update_geometry": 'Format.pp_update_geometry fmt (fun g -> { g with Format.margin = 44 }); let g = Format.pp_get_geometry fmt () in si g.Format.margin ^ "|" ^ scaught (fun () -> Format.pp_update_geometry fmt (fun g -> { g with Format.margin = 1 }); "ok")',
    "get_geometry": 'let g = Format.pp_get_geometry fmt () in si g.Format.max_indent ^ "/" ^ si g.Format.margin',
    "set_max_boxes": 'Format.pp_set_max_boxes fmt 3; si (Format.pp_get_max_boxes fmt ())',
    "get_max_boxes": 'si (Format.pp_get_max_boxes fmt ())',
    "over_max_boxes": 'Format.pp_set_max_boxes fmt 1; Format.pp_open_hvbox fmt 0; Format.pp_open_hvbox fmt 0; let r = sb (Format.pp_over_max_boxes fmt ()) in Format.pp_print_string fmt "deep"; Format.pp_close_box fmt (); Format.pp_close_box fmt (); Format.pp_set_max_boxes fmt 0; r',
    "open_tbox": 'Format.pp_open_tbox fmt (); Format.pp_set_tab fmt (); Format.pp_print_string fmt "a"; Format.pp_print_tab fmt (); Format.pp_print_string fmt "b"; Format.pp_close_tbox fmt (); ""',
    "close_tbox": 'Format.pp_open_tbox fmt (); Format.pp_print_string fmt "x"; Format.pp_close_tbox fmt (); Format.pp_print_string fmt "y"; ""',
    "set_tab": 'Format.pp_open_tbox fmt (); Format.pp_print_string fmt "aa"; Format.pp_set_tab fmt (); Format.pp_print_tbreak fmt 0 0; Format.pp_print_string fmt "b"; Format.pp_print_tab fmt (); Format.pp_print_string fmt "c"; Format.pp_close_tbox fmt (); ""',
    "print_tab": 'Format.pp_open_tbox fmt (); Format.pp_set_tab fmt (); Format.pp_print_string fmt "long"; Format.pp_print_tbreak fmt 0 0; Format.pp_print_tab fmt (); Format.pp_print_string fmt "x"; Format.pp_close_tbox fmt (); ""',
    "print_tbreak": 'Format.pp_open_tbox fmt (); Format.pp_print_string fmt "a"; Format.pp_print_tbreak fmt 2 3; Format.pp_print_string fmt "b"; Format.pp_close_tbox fmt (); ""',
    "set_ellipsis_text": 'Format.pp_set_ellipsis_text fmt "...more"; Format.pp_get_ellipsis_text fmt ()',
    "get_ellipsis_text": 'Format.pp_get_ellipsis_text fmt ()',
    "open_stag": 'Format.pp_set_mark_tags fmt true; Format.pp_open_stag fmt (Format.String_tag "b"); Format.pp_print_string fmt "x"; Format.pp_close_stag fmt (); ""',
    "close_stag": 'Format.pp_set_mark_tags fmt true; Format.pp_open_stag fmt (Format.String_tag "i"); Format.pp_print_string fmt "y"; Format.pp_close_stag fmt (); Format.pp_print_string fmt "z"; ""',
    "set_tags": 'Format.pp_set_tags fmt true; let r = sb (Format.pp_get_mark_tags fmt ()) ^ sb (Format.pp_get_print_tags fmt ()) in Format.pp_open_stag fmt (Format.String_tag "b"); Format.pp_print_string fmt "x"; Format.pp_close_stag fmt (); r',
    "set_print_tags": 'Format.pp_set_print_tags fmt true; sb (Format.pp_get_print_tags fmt ())',
    "set_mark_tags": 'Format.pp_set_mark_tags fmt true; sb (Format.pp_get_mark_tags fmt ())',
    "get_print_tags": 'sb (Format.pp_get_print_tags fmt ())',
    "get_mark_tags": 'sb (Format.pp_get_mark_tags fmt ())',
    "open_tag": 'Format.pp_set_mark_tags fmt true; Format.pp_open_tag fmt "b"; Format.pp_print_string fmt "x"; Format.pp_close_tag fmt (); ""',
    "close_tag": 'Format.pp_set_mark_tags fmt true; Format.pp_open_tag fmt "i"; Format.pp_print_string fmt "y"; Format.pp_close_tag fmt (); ""',
}
for _name, _body in _FORMAT_BODIES.items():
    CASES[f"Format.pp_{_name}"] = f"sfmt (fun fmt -> {_body})"
    # The mirror: same body with the pp_ prefix and the formatter
    # argument removed. Bodies only ever mention fmt as that
    # argument, which is what makes the rewrite safe.
    _std = _body.replace("Format.pp_", "Format.")
    _std = re.sub(r"\bfmt\b\s*", "", _std)
    CASES[f"Format.{_name}"] = f"sstd (fun () -> {_std})"

CASES.update({
    "Format.pp_print_custom_break": 'sfmt (fun fmt -> Format.pp_set_margin fmt 10; Format.pp_open_hvbox fmt 0; Format.pp_print_string fmt "aaaa"; Format.pp_print_custom_break fmt ~fits:("", 1, "") ~breaks:(";", 0, ""); Format.pp_print_string fmt "bbbb"; Format.pp_print_custom_break fmt ~fits:("", 1, "") ~breaks:(";", 0, ""); Format.pp_print_string fmt "cccc"; Format.pp_close_box fmt (); "")',
    "Format.check_geometry": 'sbools [Format.check_geometry { Format.max_indent = 10; margin = 50 }; Format.check_geometry { Format.max_indent = 50; margin = 50 }; Format.check_geometry { Format.max_indent = 1; margin = 50 }]',
    "Format.pp_print_list": 'sesc (Format.asprintf "%a|%a" (Format.pp_print_list Format.pp_print_int) [1;2] (Format.pp_print_list ~pp_sep:(fun f () -> Format.fprintf f ",@ ") Format.pp_print_int) [1;2;3])',
    "Format.pp_print_seq": 'sesc (Format.asprintf "%a" (Format.pp_print_seq ~pp_sep:(fun f () -> Format.pp_print_string f "-") Format.pp_print_int) (List.to_seq [1;2;3]))',
    "Format.pp_print_text": 'sfmt (fun fmt -> Format.pp_set_margin fmt 12; Format.pp_print_text fmt "some text with spaces to wrap"; "")',
    "Format.pp_print_option": 'sesc (Format.asprintf "%a|%a|%a" (Format.pp_print_option Format.pp_print_int) (Some 3) (Format.pp_print_option Format.pp_print_int) None (Format.pp_print_option ~none:(fun f () -> Format.pp_print_string f "nil") Format.pp_print_int) None)',
    "Format.pp_print_result": 'sesc (Format.asprintf "%a|%a" (Format.pp_print_result ~ok:Format.pp_print_int ~error:Format.pp_print_string) (Ok 3) (Format.pp_print_result ~ok:Format.pp_print_int ~error:Format.pp_print_string) (Error "bad"))',
    "Format.pp_print_either": 'sesc (Format.asprintf "%a|%a" (Format.pp_print_either ~left:Format.pp_print_int ~right:Format.pp_print_string) (Either.Left 3) (Format.pp_print_either ~left:Format.pp_print_int ~right:Format.pp_print_string) (Either.Right "r"))',
    "Format.formatter_of_out_channel": 'sreset (); let oc = open_out_bin "sandbox/f" in let fmt = Format.formatter_of_out_channel oc in Format.fprintf fmt "@[<hv>%d@ %s@]@." 1 "x"; close_out oc; sesc (sread "sandbox/f")',
    "Format.std_formatter": 'sstd (fun () -> Format.fprintf Format.std_formatter "std %d@." 1; "")',
    "Format.err_formatter": 'Format.fprintf Format.err_formatter "sweep-err-formatter@."; "unit"',
    "Format.formatter_of_buffer": 'let b = Buffer.create 8 in let fmt = Format.formatter_of_buffer b in Format.fprintf fmt "%d@." 2; sesc (Buffer.contents b)',
    "Format.stdbuf": 'Buffer.clear Format.stdbuf; Format.fprintf Format.str_formatter "in stdbuf"; let a = Buffer.contents Format.stdbuf in ignore (Format.flush_str_formatter ()); a',
    "Format.str_formatter": 'ignore (Format.flush_str_formatter ()); Format.fprintf Format.str_formatter "@[<hv>%d@ x@]" 3; sesc (Format.flush_str_formatter ())',
    "Format.flush_str_formatter": 'ignore (Format.flush_str_formatter ()); Format.fprintf Format.str_formatter "abc"; let a = Format.flush_str_formatter () in a ^ "/" ^ Format.flush_str_formatter () ^ "/"',
    "Format.make_formatter": 'let b = Buffer.create 8 in let flushes = ref 0 in let fmt = Format.make_formatter (fun s i n -> Buffer.add_substring b s i n) (fun () -> incr flushes) in Format.fprintf fmt "made %d@." 4; sesc (Buffer.contents b) ^ "|" ^ si !flushes',
    "Format.formatter_of_out_functions": 'let b = Buffer.create 8 in let src = Format.formatter_of_buffer b in let fmt = Format.formatter_of_out_functions (Format.pp_get_formatter_out_functions src ()) in Format.fprintf fmt "via funs %d@." 5; sesc (Buffer.contents b)',
    "Format.make_symbolic_output_buffer": 'let s = Format.make_symbolic_output_buffer () in let fmt = Format.formatter_of_symbolic_output_buffer s in Format.fprintf fmt "@[<hv>a@ b@]@."; sitems (Format.get_symbolic_output_buffer s)',
    "Format.clear_symbolic_output_buffer": 'let s = Format.make_symbolic_output_buffer () in Format.add_symbolic_output_item s (Format.Output_string "x"); Format.clear_symbolic_output_buffer s; sitems (Format.get_symbolic_output_buffer s)',
    "Format.get_symbolic_output_buffer": 'let s = Format.make_symbolic_output_buffer () in Format.add_symbolic_output_item s (Format.Output_string "x"); Format.add_symbolic_output_item s Format.Output_newline; sitems (Format.get_symbolic_output_buffer s)',
    "Format.flush_symbolic_output_buffer": 'let s = Format.make_symbolic_output_buffer () in let fmt = Format.formatter_of_symbolic_output_buffer s in Format.fprintf fmt "queued"; let before = List.length (Format.get_symbolic_output_buffer s) in Format.pp_print_flush fmt (); si before ^ "|" ^ sitems (Format.flush_symbolic_output_buffer s) ^ "|" ^ sitems (Format.get_symbolic_output_buffer s)',
    "Format.add_symbolic_output_item": 'let s = Format.make_symbolic_output_buffer () in List.iter (Format.add_symbolic_output_item s) [Format.Output_string "a"; Format.Output_spaces 3; Format.Output_newline; Format.Output_indent 2]; sitems (Format.get_symbolic_output_buffer s)',
    "Format.formatter_of_symbolic_output_buffer": 'let s = Format.make_symbolic_output_buffer () in let fmt = Format.formatter_of_symbolic_output_buffer s in Format.pp_set_margin fmt 8; Format.fprintf fmt "@[<v 2>a@ b@]@."; sitems (Format.get_symbolic_output_buffer s)',
    "Format.fprintf": 'sfmt (fun fmt -> Format.fprintf fmt "@[<hv 2>%d@ %s@ %a@ %t@]@." 1 "x" Format.pp_print_int 2 (fun f -> Format.pp_print_string f "t"); "")',
    "Format.printf": 'sstd (fun () -> Format.printf "@[<hv>%d@ x@]@." 1; "")',
    "Format.eprintf": 'Format.eprintf "sweep-eprintf %d@." 1; "unit"',
    "Format.sprintf": 'sesc (Format.sprintf "@[<hv>%d@ x@]" 1)',
    "Format.asprintf": 'sesc (Format.asprintf "@[<hv 2>aaaa@ bbbb@ cccc@ dddd@ eeee@]")',
    "Format.dprintf": 'let d = Format.dprintf "%i@ %i" 1 2 in sesc (Format.asprintf "@[<v>%t@]" d)',
    "Format.ifprintf": 'let n = ref 0 in Format.ifprintf Format.std_formatter "%d %s" (incr n; 1) (incr n; "x"); si !n',
    "Format.kfprintf": 'sfmt (fun fmt -> Format.kfprintf (fun _ -> ()) fmt "k %d" 1; "after")',
    "Format.kdprintf": 'sesc (Format.kdprintf (fun d -> Format.asprintf "@[<v>%t@]" d) "%i@ %i" 1 2)',
    "Format.ikfprintf": 'let n = ref 0 in Format.ikfprintf (fun _ -> "done" ^ si !n) Format.std_formatter "%d" (incr n; 1)',
    "Format.ksprintf": 'Format.ksprintf (fun s -> "[" ^ s ^ "]") "@[<hv>%d@]" 1',
    "Format.kasprintf": 'Format.kasprintf (fun s -> "[" ^ s ^ "]") "@[<hv>%d@]" 1',
    "Format.bprintf": 'let b = Buffer.create 8 in Format.bprintf b "@[<hv>%d@ x@]@." 1; sesc (Buffer.contents b)',
    "Format.kprintf": 'Format.kprintf (fun s -> s ^ "!") "%d" 1',
    "Format.pp_set_formatter_out_channel": 'sreset (); let oc = open_out_bin "sandbox/f" in let fmt = Format.formatter_of_buffer (Buffer.create 8) in Format.pp_set_formatter_out_channel fmt oc; Format.fprintf fmt "moved %d@." 1; close_out oc; sesc (sread "sandbox/f")',
    "Format.set_formatter_out_channel": 'sreset (); let oc = open_out_bin "sandbox/f" in let saved = Format.pp_get_formatter_out_functions Format.std_formatter () in Format.set_formatter_out_channel oc; Format.printf "std moved@."; Format.pp_set_formatter_out_functions Format.std_formatter saved; close_out oc; sesc (sread "sandbox/f")',
    "Format.pp_set_formatter_output_functions": 'let b = Buffer.create 8 in let fmt = Format.formatter_of_buffer (Buffer.create 8) in Format.pp_set_formatter_output_functions fmt (fun s i n -> Buffer.add_substring b s i n) (fun () -> ()); Format.fprintf fmt "out %d@." 1; sesc (Buffer.contents b)',
    "Format.set_formatter_output_functions": 'sstd (fun () -> "see pp_") ^ (let b = Buffer.create 8 in let saved = Format.pp_get_formatter_out_functions Format.std_formatter () in Format.set_formatter_output_functions (fun s i n -> Buffer.add_substring b s i n) (fun () -> ()); Format.printf "std out@."; Format.pp_set_formatter_out_functions Format.std_formatter saved; sesc (Buffer.contents b))',
    "Format.pp_get_formatter_output_functions": 'let b = Buffer.create 8 in let fmt = Format.formatter_of_buffer b in let out, flush = Format.pp_get_formatter_output_functions fmt () in out "direct" 0 6; flush (); Buffer.contents b',
    "Format.get_formatter_output_functions": 'sstd (fun () -> let out, flush = Format.get_formatter_output_functions () in out "direct" 0 6; flush (); "")',
    "Format.pp_set_formatter_out_functions": 'let b = Buffer.create 8 in let src = Format.formatter_of_buffer b in let fmt = Format.formatter_of_buffer (Buffer.create 8) in Format.pp_set_formatter_out_functions fmt (Format.pp_get_formatter_out_functions src ()); Format.fprintf fmt "moved@."; sesc (Buffer.contents b)',
    "Format.set_formatter_out_functions": 'let b = Buffer.create 8 in let saved = Format.pp_get_formatter_out_functions Format.std_formatter () in Format.set_formatter_out_functions (Format.pp_get_formatter_out_functions (Format.formatter_of_buffer b) ()); Format.printf "std moved@."; Format.pp_set_formatter_out_functions Format.std_formatter saved; sesc (Buffer.contents b)',
    "Format.pp_get_formatter_out_functions": 'let b = Buffer.create 8 in let fmt = Format.formatter_of_buffer b in let f = Format.pp_get_formatter_out_functions fmt () in f.Format.out_string "s" 0 1; f.Format.out_newline (); f.Format.out_spaces 2; f.Format.out_indent 3; f.Format.out_flush (); sesc (Buffer.contents b)',
    "Format.get_formatter_out_functions": 'sstd (fun () -> let f = Format.get_formatter_out_functions () in f.Format.out_string "s" 0 1; f.Format.out_newline (); "")',
    "Format.pp_set_formatter_stag_functions": 'sfmt (fun fmt -> Format.pp_set_mark_tags fmt true; Format.pp_set_formatter_stag_functions fmt { Format.mark_open_stag = (function Format.String_tag s -> "[" ^ s ^ "]" | _ -> "?"); mark_close_stag = (fun _ -> "[/]"); print_open_stag = ignore; print_close_stag = ignore }; Format.fprintf fmt "@{<b>x@}"; "")',
    "Format.set_formatter_stag_functions": 'sstd (fun () -> Format.set_mark_tags true; Format.set_formatter_stag_functions { Format.mark_open_stag = (function Format.String_tag s -> "[" ^ s ^ "]" | _ -> "?"); mark_close_stag = (fun _ -> "[/]"); print_open_stag = ignore; print_close_stag = ignore }; Format.printf "@{<b>x@}"; "")',
    "Format.pp_get_formatter_stag_functions": 'let fmt = Format.formatter_of_buffer (Buffer.create 8) in let f = Format.pp_get_formatter_stag_functions fmt () in f.Format.mark_open_stag (Format.String_tag "b") ^ f.Format.mark_close_stag (Format.String_tag "b")',
    "Format.get_formatter_stag_functions": 'let f = Format.get_formatter_stag_functions () in f.Format.mark_open_stag (Format.String_tag "b") ^ f.Format.mark_close_stag (Format.String_tag "b")',
    "Format.pp_set_formatter_tag_functions": 'sfmt (fun fmt -> Format.pp_set_mark_tags fmt true; Format.pp_set_formatter_tag_functions fmt { Format.mark_open_tag = (fun s -> "[" ^ s ^ "]"); mark_close_tag = (fun _ -> "[/]"); print_open_tag = ignore; print_close_tag = ignore }; Format.fprintf fmt "@{<b>x@}"; "")',
    "Format.set_formatter_tag_functions": 'sstd (fun () -> Format.set_mark_tags true; Format.set_formatter_tag_functions { Format.mark_open_tag = (fun s -> "[" ^ s ^ "]"); mark_close_tag = (fun _ -> "[/]"); print_open_tag = ignore; print_close_tag = ignore }; Format.printf "@{<b>x@}"; "")',
    "Format.pp_get_formatter_tag_functions": 'let fmt = Format.formatter_of_buffer (Buffer.create 8) in let f = Format.pp_get_formatter_tag_functions fmt () in f.Format.mark_open_tag "b" ^ f.Format.mark_close_tag "b"',
    "Format.get_formatter_tag_functions": 'let f = Format.get_formatter_tag_functions () in f.Format.mark_open_tag "b" ^ f.Format.mark_close_tag "b"',
    "Format.pp_set_all_formatter_output_functions": 'let b = Buffer.create 8 in let fmt = Format.formatter_of_buffer (Buffer.create 8) in Format.pp_set_all_formatter_output_functions fmt ~out:(fun s i n -> Buffer.add_substring b s i n) ~flush:(fun () -> ()) ~newline:(fun () -> Buffer.add_string b "<nl>") ~spaces:(fun n -> Buffer.add_string b ("<sp" ^ si n ^ ">")); Format.fprintf fmt "@[<v 2>a@ b@]@."; Buffer.contents b',
    "Format.set_all_formatter_output_functions": 'let b = Buffer.create 8 in let saved = Format.pp_get_formatter_out_functions Format.std_formatter () in Format.set_all_formatter_output_functions ~out:(fun s i n -> Buffer.add_substring b s i n) ~flush:(fun () -> ()) ~newline:(fun () -> Buffer.add_string b "<nl>") ~spaces:(fun n -> Buffer.add_string b ("<sp" ^ si n ^ ">")); Format.printf "@[<v 2>a@ b@]@."; Format.pp_set_formatter_out_functions Format.std_formatter saved; Buffer.contents b',
    "Format.pp_get_all_formatter_output_functions": 'let b = Buffer.create 8 in let fmt = Format.formatter_of_buffer b in let out, flush, newline, spaces = Format.pp_get_all_formatter_output_functions fmt () in out "s" 0 1; newline (); spaces 2; flush (); sesc (Buffer.contents b)',
    "Format.get_all_formatter_output_functions": 'sstd (fun () -> let out, flush, newline, spaces = Format.get_all_formatter_output_functions () in out "s" 0 1; newline (); spaces 1; flush (); "")',
    "Printf.fprintf": 'sreset (); let oc = open_out_bin "sandbox/f" in Printf.fprintf oc "%05d %s %.2f\\n" 42 "x" 3.14159; close_out oc; sesc (sread "sandbox/f")',
    "Printf.printf": 'Printf.printf "[printf %d]" 1; ":done"',
    "Printf.eprintf": 'Printf.eprintf "sweep-printf-eprintf %d\\n" 1; "unit"',
    "Printf.sprintf": 'Printf.sprintf "%#x %S %a %t %%" 255 "a\\n" (fun () v -> "v" ^ si v) 3 (fun () -> "t")',
    "Printf.bprintf": 'let b = Buffer.create 8 in Printf.bprintf b "%d-%s" 1 "x"; Buffer.contents b',
    "Printf.ifprintf": 'let n = ref 0 in Printf.ifprintf stdout "%d %s" (incr n; 1) (incr n; "x"); si !n',
    "Printf.ibprintf": 'let n = ref 0 in let b = Buffer.create 8 in Printf.ibprintf b "%d" (incr n; 1); si !n ^ "/" ^ Buffer.contents b',
    "Printf.kfprintf": 'sreset (); let oc = open_out_bin "sandbox/f" in let r = Printf.kfprintf (fun _ -> "after") oc "%d" 1 in close_out oc; sread "sandbox/f" ^ r',
    "Printf.ikfprintf": 'Printf.ikfprintf (fun _ -> "done") stdout "%d" 1',
    "Printf.ksprintf": 'Printf.ksprintf (fun s -> "[" ^ s ^ "]") "%d" 1',
    "Printf.kbprintf": 'let b = Buffer.create 8 in Printf.kbprintf (fun b -> Buffer.contents b ^ "!") b "%d" 1',
    "Printf.ikbprintf": 'let b = Buffer.create 8 in Printf.ikbprintf (fun b -> "empty:" ^ Buffer.contents b) b "%d" 1',
    "Printf.kprintf": 'Printf.kprintf (fun s -> s ^ "!") "%d" 1',
})

CASES.update({
    # Arg.parse itself reads Sys.argv, whose sweep arguments are
    # not options; parse_argv does the real work on a given array,
    # and the CLI harness runs parse in whole programs.
    "Arg.parse": 'let n = ref 0 and anon = ref [] in Arg.parse [("--flag", Arg.Set_int n, "N")] (fun a -> anon := a :: !anon) "usage"; si !n ^ "|" ^ String.concat "," (List.rev !anon)',
    "Arg.parse_dynamic": 'let n = ref 0 in Arg.parse_dynamic (ref [("--flag", Arg.Set_int n, "N")]) (fun _ -> ()) "usage"; si !n',
    "Arg.parse_argv": 'let n = ref 0 and seen = ref [] in Arg.parse_argv [|"prog"; "-n"; "5"; "-v"; "file"|] [("-n", Arg.Set_int n, "N"); ("-v", Arg.Unit (fun () -> seen := "v" :: !seen), " verbose")] (fun a -> seen := a :: !seen) "usage"; si !n ^ "|" ^ String.concat "," (List.rev !seen)',
    "Arg.parse_argv_dynamic": 'let spec = ref [] in spec := [("-x", Arg.Unit (fun () -> spec := [("-y", Arg.Unit (fun () -> ()), " y")]), " x")]; Arg.parse_argv_dynamic [|"prog"; "-x"; "-y"|] spec (fun _ -> ()) "usage"; "dynamic-ok"', 
    "Arg.parse_and_expand_argv_dynamic": 'sreset (); swrite "sandbox/args" "-n\\n7\\n"; let n = ref 0 in Arg.parse_and_expand_argv_dynamic (ref 0) (ref [|"prog"; "-args"; "sandbox/args"|]) (ref [("-n", Arg.Set_int n, "N"); ("-args", Arg.Expand Arg.read_arg, "FILE")]) (fun _ -> ()) "usage"; si !n',
    "Arg.parse_expand": 'let n = ref 0 in Arg.parse_expand [("--flag", Arg.Set_int n, "N")] (fun _ -> ()) "usage"; si !n',
    "Arg.usage": 'scaught (fun () -> Arg.usage [("-n", Arg.Set_int (ref 0), "N count")] "usage: prog"; "shown")',
    "Arg.usage_string": 'sesc (Arg.usage_string [("-n", Arg.Set_int (ref 0), "N count"); ("-v", Arg.Unit (fun () -> ()), " verbose")] "usage: prog")',
    "Arg.align": 'String.concat "|" (List.map (fun (k, _, d) -> k ^ "=" ^ d) (Arg.align [("-n", Arg.Set_int (ref 0), "N count"); ("--verbose", Arg.Unit (fun () -> ()), " be loud")]))',
    "Arg.current": 'si !Arg.current',
    "Arg.read_arg": 'sreset (); Arg.write_arg "sandbox/args" [|"a"; "b c"; ""|]; String.concat "," (Array.to_list (Arg.read_arg "sandbox/args"))',
    "Arg.read_arg0": 'sreset (); Arg.write_arg0 "sandbox/args" [|"a"; "b c"|]; String.concat "," (Array.to_list (Arg.read_arg0 "sandbox/args"))',
    "Arg.write_arg": 'sreset (); Arg.write_arg "sandbox/args" [|"x"; "y z"|]; sesc (sread "sandbox/args")',
    "Arg.write_arg0": 'sreset (); Arg.write_arg0 "sandbox/args" [|"x"; "y z"|]; sesc (sread "sandbox/args")',
})
# Marshal, Weak, Ephemeron, Obj and Gc. The marshal cases print the
# bytes where a wrong code would still round-trip, and the collector
# cases make their dead values in HEADER helpers so the collection
# is what is being tested, not how long a frame keeps temporaries.
# Cross-process interop is test/marshal_interop.py; the pressure
# versions are in test/gc/.
CASES.update({
    "Marshal.to_string": 'shex (Marshal.to_string [1;2;3] []) ^ "|" ^ shex (Marshal.to_string ("hi", 1.5, 42L) []) ^ "|" ^ shex (Marshal.to_string max_int [])',
    "Marshal.to_bytes": 'shex (Bytes.to_string (Marshal.to_bytes (Some [|1.5;2.5|]) []))',
    "Marshal.from_string": 'let x = [1;2] in let (a, b) : int list * int list = Marshal.from_string (Marshal.to_string (x, x) []) 0 in sb (a == b) ^ sl a ^ si (Marshal.from_string ("XX" ^ Marshal.to_string 42 []) 2 : int)',
    "Marshal.from_bytes": 'let v : string * int list = Marshal.from_bytes (Marshal.to_bytes ("s", [3;4]) []) 0 in fst v ^ sl (snd v)',
    "Marshal.to_buffer": 'let buf = Bytes.create 64 in let n = Marshal.to_buffer buf 5 59 [1;2] [] in si n ^ "/" ^ sl (Marshal.from_bytes buf 5 : int list) ^ "/" ^ scaught (fun () -> si (Marshal.to_buffer (Bytes.create 5) 0 5 [1;2;3] []))',
    "Marshal.to_channel": 'sreset (); let oc = open_out_bin "sandbox/m" in Marshal.to_channel oc [1;2] []; Marshal.to_channel oc "hi" [Marshal.No_sharing]; close_out oc; shex (sread "sandbox/m")',
    "Marshal.from_channel": 'sreset (); let oc = open_out_bin "sandbox/m" in Marshal.to_channel oc [1;2] []; Marshal.to_channel oc "hi" []; close_out oc; let ic = open_in_bin "sandbox/m" in let a : int list = Marshal.from_channel ic in let b : string = Marshal.from_channel ic in let e = scaught (fun () -> si (Marshal.from_channel ic : int)) in sl a ^ b ^ "/" ^ e ^ "/" ^ si (pos_in ic)',
    "Marshal.header_size": 'si Marshal.header_size',
    "Marshal.data_size": 'si (Marshal.data_size (Marshal.to_bytes [1;2;3] []) 0) ^ "/" ^ scaught (fun () -> si (Marshal.data_size (Bytes.make 30 \'x\') 0))',
    "Marshal.total_size": 'si (Marshal.total_size (Marshal.to_bytes "hello" []) 0)',
    "Stdlib.output_value": 'sreset (); let oc = open_out_bin "sandbox/m" in output_value oc [1;2]; close_out oc; sb (sread "sandbox/m" = Marshal.to_string [1;2] [])',
    "Stdlib.input_value": 'sreset (); let oc = open_out_bin "sandbox/m" in output_value oc ("x", 42); close_out oc; let ic = open_in_bin "sandbox/m" in let (s, n) : string * int = input_value ic in s ^ si n',
    # Weak arrays
    "Weak.create": 'si (Weak.length (Weak.create 5)) ^ "/" ^ si (Weak.length (Weak.create 0)) ^ "/" ^ scaught (fun () -> si (Weak.length (Weak.create (-1))))',
    "Weak.length": 'si (Weak.length (Weak.create 7))',
    "Weak.set": 'let w = Weak.create 2 in let v = String.make 3 \'v\' in Weak.set w 0 (Some v); let a = Weak.check w 0 in Weak.set w 0 None; sb a ^ sb (Weak.check w 0) ^ v ^ scaught (fun () -> Weak.set w 2 None; "")',
    "Weak.get": 'let w = sweep_weak_dead () in let a = (match Weak.get w 0 with Some s -> s | None -> "none") in Gc.full_major (); a ^ "/" ^ (match Weak.get w 0 with Some _ -> "some" | None -> "none")',
    "Weak.get_copy": 'let w = Weak.create 2 in let v = ref 9 in Weak.set w 0 (Some v); (match Weak.get_copy w 0 with Some r -> si !r ^ sb (r == v) | None -> "none") ^ "/" ^ (match Weak.get_copy w 1 with Some _ -> "some" | None -> "none")',
    "Weak.check": 'let w = sweep_weak_dead () in let a = Weak.check w 0 in Gc.full_major (); sb a ^ sb (Weak.check w 0) ^ sb (Weak.check w 2)',
    "Weak.fill": 'let w = Weak.create 4 in let v = String.make 2 \'v\' in Weak.fill w 1 2 (Some v); sbools [Weak.check w 0; Weak.check w 1; Weak.check w 2; Weak.check w 3] ^ v',
    "Weak.blit": 'let a = Weak.create 4 and b = Weak.create 4 in let v = String.make 2 \'v\' in Weak.set a 1 (Some v); Weak.blit a 0 b 0 4; Weak.blit b 1 b 2 2; sbools [Weak.check b 0; Weak.check b 1; Weak.check b 2; Weak.check b 3] ^ v',
    # Weak.Make
    "Weak.Make.create": 'si (SweepWeakSet.count (SweepWeakSet.create 16))',
    "Weak.Make.clear": 'let (t, ks) = sweep_ws () in SweepWeakSet.clear t; si (SweepWeakSet.count t) ^ si (List.length ks)',
    "Weak.Make.merge": 'let t = SweepWeakSet.create 16 in let a = SweepWeakSet.merge t (String.make 3 \'a\') in let b = SweepWeakSet.merge t (String.make 3 \'a\') in a ^ sb (a == b) ^ si (SweepWeakSet.count t)',
    "Weak.Make.add": 'let (t, ks) = sweep_ws () in si (SweepWeakSet.count t) ^ si (List.length ks)',
    "Weak.Make.remove": 'let (t, ks) = sweep_ws () in SweepWeakSet.remove t "apple"; SweepWeakSet.remove t "pear"; si (SweepWeakSet.count t) ^ sb (SweepWeakSet.mem t "apple") ^ si (List.length ks)',
    "Weak.Make.find": 'let (t, ks) = sweep_ws () in SweepWeakSet.find t "banana" ^ si (List.length ks) ^ scaught (fun () -> SweepWeakSet.find t "pear")',
    "Weak.Make.find_opt": 'let (t, ks) = sweep_ws () in (match SweepWeakSet.find_opt t "date" with Some s -> s | None -> "none") ^ "/" ^ (match SweepWeakSet.find_opt t "pear" with Some _ -> "some" | None -> "none") ^ si (List.length ks)',
    "Weak.Make.find_all": 'let (t, ks) = sweep_ws () in si (List.length (SweepWeakSet.find_all t "apple")) ^ si (List.length ks)',
    "Weak.Make.mem": 'let (t, ks) = sweep_ws () in sweep_ws_dead t; let a = SweepWeakSet.mem t "xxx" in Gc.full_major (); sb a ^ sb (SweepWeakSet.mem t "xxx") ^ sb (SweepWeakSet.mem t "apple") ^ si (List.length ks)',
    "Weak.Make.iter": 'let (t, ks) = sweep_ws () in let r = ref [] in SweepWeakSet.iter (fun s -> r := s :: !r) t; String.concat "," (List.sort compare !r) ^ si (List.length ks)',
    "Weak.Make.fold": 'let (t, ks) = sweep_ws () in si (SweepWeakSet.fold (fun s a -> a + String.length s) t 0) ^ si (List.length ks)',
    "Weak.Make.count": 'let (t, ks) = sweep_ws () in sweep_ws_dead t; Gc.full_major (); si (SweepWeakSet.count t) ^ si (List.length ks)',
    "Weak.Make.stats": 'let (t, ks) = sweep_ws () in let (len, entries, _, _, _, _) = SweepWeakSet.stats t in si len ^ "/" ^ si entries ^ "/" ^ si (List.length ks)',
    # Obj
    "Obj.repr": 'si (Obj.tag (Obj.repr [1])) ^ si (Obj.tag (Obj.repr "s"))',
    "Obj.obj": 'si ((Obj.obj (Obj.field (Obj.repr (7, 8)) 1)) : int)',
    "Obj.magic": 'si ((Obj.magic 41 : int) + 1)',
    "Obj.is_int": 'sbools [Obj.is_int (Obj.repr 5); Obj.is_int (Obj.repr [1]); Obj.is_int (Obj.repr "s")]',
    "Obj.tag": 'sl [Obj.tag (Obj.repr (1,2)); Obj.tag (Obj.repr "s"); Obj.tag (Obj.repr 1.5); Obj.tag (Obj.repr [|1.5|]); Obj.tag (Obj.repr 42L); Obj.tag (Obj.repr 5)]',
    "Obj.size": 'sl [Obj.size (Obj.repr (1,2,3)); Obj.size (Obj.repr [|1;2|]); Obj.size (Obj.repr "hello")]',
    "Obj.reachable_words": 'let x = [1;2] in sl [Obj.reachable_words (Obj.repr [1;2;3]); Obj.reachable_words (Obj.repr (x, x)); Obj.reachable_words (Obj.repr 5); Obj.reachable_words (Obj.repr "hello")]',
    "Obj.field": 'si ((Obj.obj (Obj.field (Obj.repr ("a", 9)) 1)) : int)',
    "Obj.set_field": 'let a = [|1;2;3|] in Obj.set_field (Obj.repr a) 1 (Obj.repr 99); sa a',
    "Obj.set_tag": 'let b = Obj.new_block 0 2 in Obj.set_tag b 5; si (Obj.tag b)',
    "Obj.raw_field": 'Nativeint.to_string (Obj.raw_field (Obj.repr 1.5) 0)',
    "Obj.set_raw_field": 'let b = Obj.new_block 253 1 in Obj.set_raw_field b 0 (Obj.raw_field (Obj.repr 2.5) 0); string_of_float ((Obj.obj b) : float)',
    "Obj.new_block": 'let b = Obj.new_block 3 2 in Obj.set_field b 0 (Obj.repr 7); si (Obj.tag b) ^ "/" ^ si (Obj.size b) ^ "/" ^ si ((Obj.obj (Obj.field b 0)) : int) ^ "/" ^ si ((Obj.obj (Obj.field b 1)) : int)',
    "Obj.dup": 'let a = (1, "s") in let b = Obj.dup (Obj.repr a) in sb (b == Obj.repr a) ^ si (Obj.size b) ^ ((Obj.obj (Obj.field b 1)) : string) ^ sb (Obj.dup (Obj.repr [||]) == Obj.repr [||])',
    "Obj.truncate": 'let a = [|1;2;3;4|] in Obj.truncate (Obj.repr a) 2; si (Array.length a) ^ sa a',
    "Obj.add_offset": 'let a = [|10;20;30|] in si ((Obj.obj (Obj.field (Obj.add_offset (Obj.repr a) 8l) 0)) : int)',
    "Obj.with_tag": 'let a = (1, 2) in let b = Obj.with_tag 5 (Obj.repr a) in si (Obj.tag b) ^ si (Obj.tag (Obj.repr a)) ^ sb (b == Obj.repr a)',
    "Obj.extension_constructor": 'let e = Obj.extension_constructor (Failure "x") in Obj.extension_name e ^ "/" ^ si (Obj.extension_id e)',
    # Gc: readings themselves differ between collectors, so the
    # cases check the shapes and the semantics, not the numbers.
    # get/set round-trip the record; the minor-heap fields read 0
    # here where stock reads its real sizes, so the cases print the
    # fields both agree on plus what a set actually stored.
    "Gc.get": 'let c = Gc.get () in si c.Gc.major_heap_increment ^ "/" ^ si c.Gc.space_overhead ^ "/" ^ si c.Gc.verbose ^ "/" ^ si c.Gc.max_overhead ^ "/" ^ si c.Gc.stack_limit ^ "/" ^ si c.Gc.window_size ^ "/" ^ si c.Gc.custom_major_ratio ^ "/" ^ si c.Gc.custom_minor_ratio ^ "/" ^ si c.Gc.custom_minor_max_size',
    "Gc.set": 'let c = Gc.get () in Gc.set { c with Gc.space_overhead = 42 }; let d = (Gc.get ()).Gc.space_overhead in Gc.set c; si d ^ "/" ^ si (Gc.get ()).Gc.space_overhead',
    "Gc.stat": 'let s = Gc.stat () in sb (s.Gc.live_words > 0) ^ sb (s.Gc.heap_words >= s.Gc.live_words) ^ sb (s.Gc.major_collections > 0)',
    "Gc.quick_stat": 'let s = Gc.quick_stat () in sb (s.Gc.heap_words > 0)',
    "Gc.counters": 'let (_, _, c) = Gc.counters () in sb (c > 0.0)',
    "Gc.minor_words": 'sb (Gc.minor_words () >= 0.0)',
    "Gc.allocated_bytes": 'sb (Gc.allocated_bytes () > 0.0)',
    "Gc.minor": 'Gc.minor (); "ok"',
    "Gc.major": 'Gc.major (); "ok"',
    "Gc.full_major": 'let w = sweep_weak_dead () in Gc.full_major (); sb (Weak.check w 0)',
    "Gc.major_slice": 'ignore (Gc.major_slice 100); "ok"',
    "Gc.compact": 'let w = sweep_weak_dead () in Gc.compact (); sb (Weak.check w 0)',
    "Gc.print_stat": 'sreset (); let oc = open_out "sandbox/gc" in Gc.print_stat oc; close_out oc; let s = sread "sandbox/gc" in sb (String.length s > 100) ^ String.sub s 0 18',
    "Gc.finalise": 'let c = ref 0 in sweep_fin c; Gc.full_major (); si !c ^ "/" ^ scaught (fun () -> Gc.finalise (fun _ -> ()) 42; "")',
    "Gc.finalise_last": 'let c = ref 0 in sweep_fin_last c; Gc.full_major (); si !c',
    "Gc.finalise_release": 'Gc.finalise_release (); "ok"',
    "Gc.create_alarm": 'let c = ref 0 in let al = Gc.create_alarm (fun () -> incr c) in Gc.full_major (); let a = !c > 0 in Gc.delete_alarm al; sb a',
    "Gc.delete_alarm": 'let c = ref 0 in let al = Gc.create_alarm (fun () -> incr c) in Gc.full_major (); Gc.delete_alarm al; let at = !c in Gc.full_major (); sb (!c = at)',
})
for _name in ("first_non_constant_constructor_tag", "last_non_constant_constructor_tag",
              "lazy_tag", "closure_tag", "object_tag", "infix_tag", "forward_tag",
              "no_scan_tag", "abstract_tag", "string_tag", "double_tag",
              "double_array_tag", "custom_tag", "final_tag", "int_tag",
              "out_of_heap_tag", "unaligned_tag"):
    CASES[f"Obj.{_name}"] = f"si Obj.{_name}"
CASES
# Obj.Ephemeron, the low-level block the vendored Weak and
# Ephemeron both sit on.
CASES.update({
    "Obj.Ephemeron.create": 'si (Obj.Ephemeron.length (Obj.Ephemeron.create 3)) ^ scaught (fun () -> si (Obj.Ephemeron.length (Obj.Ephemeron.create (-1))))',
    "Obj.Ephemeron.length": 'si (Obj.Ephemeron.length (Obj.Ephemeron.create 5))',
    "Obj.Ephemeron.max_ephe_length": 'sb (Obj.Ephemeron.max_ephe_length > 1000000)',
    "Obj.Ephemeron.set_key": 'let e = Obj.Ephemeron.create 2 in let k = String.make 2 \'k\' in Obj.Ephemeron.set_key e 0 (Obj.repr k); sb (Obj.Ephemeron.check_key e 0) ^ k',
    "Obj.Ephemeron.unset_key": 'let e = Obj.Ephemeron.create 1 in let k = String.make 2 \'k\' in Obj.Ephemeron.set_key e 0 (Obj.repr k); Obj.Ephemeron.unset_key e 0; sb (Obj.Ephemeron.check_key e 0) ^ k',
    "Obj.Ephemeron.get_key": 'let e = Obj.Ephemeron.create 1 in let k = String.make 2 \'k\' in Obj.Ephemeron.set_key e 0 (Obj.repr k); (match Obj.Ephemeron.get_key e 0 with Some d -> ((Obj.obj d) : string) | None -> "none")',
    "Obj.Ephemeron.get_key_copy": 'let e = Obj.Ephemeron.create 1 in let k = ref 4 in Obj.Ephemeron.set_key e 0 (Obj.repr k); (match Obj.Ephemeron.get_key_copy e 0 with Some d -> si !((Obj.obj d) : int ref) ^ sb (((Obj.obj d) : int ref) == k) | None -> "none")',
    "Obj.Ephemeron.check_key": 'let e = Obj.Ephemeron.create 2 in sbools [Obj.Ephemeron.check_key e 0; Obj.Ephemeron.check_key e 1]',
    "Obj.Ephemeron.blit_key": 'let a = Obj.Ephemeron.create 2 and b = Obj.Ephemeron.create 2 in let k = String.make 2 \'k\' in Obj.Ephemeron.set_key a 1 (Obj.repr k); Obj.Ephemeron.blit_key a 0 b 0 2; sbools [Obj.Ephemeron.check_key b 0; Obj.Ephemeron.check_key b 1] ^ k',
    "Obj.Ephemeron.set_data": 'let e = Obj.Ephemeron.create 1 in Obj.Ephemeron.set_data e (Obj.repr 42); sb (Obj.Ephemeron.check_data e)',
    "Obj.Ephemeron.unset_data": 'let e = Obj.Ephemeron.create 1 in Obj.Ephemeron.set_data e (Obj.repr 42); Obj.Ephemeron.unset_data e; sb (Obj.Ephemeron.check_data e)',
    "Obj.Ephemeron.get_data": 'let e = Obj.Ephemeron.create 1 in Obj.Ephemeron.set_data e (Obj.repr "d"); (match Obj.Ephemeron.get_data e with Some d -> ((Obj.obj d) : string) | None -> "none")',
    "Obj.Ephemeron.get_data_copy": 'let e = Obj.Ephemeron.create 1 in let v = ref 3 in Obj.Ephemeron.set_data e (Obj.repr v); (match Obj.Ephemeron.get_data_copy e with Some d -> si !((Obj.obj d) : int ref) | None -> "none")',
    "Obj.Ephemeron.check_data": 'sb (Obj.Ephemeron.check_data (Obj.Ephemeron.create 1))',
    "Obj.Ephemeron.blit_data": 'let a = Obj.Ephemeron.create 1 and b = Obj.Ephemeron.create 1 in Obj.Ephemeron.set_data a (Obj.repr 42); Obj.Ephemeron.blit_data a b; (match Obj.Ephemeron.get_data b with Some d -> si ((Obj.obj d) : int) | None -> "none")',
})

# The ephemeron hash tables, one generator for S and SeededS. The
# K2 and Kn functors return the same signatures over the same
# GenHashTable, so they get exercised inside the K2/Kn cases below
# rather than enumerated three times over.
def _ephe_table(mod, fixture, dead, create):
    return {
        "create": f"si ({mod}.length ({create}))",
        "clear": f"let (h, ks) = {fixture} in {mod}.clear h; si ({mod}.length h) ^ si (List.length ks)",
        "reset": f"let (h, ks) = {fixture} in {mod}.reset h; si ({mod}.length h) ^ si (List.length ks)",
        "copy": f"let (h, ks) = {fixture} in let c = {mod}.copy h in {mod}.remove c \"apple\"; si ({mod}.length h) ^ \"/\" ^ si ({mod}.length c) ^ si (List.length ks)",
        "add": f"let (h, ks) = {fixture} in {mod}.add h (List.hd ks) 1000; si ({mod}.length h) ^ sl ({mod}.find_all h \"apple\")",
        "remove": f"let (h, ks) = {fixture} in {mod}.remove h \"apple\"; si ({mod}.length h) ^ sb ({mod}.mem h \"apple\") ^ si (List.length ks)",
        "find": f"let (h, ks) = {fixture} in si ({mod}.find h \"fig\") ^ si (List.length ks) ^ scaught (fun () -> si ({mod}.find h \"pear\"))",
        "find_opt": f"let (h, ks) = {fixture} in so ({mod}.find_opt h \"date\") ^ \"/\" ^ so ({mod}.find_opt h \"pear\") ^ si (List.length ks)",
        "find_all": f"let (h, ks) = {fixture} in {mod}.add h (List.hd ks) 1000; sl ({mod}.find_all h \"apple\")",
        "replace": f"let (h, ks) = {fixture} in {mod}.replace h (List.hd ks) 777; si ({mod}.find h \"apple\") ^ si ({mod}.length h)",
        "mem": f"let (h, ks) = {fixture} in sb ({mod}.mem h \"fig\") ^ sb ({mod}.mem h \"pear\") ^ si (List.length ks)",
        "iter": f"let (h, ks) = {fixture} in let r = ref 0 in {mod}.iter (fun _ v -> r := !r + v) h; si !r ^ si (List.length ks)",
        "filter_map_inplace": f"let (h, ks) = {fixture} in {mod}.filter_map_inplace (fun k v -> if String.length k <= 3 then None else Some (v * 2)) h; si ({mod}.length h) ^ si ({mod}.find h \"apple\") ^ si (List.length ks)",
        "fold": f"let (h, ks) = {fixture} in si ({mod}.fold (fun _ v a -> a + v) h 0) ^ si (List.length ks)",
        "length": f"let (h, ks) = {fixture} in {dead} h; Gc.full_major (); {mod}.clean h; si ({mod}.length h) ^ si (List.length ks)",
        "stats": f"let (h, ks) = {fixture} in sstats2 ({mod}.stats h) ^ si (List.length ks)",
        "stats_alive": f"let (h, ks) = {fixture} in {dead} h; Gc.full_major (); sstats2 ({mod}.stats_alive h) ^ si (List.length ks)",
        "clean": f"let (h, ks) = {fixture} in {dead} h; Gc.full_major (); {mod}.clean h; si ({mod}.length h) ^ si (List.length ks)",
        "to_seq": f"let (h, ks) = {fixture} in ssorted (List.of_seq ({mod}.to_seq h)) ^ si (List.length ks)",
        "to_seq_keys": f"let (h, ks) = {fixture} in String.concat \",\" (List.sort compare (List.of_seq ({mod}.to_seq_keys h))) ^ si (List.length ks)",
        "to_seq_values": f"let (h, ks) = {fixture} in sl (List.sort compare (List.of_seq ({mod}.to_seq_values h))) ^ si (List.length ks)",
        "add_seq": f"let (h, ks) = {fixture} in let k = \"pear\" ^ \"\" in {mod}.add_seq h (List.to_seq [(k, 121)]); si ({mod}.find h \"pear\") ^ si (List.length ks) ^ k",
        "replace_seq": f"let (h, ks) = {fixture} in {mod}.replace_seq h (List.to_seq [(List.hd ks, 555)]); si ({mod}.find h \"apple\")",
        "of_seq": f"let ks = List.map (fun (k, _) -> k ^ \"\") sweep_words2 in let h = {mod}.of_seq (List.to_seq (List.combine ks [1;11;21;31;41;51])) in si ({mod}.length h) ^ si ({mod}.find h \"fig\") ^ si (List.length ks)",
    }

for _prefix, _args in (
        ("Ephemeron.K1.Make", ("SweepK1", "sweep_k1 ()", "sweep_k1_dead", "SweepK1.create 16")),
        ("Ephemeron.K1.MakeSeeded", ("SweepK1S", "sweep_k1s ()", "sweep_k1s_dead", "SweepK1S.create ~random:false 16"))):
    CASES.update({f"{_prefix}.{n}": e for n, e in _ephe_table(*_args).items()})

# K1, K2 and Kn themselves, plus their buckets.
CASES.update({
    "Ephemeron.K1.create": 'let e = Ephemeron.K1.create () in sbools [Ephemeron.K1.check_key e; Ephemeron.K1.check_data e]',
    "Ephemeron.K1.make": 'let k = String.make 2 \'k\' in let e = Ephemeron.K1.make k 42 in si (match Ephemeron.K1.query e k with Some n -> n | None -> -1) ^ k',
    "Ephemeron.K1.query": 'let k = String.make 2 \'k\' in let e = Ephemeron.K1.make k 42 in so (Ephemeron.K1.query e k) ^ "/" ^ so (Ephemeron.K1.query e (String.make 2 \'k\')) ^ k',
    "Ephemeron.K1.get_key": 'let k = String.make 2 \'k\' in let e = Ephemeron.K1.make k 1 in (match Ephemeron.K1.get_key e with Some s -> s ^ sb (s == k) | None -> "none")',
    "Ephemeron.K1.get_key_copy": 'let k = ref 4 in let e = Ephemeron.K1.make k 1 in (match Ephemeron.K1.get_key_copy e with Some r -> si !r ^ sb (r == k) | None -> "none")',
    "Ephemeron.K1.set_key": 'let e = Ephemeron.K1.create () in let k = String.make 2 \'k\' in Ephemeron.K1.set_key e k; sb (Ephemeron.K1.check_key e) ^ k',
    "Ephemeron.K1.unset_key": 'let k = String.make 2 \'k\' in let e = Ephemeron.K1.make k (String.make 2 \'d\') in Ephemeron.K1.unset_key e; Gc.full_major (); (match Ephemeron.K1.get_data e with Some s -> s | None -> "none") ^ k',
    "Ephemeron.K1.check_key": 'let e = sweep_ephe_dead () in Gc.full_major (); sb (Ephemeron.K1.check_key e)',
    "Ephemeron.K1.blit_key": 'let k = String.make 2 \'k\' in let a = Ephemeron.K1.make k 1 and b = Ephemeron.K1.create () in Ephemeron.K1.blit_key a b; sb (Ephemeron.K1.check_key b) ^ k',
    "Ephemeron.K1.get_data": 'let k = String.make 2 \'k\' in let e = Ephemeron.K1.make k "d" in (match Ephemeron.K1.get_data e with Some s -> s | None -> "none") ^ k',
    "Ephemeron.K1.get_data_copy": 'let k = String.make 2 \'k\' in let v = ref 3 in let e = Ephemeron.K1.make k v in (match Ephemeron.K1.get_data_copy e with Some r -> si !r ^ sb (r == v) | None -> "none") ^ k',
    "Ephemeron.K1.set_data": 'let e = Ephemeron.K1.create () in Ephemeron.K1.set_data e 42; so (Ephemeron.K1.get_data e)',
    "Ephemeron.K1.unset_data": 'let k = String.make 2 \'k\' in let e = Ephemeron.K1.make k 42 in Ephemeron.K1.unset_data e; sb (Ephemeron.K1.check_data e) ^ k',
    "Ephemeron.K1.check_data": 'let e = sweep_ephe_dead () in Gc.full_major (); sb (Ephemeron.K1.check_data e)',
    "Ephemeron.K1.blit_data": 'let a = Ephemeron.K1.create () and b = Ephemeron.K1.create () in Ephemeron.K1.set_data a 42; Ephemeron.K1.blit_data a b; so (Ephemeron.K1.get_data b)',
    "Ephemeron.K1.Bucket.make": 'si (Ephemeron.K1.Bucket.length (Ephemeron.K1.Bucket.make ()))',
    "Ephemeron.K1.Bucket.add": 'let b = Ephemeron.K1.Bucket.make () in let k = String.make 2 \'k\' in Ephemeron.K1.Bucket.add b k 42; so (Ephemeron.K1.Bucket.find b k) ^ k',
    "Ephemeron.K1.Bucket.remove": 'let b = Ephemeron.K1.Bucket.make () in let k = String.make 2 \'k\' in Ephemeron.K1.Bucket.add b k 42; Ephemeron.K1.Bucket.remove b k; so (Ephemeron.K1.Bucket.find b k) ^ k',
    "Ephemeron.K1.Bucket.find": 'let b = Ephemeron.K1.Bucket.make () in so (Ephemeron.K1.Bucket.find b "x")',
    "Ephemeron.K1.Bucket.length": 'let b = Ephemeron.K1.Bucket.make () in let k = String.make 2 \'k\' in Ephemeron.K1.Bucket.add b k 1; si (Ephemeron.K1.Bucket.length b) ^ k',
    "Ephemeron.K1.Bucket.clear": 'let b = Ephemeron.K1.Bucket.make () in let k = String.make 2 \'k\' in Ephemeron.K1.Bucket.add b k 1; Ephemeron.K1.Bucket.clear b; si (Ephemeron.K1.Bucket.length b) ^ k',
    "Ephemeron.K2.create": 'let e = Ephemeron.K2.create () in sbools [Ephemeron.K2.check_key1 e; Ephemeron.K2.check_key2 e; Ephemeron.K2.check_data e]',
    "Ephemeron.K2.make": 'let a = String.make 2 \'a\' and b = String.make 2 \'b\' in let e = Ephemeron.K2.make a b 42 in so (Ephemeron.K2.query e a b) ^ a ^ b',
    "Ephemeron.K2.query": 'let a = String.make 2 \'a\' and b = String.make 2 \'b\' in let e = Ephemeron.K2.make a b 42 in so (Ephemeron.K2.query e b a) ^ a ^ b',
    "Ephemeron.K2.get_key1": 'let a = String.make 2 \'a\' and b = String.make 2 \'b\' in let e = Ephemeron.K2.make a b 1 in (match Ephemeron.K2.get_key1 e with Some s -> s | None -> "none") ^ b',
    "Ephemeron.K2.get_key2": 'let a = String.make 2 \'a\' and b = String.make 2 \'b\' in let e = Ephemeron.K2.make a b 1 in (match Ephemeron.K2.get_key2 e with Some s -> s | None -> "none") ^ a',
    "Ephemeron.K2.get_key1_copy": 'let a = ref 1 and b = String.make 2 \'b\' in let e = Ephemeron.K2.make a b 1 in (match Ephemeron.K2.get_key1_copy e with Some r -> si !r ^ sb (r == a) | None -> "none") ^ b',
    "Ephemeron.K2.get_key2_copy": 'let a = String.make 2 \'a\' and b = ref 2 in let e = Ephemeron.K2.make a b 1 in (match Ephemeron.K2.get_key2_copy e with Some r -> si !r ^ sb (r == b) | None -> "none") ^ a',
    "Ephemeron.K2.set_key1": 'let e = Ephemeron.K2.create () in let a = String.make 2 \'a\' in Ephemeron.K2.set_key1 e a; sb (Ephemeron.K2.check_key1 e) ^ a',
    "Ephemeron.K2.set_key2": 'let e = Ephemeron.K2.create () in let b = String.make 2 \'b\' in Ephemeron.K2.set_key2 e b; sb (Ephemeron.K2.check_key2 e) ^ b',
    "Ephemeron.K2.unset_key1": 'let a = String.make 2 \'a\' and b = String.make 2 \'b\' in let e = Ephemeron.K2.make a b 1 in Ephemeron.K2.unset_key1 e; sbools [Ephemeron.K2.check_key1 e; Ephemeron.K2.check_key2 e] ^ a ^ b',
    "Ephemeron.K2.unset_key2": 'let a = String.make 2 \'a\' and b = String.make 2 \'b\' in let e = Ephemeron.K2.make a b 1 in Ephemeron.K2.unset_key2 e; sbools [Ephemeron.K2.check_key1 e; Ephemeron.K2.check_key2 e] ^ a ^ b',
    "Ephemeron.K2.check_key1": 'let a = String.make 2 \'a\' in let e = (let b = String.make 2 \'b\' in Ephemeron.K2.make a b 1) in ignore e; sb (Ephemeron.K2.check_key1 e) ^ a',
    "Ephemeron.K2.check_key2": 'let e = Ephemeron.K2.create () in sb (Ephemeron.K2.check_key2 e)',
    "Ephemeron.K2.blit_key1": 'let a = String.make 2 \'a\' and b = String.make 2 \'b\' in let e = Ephemeron.K2.make a b 1 and f = Ephemeron.K2.create () in Ephemeron.K2.blit_key1 e f; sbools [Ephemeron.K2.check_key1 f; Ephemeron.K2.check_key2 f] ^ a ^ b',
    "Ephemeron.K2.blit_key2": 'let a = String.make 2 \'a\' and b = String.make 2 \'b\' in let e = Ephemeron.K2.make a b 1 and f = Ephemeron.K2.create () in Ephemeron.K2.blit_key2 e f; sbools [Ephemeron.K2.check_key1 f; Ephemeron.K2.check_key2 f] ^ a ^ b',
    "Ephemeron.K2.blit_key12": 'let a = String.make 2 \'a\' and b = String.make 2 \'b\' in let e = Ephemeron.K2.make a b 1 and f = Ephemeron.K2.create () in Ephemeron.K2.blit_key12 e f; sbools [Ephemeron.K2.check_key1 f; Ephemeron.K2.check_key2 f] ^ a ^ b',
    "Ephemeron.K2.get_data": 'let a = String.make 2 \'a\' and b = String.make 2 \'b\' in let e = Ephemeron.K2.make a b 42 in so (Ephemeron.K2.get_data e) ^ a ^ b',
    "Ephemeron.K2.get_data_copy": 'let a = String.make 2 \'a\' and b = String.make 2 \'b\' in let v = ref 3 in let e = Ephemeron.K2.make a b v in (match Ephemeron.K2.get_data_copy e with Some r -> si !r | None -> "none") ^ a ^ b',
    "Ephemeron.K2.set_data": 'let e = Ephemeron.K2.create () in Ephemeron.K2.set_data e 42; so (Ephemeron.K2.get_data e)',
    "Ephemeron.K2.unset_data": 'let e = Ephemeron.K2.create () in Ephemeron.K2.set_data e 42; Ephemeron.K2.unset_data e; sb (Ephemeron.K2.check_data e)',
    "Ephemeron.K2.check_data": 'sb (Ephemeron.K2.check_data (Ephemeron.K2.create ()))',
    "Ephemeron.K2.blit_data": 'let a = Ephemeron.K2.create () and b = Ephemeron.K2.create () in Ephemeron.K2.set_data a 42; Ephemeron.K2.blit_data a b; so (Ephemeron.K2.get_data b)',
    "Ephemeron.Kn.create": 'let e = Ephemeron.Kn.create 3 in sbools [Ephemeron.Kn.check_key e 0; Ephemeron.Kn.check_data e]',
    "Ephemeron.Kn.make": 'let ks = [|String.make 2 \'a\'; String.make 2 \'b\'|] in let e = Ephemeron.Kn.make ks 42 in so (Ephemeron.Kn.query e ks) ^ ks.(0)',
    "Ephemeron.Kn.query": 'let ks = [|String.make 2 \'a\'|] in let e = Ephemeron.Kn.make ks 42 in so (Ephemeron.Kn.query e [|String.make 2 \'a\'|]) ^ ks.(0)',
    "Ephemeron.Kn.get_key": 'let ks = [|String.make 2 \'a\'; String.make 2 \'b\'|] in let e = Ephemeron.Kn.make ks 1 in (match Ephemeron.Kn.get_key e 1 with Some s -> s | None -> "none") ^ ks.(0)',
    "Ephemeron.Kn.get_key_copy": 'let ks = [|ref 4|] in let e = Ephemeron.Kn.make ks 1 in (match Ephemeron.Kn.get_key_copy e 0 with Some r -> si !r ^ sb (r == ks.(0)) | None -> "none")',
    "Ephemeron.Kn.set_key": 'let e = Ephemeron.Kn.create 2 in let k = String.make 2 \'k\' in Ephemeron.Kn.set_key e 1 k; sbools [Ephemeron.Kn.check_key e 0; Ephemeron.Kn.check_key e 1] ^ k',
    "Ephemeron.Kn.unset_key": 'let ks = [|String.make 2 \'a\'|] in let e = Ephemeron.Kn.make ks 1 in Ephemeron.Kn.unset_key e 0; sb (Ephemeron.Kn.check_key e 0) ^ ks.(0)',
    "Ephemeron.Kn.check_key": 'sb (Ephemeron.Kn.check_key (Ephemeron.Kn.create 2) 1)',
    "Ephemeron.Kn.blit_key": 'let ks = [|String.make 2 \'a\'; String.make 2 \'b\'|] in let e = Ephemeron.Kn.make ks 1 and f = Ephemeron.Kn.create 2 in Ephemeron.Kn.blit_key e 0 f 0 2; sbools [Ephemeron.Kn.check_key f 0; Ephemeron.Kn.check_key f 1] ^ ks.(0)',
    "Ephemeron.Kn.get_data": 'let ks = [|String.make 2 \'a\'|] in let e = Ephemeron.Kn.make ks 42 in so (Ephemeron.Kn.get_data e) ^ ks.(0)',
    "Ephemeron.Kn.get_data_copy": 'let ks = [|String.make 2 \'a\'|] in let v = ref 3 in let e = Ephemeron.Kn.make ks v in (match Ephemeron.Kn.get_data_copy e with Some r -> si !r | None -> "none") ^ ks.(0)',
    "Ephemeron.Kn.set_data": 'let e = Ephemeron.Kn.create 1 in Ephemeron.Kn.set_data e 42; so (Ephemeron.Kn.get_data e)',
    "Ephemeron.Kn.unset_data": 'let e = Ephemeron.Kn.create 1 in Ephemeron.Kn.set_data e 42; Ephemeron.Kn.unset_data e; sb (Ephemeron.Kn.check_data e)',
    "Ephemeron.Kn.check_data": 'sb (Ephemeron.Kn.check_data (Ephemeron.Kn.create 1))',
    "Ephemeron.Kn.blit_data": 'let a = Ephemeron.Kn.create 1 and b = Ephemeron.Kn.create 1 in Ephemeron.Kn.set_data a 42; Ephemeron.Kn.blit_data a b; so (Ephemeron.Kn.get_data b)',
})
for _k, _mk, _key in (("K2", "let a = String.make 2 'a' and b = String.make 2 'b' in", "a b"),
                      ("Kn", "let a = [|String.make 2 'a'|] in", "a")):
    _keep = "a ^ b" if _k == "K2" else "a.(0)"
    CASES.update({
        f"Ephemeron.{_k}.Bucket.make": f"si (Ephemeron.{_k}.Bucket.length (Ephemeron.{_k}.Bucket.make ()))",
        f"Ephemeron.{_k}.Bucket.add": f"let bk = Ephemeron.{_k}.Bucket.make () in {_mk} Ephemeron.{_k}.Bucket.add bk {_key} 42; so (Ephemeron.{_k}.Bucket.find bk {_key}) ^ {_keep}",
        f"Ephemeron.{_k}.Bucket.remove": f"let bk = Ephemeron.{_k}.Bucket.make () in {_mk} Ephemeron.{_k}.Bucket.add bk {_key} 42; Ephemeron.{_k}.Bucket.remove bk {_key}; so (Ephemeron.{_k}.Bucket.find bk {_key}) ^ {_keep}",
        f"Ephemeron.{_k}.Bucket.find": f"let bk = Ephemeron.{_k}.Bucket.make () in {_mk} so (Ephemeron.{_k}.Bucket.find bk {_key}) ^ {_keep}",
        f"Ephemeron.{_k}.Bucket.length": f"let bk = Ephemeron.{_k}.Bucket.make () in {_mk} Ephemeron.{_k}.Bucket.add bk {_key} 1; si (Ephemeron.{_k}.Bucket.length bk) ^ {_keep}",
        f"Ephemeron.{_k}.Bucket.clear": f"let bk = Ephemeron.{_k}.Bucket.make () in {_mk} Ephemeron.{_k}.Bucket.add bk {_key} 1; Ephemeron.{_k}.Bucket.clear bk; si (Ephemeron.{_k}.Bucket.length bk) ^ {_keep}",
    })

CASES.update({
    # Scanf and Scanning, the official scanf.ml whole. The corpus
    # (87/88) carries the conversion matrix and the IO harness
    # carries stdin and files in sandboxes; these cases keep the
    # enumeration honest, one real use per .mli value, with the
    # failure shapes folded in through scaught. The three cases
    # that read stdin are moved to the end by main(), because a
    # scanning buffer would otherwise swallow the read_* script.
    "Scanf.bscanf": r'''let ib = Scanf.Scanning.from_string "42x 7" in
      let a = Scanf.bscanf ib "%d" (fun n -> n) in
      let b = Scanf.bscanf ib "%c %d%n" (fun c n k -> Printf.sprintf "%c%d@%d" c n k) in
      si a ^ "|" ^ b ^ "|" ^ scaught (fun () -> Scanf.bscanf ib "%d" si)''',
    "Scanf.sscanf": r'''Scanf.sscanf "apples=42 2.5 true ffffffffffffffff" "%[^=]=%d %f %B %Lx"
        (fun s n x b i -> Printf.sprintf "%s %d %.17g %b %Ld" s n x b i)
      ^ "|" ^ Scanf.sscanf "1_000 0x2a 'c' \"s\\n\"" "%d %i %C %S"
        (fun a b c s -> Printf.sprintf "%d %d %c %s" a b c (String.escaped s))
      ^ "|" ^ scaught (fun () -> Scanf.sscanf "x" "%d" si)
      ^ "|" ^ scaught (fun () -> Scanf.sscanf "" "%d" si)
      ^ "|" ^ scaught (fun () -> Scanf.sscanf "1" "%*d" (fun _ n -> si n))''',
    # Runs first of the three stdin cases main() moves to the end:
    # the script's tail is "42 apples 2.5\nx=7\nlast-no-newline".
    "Scanf.scanf": r'''Scanf.scanf "%d %s %f\n" (fun n s x -> Printf.sprintf "%d %s %.17g" n s x)''',
    "Scanf.kscanf": r'''let show = function Scanf.Scan_failure m -> "Scan_failure:" ^ m | Failure m -> "Failure:" ^ m | End_of_file -> "End_of_file" | _ -> "other" in
      Scanf.kscanf (Scanf.Scanning.from_string "x") (fun _ e -> show e) "%d" si
      ^ "|" ^ Scanf.kscanf (Scanf.Scanning.from_string "") (fun _ e -> show e) "%d" si
      ^ "|" ^ Scanf.kscanf (Scanf.Scanning.from_string "9999999999999999999") (fun _ e -> show e) "%d" si''',
    "Scanf.ksscanf": r'''Scanf.ksscanf "42" (fun _ _ -> "ef") "%d" si
      ^ "|" ^ Scanf.ksscanf "x" (fun _ _ -> "ef") "%d" si''',
    "Scanf.bscanf_format": r'''let ib = Scanf.Scanning.from_string "\"%d-%s\" rest" in
      let f = Scanf.bscanf_format ib "%d-%s" (fun f -> f) in
      let s = Scanf.bscanf ib " %s" (fun s -> s) in
      string_of_format f ^ " " ^ s''',
    "Scanf.sscanf_format": r'''Scanf.sscanf_format "\"%d %s\"" "%d %s" string_of_format
      ^ "|" ^ scaught (fun () -> Scanf.sscanf_format "\"%s\"" "%d" string_of_format)''',
    "Scanf.format_from_string": r'''let f = Scanf.format_from_string "%05d-%s" "%d-%s" in
      Scanf.sscanf "00042-x" f (fun n s -> Printf.sprintf "%d %s" n s)
      ^ "|" ^ scaught (fun () -> ignore (Scanf.format_from_string "%q" "%d"); "ok")''',
    "Scanf.unescaped": r'''String.escaped (Scanf.unescaped "a\\n\\x41b")
      ^ "|" ^ sb (let s = "a\n\t\"\\ \000\255" in Scanf.unescaped (String.escaped s) = s)
      ^ "|" ^ scaught (fun () -> Scanf.unescaped "\"")''',
    "Scanf.fscanf": r'''sreset (); swrite "sandbox/f" "name = apples\ncount = 42\n";
      let ic = open_in "sandbox/f" in
      let a = Scanf.fscanf ic "name = %s\n" (fun s -> s) in
      let b = Scanf.fscanf ic "count = %d\n" (fun n -> n) in
      close_in ic; a ^ " " ^ si b''',
    "Scanf.kfscanf": r'''sreset (); swrite "sandbox/f" "2.5\n";
      let ic = open_in "sandbox/f" in
      let a = Scanf.kfscanf ic (fun _ _ -> "ef") "%f\n" (fun x -> Printf.sprintf "%.17g" x) in
      let b = Scanf.kfscanf ic (fun _ e -> match e with End_of_file -> "ef End_of_file" | _ -> "ef other") "%d" si in
      close_in ic; a ^ "|" ^ b''',
    # Scanning.stdin continues where Scanf.scanf stopped, lookahead
    # and counters included, because it is the same buffer.
    "Scanf.Scanning.stdin": r'''let ib = Scanf.Scanning.stdin in
      let n = Scanf.bscanf ib "%_c=%d\n" (fun n -> n) in
      Scanf.Scanning.name_of_input ib ^ " " ^ si n''',
    "Scanf.Scanning.open_in": r'''sreset (); swrite "sandbox/f" "42 apples\n";
      let ib = Scanf.Scanning.open_in "sandbox/f" in
      let r = Scanf.bscanf ib "%d %s" (fun n s -> si n ^ " " ^ s) in
      Scanf.Scanning.close_in ib;
      r ^ "|" ^ sb (Scanf.Scanning.open_in "-" == Scanf.Scanning.stdin)
      ^ "|" ^ scaught (fun () -> ignore (Scanf.Scanning.open_in "sandbox/missing"); "ok")''',
    "Scanf.Scanning.open_in_bin": r'''sreset (); swrite "sandbox/f" "A\000B\255 7";
      let ib = Scanf.Scanning.open_in_bin "sandbox/f" in
      let r = Scanf.bscanf ib "%c%c%c%c %d" (fun a b c d n -> Printf.sprintf "%d %d %d %d %d" (Char.code a) (Char.code b) (Char.code c) (Char.code d) n) in
      Scanf.Scanning.close_in ib; r''',
    "Scanf.Scanning.close_in": r'''sreset (); swrite "sandbox/f" "42 7";
      let ic = open_in "sandbox/f" in
      let ib = Scanf.Scanning.from_channel ic in
      let n = Scanf.bscanf ib "%d" (fun n -> n) in
      Scanf.Scanning.close_in ib;
      si n ^ "|" ^ scaught (fun () -> input_line ic)
      ^ "|" ^ (let ib = Scanf.Scanning.from_string "9" in Scanf.Scanning.close_in ib; Scanf.bscanf ib "%d" si)''',
    "Scanf.Scanning.from_file": r'''sreset (); swrite "sandbox/f" "x=7";
      let ib = Scanf.Scanning.from_file "sandbox/f" in
      let r = Scanf.bscanf ib "%_c=%d" si in
      Scanf.Scanning.close_in ib; r''',
    "Scanf.Scanning.from_file_bin": r'''sreset (); swrite "sandbox/f" "\255";
      let ib = Scanf.Scanning.from_file_bin "sandbox/f" in
      let r = Scanf.bscanf ib "%c" (fun c -> si (Char.code c)) in
      Scanf.Scanning.close_in ib; r''',
    "Scanf.Scanning.from_string": r'''let ib = Scanf.Scanning.from_string "a=1 b=2" in
      let a = Scanf.bscanf ib "%_c=%d " (fun n -> n) in
      let b = Scanf.bscanf ib "%_c=%d" (fun n -> n) in
      si a ^ " " ^ si b''',
    "Scanf.Scanning.from_function": r'''let rest = ref "7 8" in
      let next () = match !rest with "" -> raise End_of_file | x -> rest := String.sub x 1 (String.length x - 1); x.[0] in
      let ib = Scanf.Scanning.from_function next in
      let a = Scanf.bscanf ib "%d" (fun n -> n) in
      let b = Scanf.bscanf ib " %d" (fun n -> n) in
      si a ^ " " ^ si b ^ " " ^ sb (Scanf.Scanning.end_of_input ib)''',
    "Scanf.Scanning.from_channel": r'''sreset (); swrite "sandbox/f" "first\ncount = 42\n";
      let ic = open_in "sandbox/f" in
      let line = input_line ic in
      let ib = Scanf.Scanning.from_channel ic in
      let n = Scanf.bscanf ib "count = %d" (fun n -> n) in
      Scanf.Scanning.close_in ib; line ^ " " ^ si n''',
    "Scanf.Scanning.end_of_input": r'''let ib = Scanf.Scanning.from_string "42" in
      let a = Scanf.Scanning.end_of_input ib in
      let n = Scanf.bscanf ib "%d" (fun n -> n) in
      sb a ^ " " ^ si n ^ " " ^ sb (Scanf.Scanning.end_of_input ib)
      ^ " " ^ sb (Scanf.Scanning.end_of_input (Scanf.Scanning.from_string ""))''',
    "Scanf.Scanning.beginning_of_input": r'''let ib = Scanf.Scanning.from_string "42" in
      let a = Scanf.Scanning.beginning_of_input ib in
      let n = Scanf.bscanf ib "%d" (fun n -> n) in
      sb a ^ " " ^ si n ^ " " ^ sb (Scanf.Scanning.beginning_of_input ib)''',
    "Scanf.Scanning.name_of_input": r'''sreset (); swrite "sandbox/f" "1";
      let ib = Scanf.Scanning.open_in "sandbox/f" in
      let a = Scanf.Scanning.name_of_input ib in
      Scanf.Scanning.close_in ib;
      a ^ "|" ^ Scanf.Scanning.name_of_input (Scanf.Scanning.from_string "x")
      ^ "|" ^ Scanf.Scanning.name_of_input (Scanf.Scanning.from_function (fun () -> 'x'))
      ^ "|" ^ (let ic = open_in "sandbox/f" in let s = Scanf.Scanning.name_of_input (Scanf.Scanning.from_channel ic) in close_in ic; s)''',
    # Last of the stdin cases: stdib is stdin, so this reads the
    # script's last word and then past its end.
    "Scanf.Scanning.stdib": r'''let same = Scanf.Scanning.stdib == Scanf.Scanning.stdin in
      let s = Scanf.bscanf Scanf.Scanning.stdib "%s" (fun s -> s) in
      sb same ^ " " ^ s ^ " " ^ sb (Scanf.Scanning.end_of_input Scanf.Scanning.stdib)
      ^ "|" ^ scaught (fun () -> Scanf.bscanf Scanf.Scanning.stdib "%d" si)''',
})

# Atomic, Printexc and Fun. The backtrace cases only sample the
# answers stock gives a program that never turned recording on,
# because those are the answers ocaml-sa gives always: no call stack
# is recorded at a raise here, and record_backtrace true does not
# change that. record_backtrace's own case therefore passes false,
# and the deviation itself is pinned in test/printexc_notty, where a
# case that is supposed to differ belongs. The printer registered
# here matches Stack.Empty only, so later cases keep their stock
# spellings, and the uncaught handler is restored before the case
# returns.
CASES.update({
    "Atomic.make": 'si (Atomic.get (Atomic.make 7))',
    "Atomic.get": 'let a = Atomic.make "x" in Atomic.get a',
    "Atomic.set": 'let a = Atomic.make 1 in Atomic.set a 9; si (Atomic.get a)',
    "Atomic.exchange": 'let a = Atomic.make 1 in si (Atomic.exchange a 9) ^ si (Atomic.get a)',
    "Atomic.compare_and_set": 'let a = Atomic.make 1 in sbools [Atomic.compare_and_set a 1 5; Atomic.compare_and_set a 1 6] ^ si (Atomic.get a)',
    "Atomic.fetch_and_add": 'let a = Atomic.make 10 in si (Atomic.fetch_and_add a 3) ^ si (Atomic.get a)',
    "Atomic.incr": 'let a = Atomic.make 1 in Atomic.incr a; si (Atomic.get a)',
    "Atomic.decr": 'let a = Atomic.make 1 in Atomic.decr a; si (Atomic.get a)',
    "Printexc.to_string": 'Printexc.to_string (Failure "a\\nb") ^ Printexc.to_string Queue.Empty ^ Printexc.to_string (Match_failure ("f.ml", 3, 5))',
    "Printexc.to_string_default": 'Printexc.to_string_default (Fun.Finally_raised (Failure "f"))',
    "Printexc.print": 'si (Printexc.print (fun x -> x + 1) 1)',
    "Printexc.catch": 'si (Printexc.catch (fun x -> x + 1) 1)',
    "Printexc.print_backtrace": 'Printexc.print_backtrace stdout; "empty"',
    "Printexc.get_backtrace": '"[" ^ Printexc.get_backtrace () ^ "]"',
    "Printexc.record_backtrace": 'Printexc.record_backtrace false; sb (Printexc.backtrace_status ())',
    "Printexc.backtrace_status": 'sb (Printexc.backtrace_status ())',
    "Printexc.register_printer": 'Printexc.register_printer (function Stack.Empty -> Some "stack!" | _ -> None); Printexc.to_string Stack.Empty',
    "Printexc.use_printers": '(match Printexc.use_printers Stack.Empty with Some s -> s | None -> "none") ^ (match Printexc.use_printers Not_found with Some _ -> "some" | None -> "none")',
    "Printexc.raw_backtrace_entries": 'si (Array.length (Printexc.raw_backtrace_entries (Printexc.get_raw_backtrace ())))',
    "Printexc.get_raw_backtrace": 'si (Printexc.raw_backtrace_length (try failwith "x" with _ -> Printexc.get_raw_backtrace ()))',
    "Printexc.print_raw_backtrace": 'Printexc.print_raw_backtrace stdout (Printexc.get_raw_backtrace ()); "empty"',
    "Printexc.raw_backtrace_to_string": '"[" ^ Printexc.raw_backtrace_to_string (Printexc.get_raw_backtrace ()) ^ "]"',
    "Printexc.raise_with_backtrace": '(try Printexc.raise_with_backtrace (Failure "rw") (Printexc.get_raw_backtrace ()) with e -> Printexc.to_string e)',
    "Printexc.default_uncaught_exception_handler": 'Printexc.default_uncaught_exception_handler Not_found (Printexc.get_raw_backtrace ()); "done"',
    "Printexc.set_uncaught_exception_handler": 'Printexc.set_uncaught_exception_handler (fun _ _ -> ()); Printexc.set_uncaught_exception_handler Printexc.default_uncaught_exception_handler; "restored"',
    "Printexc.backtrace_slots": '(match Printexc.backtrace_slots (Printexc.get_raw_backtrace ()) with None -> "None" | Some a -> si (Array.length a))',
    "Printexc.raw_backtrace_length": 'si (Printexc.raw_backtrace_length (Printexc.get_raw_backtrace ()))',
    "Printexc.get_raw_backtrace_slot": 'ignore (Printexc.get_raw_backtrace_slot (Printexc.get_raw_backtrace ()) 0); "no exception"',
    "Printexc.exn_slot_id": 'sl [Printexc.exn_slot_id Not_found; Printexc.exn_slot_id (Failure "f"); Printexc.exn_slot_id End_of_file; Printexc.exn_slot_id (Match_failure ("f",1,2))]',
    "Printexc.exn_slot_name": 'Printexc.exn_slot_name Queue.Empty ^ " " ^ Printexc.exn_slot_name (Arg.Bad "x") ^ " " ^ Printexc.exn_slot_name Lazy.Undefined',
    "Fun.id": 'si (Fun.id 3)',
    "Fun.const": 'si (Fun.const 4 "x")',
    "Fun.flip": 'si (Fun.flip ( - ) 1 10)',
    "Fun.negate": 'sb (Fun.negate (fun x -> x > 0) 5)',
    "Fun.protect": 'let r = ref [] in let v = Fun.protect ~finally:(fun () -> r := "fin" :: !r) (fun () -> 41) in si v ^ String.concat "," !r ^ (try Fun.protect ~finally:(fun () -> failwith "f") (fun () -> failwith "w") with e -> Printexc.to_string e)',
})


# Why each uncovered name has no case. The enumeration still counts
# them, the report prints them with these reasons, and the exit
# code judges only the lines that ran, so honest coverage does not
# turn the gate red. A name that goes missing without an entry
# here prints as having no recorded reason, which is the prompt to
# either write its case or say why there isn't one.
UNCOVERED = {
    "Sys.signal": "handlers refuse by name; the backend has no sigaction exit yet, and the constants are covered",
    "Sys.set_signal": "handlers refuse by name, as Sys.signal",
    "Sys.catch_break": "handlers refuse by name, as Sys.signal",
    # Not a gap but a deliberate difference: we report
    # Other \"ocaml-sa\", the script reference reports Bytecode and
    # a stock native binary reports Native. A case could only
    # pass by pretending one of those away, so the name stays
    # uncovered and the deviation stays visible in the reading.
    "Sys.backend_type": "deliberate difference: Other \"ocaml-sa\" against the reference's Bytecode",
    "Sys.Immediate64.Make.repr": "a GADT repr from a functor over two signature arguments; nothing to sample until that shape compiles",
    "Obj.Closure.info": "the bytecode reference says arity 0, start_env 2 for a two-argument closure; stock native and ocaml-sa both say 2 and 3, so a case could only pass by pretending to be bytecode",
    "Gc.get_minor_free": "there is no minor heap",
    "Gc.get_bucket": "there are no major buckets in a non-moving mark-sweep",
    "Gc.get_credit": "the collector is not incremental, so there is no credit",
    "Gc.huge_fallback_count": "there is no huge-allocation fallback path to count",
    "Gc.eventlog_pause": "no eventlog; OCAML_SA_GC_VERBOSE is the tracing surface",
    "Gc.eventlog_resume": "no eventlog, as eventlog_pause",
    "Printexc.get_callstack": "no call stack is recorded, so this answers empty where stock answers real frames even with recording off; pinned in test/printexc_notty",
    "Printexc.backtrace_slots_of_raw_entry": "no raw entry exists to convert, as get_callstack",
    "Printexc.convert_raw_backtrace_slot": "backtrace slots do not exist here, and the row says so rather than inventing one",
    "Printexc.get_raw_backtrace_next_slot": "backtrace slots do not exist here, as convert_raw_backtrace_slot",
    "Printexc.Slot.is_raise": "no slot exists to ask, as get_callstack",
    "Printexc.Slot.is_inline": "no slot exists to ask, as get_callstack",
    "Printexc.Slot.location": "no slot exists to ask, as get_callstack",
    "Printexc.Slot.name": "no slot exists to ask, as get_callstack",
    "Printexc.Slot.format": "no slot exists to ask, as get_callstack",
}

HEADER = """
[@@@warning "-3"]
let si = string_of_int
let sb b = if b then "true" else "false"
let sl l =
  "[" ^ List.fold_left (fun a x -> a ^ string_of_int x ^ ";") "" l ^ "]"
let so = function Some n -> "Some " ^ string_of_int n | None -> "None"
let sa a = "[|" ^ Array.fold_left (fun s x -> s ^ string_of_int x ^ ";") "" a ^ "|]"
let sf a = "[|" ^ Array.fold_left (fun s x -> s ^ string_of_float x ^ ";") "" a ^ "|]"
let hexb b =
  Bytes.fold_left (fun s c -> s ^ string_of_int (Char.code c) ^ ".") "" b
let dec d =
  string_of_int (Uchar.utf_decode_length d) ^ ":"
  ^ string_of_int (Uchar.to_int (Uchar.utf_decode_uchar d)) ^ ":"
  ^ sb (Uchar.utf_decode_is_valid d)
module SweepMap = Map.Make (Int)
module SweepSet = Set.Make (Int)
let spair (k, v) = string_of_int k ^ ":" ^ string_of_int v
let sbindings l =
  "{" ^ List.fold_left (fun a p -> a ^ spair p ^ ";") "" l ^ "}"
let smp m = sbindings (SweepMap.bindings m)
let sst s = sl (SweepSet.elements s)
let spairopt = function Some p -> "Some " ^ spair p | None -> "None"
(* Built out of order on purpose, so choose sees a tree the
   rebalancing actually shaped, not a degenerate insert run. *)
let sweep_map =
  List.fold_left (fun m (k, v) -> SweepMap.add k v m) SweepMap.empty
    [(5, 50); (1, 10); (9, 90); (3, 30); (7, 70); (2, 20); (8, 80)]
let sweep_map2 =
  List.fold_left (fun m (k, v) -> SweepMap.add k v m) SweepMap.empty
    [(9, 900); (4, 400); (3, 300); (10, 1000); (0, 5)]
let sweep_set = SweepSet.of_list [5; 1; 9; 3; 7; 2; 8; 3]
let sweep_set2 = SweepSet.of_list [9; 4; 3; 10; 0; 4]
let sinvalid f = try f () with Invalid_argument s -> "Invalid:" ^ s
let sjoin f l =
  "[" ^ List.fold_left (fun a x -> a ^ f x ^ ";") "" l ^ "]"
(* Draws in the order they happen. List.init calls its function
   back to front, so a sequence of Random draws through it would
   print reversed against the order the state actually moved. *)
let rec sdraws n f =
  if n <= 0 then [] else let x = f () in x :: sdraws (n - 1) f
let sfl x = string_of_float x ^ "/" ^ Int64.to_string (Int64.bits_of_float x)
let sbools l =
  List.fold_left (fun a b -> a ^ (if b then "t" else "f")) "" l
let shashes l =
  String.concat " " (List.map (fun (n, v) -> n ^ "=" ^ si v) l)
(* Shapes for the hash cases: a mixed record, an all-float record
   (the flat float block), constant and carrying constructors, and
   structures deep enough to run out of hash budget. *)
type sweep_rec = { sx : int; sy : string; sz : float }
type sweep_frec = { fa : float; fb : float }
type sweep_var = SweepA | SweepB of int | SweepC of string * int | SweepD
type sweep_tree = SweepLeaf of int | SweepNode of sweep_tree * sweep_tree
let rec sweep_tree d n =
  if d = 0 then SweepLeaf n
  else SweepNode (sweep_tree (d - 1) n, sweep_tree (d - 1) (n + 1))
let rec sweep_chain n =
  if n = 0 then SweepLeaf 0 else SweepNode (SweepLeaf n, sweep_chain (n - 1))
type sweep_cyc = { mutable snext : sweep_cyc option; sid : int }
let sweep_cyclic_hash () =
  let a = { snext = None; sid = 7 } in
  let b = { snext = Some a; sid = 8 } in
  a.snext <- Some b;
  Hashtbl.hash a
(* Hashtbl fixtures. The builders return a fresh table per call
   because the cases mutate what they get. Make hashes with
   Hashtbl.hash itself, so its order matches the generic table's;
   MakeSeeded offsets the library seed, because ~random:false
   passes seed 0 and an unoffset seeded_hash would leave the
   deterministic samples never exercising a nonzero seed. *)
module SweepHash = Hashtbl.Make (struct
    type t = string
    let equal = String.equal
    let hash = Hashtbl.hash
  end)
module SweepSeeded = Hashtbl.MakeSeeded (struct
    type t = string
    let equal = String.equal
    let hash seed s = Hashtbl.seeded_hash (seed + 12345) s
  end)
let sweep_words =
  [("apple", 1); ("banana", 11); ("cherry", 21); ("date", 31);
   ("elder", 41); ("fig", 51); ("grape", 61); ("kiwi", 71);
   ("lemon", 81); ("mango", 91); ("nut", 101); ("olive", 111)]
let skvs l =
  "{" ^ List.fold_left (fun a (k, v) -> a ^ k ^ ":" ^ si v ^ ";") "" l ^ "}"
let sht h = skvs (List.of_seq (Hashtbl.to_seq h))
let shmake h = skvs (List.of_seq (SweepHash.to_seq h))
let shseeded h = skvs (List.of_seq (SweepSeeded.to_seq h))
let sstats s =
  si s.Hashtbl.num_bindings ^ "/" ^ si s.Hashtbl.num_buckets ^ "/"
  ^ si s.Hashtbl.max_bucket_length ^ sa s.Hashtbl.bucket_histogram
let sweep_ht_fill h =
  List.iter (fun (k, v) -> Hashtbl.add h k v) sweep_words;
  Hashtbl.add h "fig" 999; h
let sweep_make_fill h =
  List.iter (fun (k, v) -> SweepHash.add h k v) sweep_words;
  SweepHash.add h "fig" 999; h
let sweep_seeded_fill h =
  List.iter (fun (k, v) -> SweepSeeded.add h k v) sweep_words;
  SweepSeeded.add h "fig" 999; h
let sweep_ht () = sweep_ht_fill (Hashtbl.create ~random:false 16)
let sweep_make () = sweep_make_fill (SweepHash.create 16)
let sweep_seeded () = sweep_seeded_fill (SweepSeeded.create ~random:false 16)
(* Sixteen buckets to three hundred bindings: four resizes, ending
   at 256 buckets, so stats and the order code both see rehashing
   that really happened. *)
let sweep_ht_big () =
  let h = Hashtbl.create ~random:false 16 in
  for i = 0 to 299 do Hashtbl.add h ("k" ^ si i) i done; h
let sweep_make_big () =
  let h = SweepHash.create 16 in
  for i = 0 to 299 do SweepHash.add h ("k" ^ si i) i done; h
let sweep_seeded_big () =
  let h = SweepSeeded.create ~random:false 16 in
  for i = 0 to 299 do SweepSeeded.add h ("k" ^ si i) i done; h
let sweep_ht_int () =
  let h = Hashtbl.create ~random:false 16 in
  List.iter (fun (k, v) -> Hashtbl.add h k v)
    [(0, 0); (1, 10); (-1, 20); (42, 30); (1000, 40); (-999, 50);
     (7, 60); (8, 70); (9, 80); (10, 90); (123456, 100);
     (max_int, 110); (min_int, 120)];
  h
let sweep_ht_tuple () =
  let h = Hashtbl.create ~random:false 16 in
  List.iter (fun (k, v) -> Hashtbl.add h k v)
    [(("a", 1), 10); (("a", 2), 20); (("b", 1), 30); (("", 0), 40);
     (("a", -1), 50); (("longer key", 999), 60)];
  "{" ^ List.fold_left
          (fun a ((s, i), v) -> a ^ s ^ "," ^ si i ^ ":" ^ si v ^ ";")
          "" (List.of_seq (Hashtbl.to_seq h))
  ^ "}" ^ si (Hashtbl.find h ("a", 2))
let sweep_ht_float () =
  let h = Hashtbl.create ~random:false 16 in
  Hashtbl.add h nan 1; Hashtbl.add h 0. 2; Hashtbl.add h (-0.) 3;
  Hashtbl.add h 1.5 4; Hashtbl.add h infinity 5;
  "{" ^ List.fold_left
          (fun a (k, v) -> a ^ string_of_float k ^ ":" ^ si v ^ ";")
          "" (List.of_seq (Hashtbl.to_seq h))
  ^ "}" ^ si (Hashtbl.find h nan) ^ "/" ^ si (Hashtbl.find h 0.)
  ^ sl (Hashtbl.find_all h (-0.)) ^ si (Hashtbl.length h)
(* File fixtures. The harness runs stock and us one after the other
   in the same working directory, so sreset is what keeps the cases
   honest: back to the starting directory, sandbox removed whole
   and rebuilt empty, every file a case reads built by that case.
   scaught prints exception text in full, Sys_error paths included,
   because the paths are relative and the text is part of the
   contract. sperm goes through stat because the Unix module is not
   in this program and permissions would otherwise be a promise
   nobody checked; the paths it sees are the simple ones the cases
   made. *)
let sroot = Sys.getcwd ()
let scaught f =
  try f () with
  | Sys_error s -> "Sys_error:" ^ s
  | End_of_file -> "End_of_file"
  | Invalid_argument s -> "Invalid:" ^ s
  | Failure s -> "Failure:" ^ s
  | Scanf.Scan_failure s -> "Scan_failure:" ^ s
  | Not_found -> "Not_found"
let rec sclean p =
  if Sys.file_exists p then
    if Sys.is_directory p then begin
      Array.iter (fun n -> sclean (p ^ "/" ^ n)) (Sys.readdir p);
      Sys.rmdir p
    end else Sys.remove p
let sreset () =
  Sys.chdir sroot; sclean "sandbox"; Sys.mkdir "sandbox" 0o755
let swrite p s =
  let oc = open_out_bin p in output_string oc s; close_out oc
let sread p =
  let ic = open_in_bin p in
  let s = really_input_string ic (in_channel_length ic) in
  close_in ic; s
let sesc s = hexb (Bytes.of_string s)
let sstrs l = "[" ^ List.fold_left (fun a x -> a ^ x ^ ";") "" l ^ "]"
let soptstr = function Some s -> "Some [" ^ s ^ "]" | None -> "None"
let sperm p =
  ignore (Sys.command ("stat -c %a " ^ p ^ " > sandbox/.perm 2>/dev/null"));
  String.trim (sread "sandbox/.perm")
(* Format cases. sfmt runs a body on a fresh buffer formatter and
   escapes what landed, because boxes make newlines and the sweep
   compares one line per case. sstd does the same for the
   unprefixed family by pointing std_formatter at a buffer, then
   restoring the output functions, geometry, tag settings and tag
   functions it may have changed. *)
let sfmt f =
  let b = Buffer.create 64 in
  let fmt = Format.formatter_of_buffer b in
  let r = f fmt in
  Format.pp_print_flush fmt ();
  sesc (Buffer.contents b) ^ "|" ^ r
let sstd f =
  let b = Buffer.create 64 in
  let saved_out = Format.pp_get_formatter_out_functions Format.std_formatter () in
  let saved_geo = Format.pp_get_geometry Format.std_formatter () in
  let saved_stag = Format.pp_get_formatter_stag_functions Format.std_formatter () in
  Format.pp_set_formatter_out_functions Format.std_formatter
    (Format.pp_get_formatter_out_functions (Format.formatter_of_buffer b) ());
  let r = f () in
  Format.pp_print_flush Format.std_formatter ();
  Format.pp_set_formatter_out_functions Format.std_formatter saved_out;
  Format.pp_set_geometry Format.std_formatter
    ~max_indent:saved_geo.Format.max_indent ~margin:saved_geo.Format.margin;
  Format.pp_set_formatter_stag_functions Format.std_formatter saved_stag;
  Format.pp_set_mark_tags Format.std_formatter false;
  Format.pp_set_print_tags Format.std_formatter false;
  Format.pp_set_ellipsis_text Format.std_formatter ".";
  Format.pp_set_max_boxes Format.std_formatter 0;
  sesc (Buffer.contents b) ^ "|" ^ r
let sitems l =
  String.concat ";"
    (List.map
       (function
        | Format.Output_string s -> "S(" ^ s ^ ")"
        | Format.Output_flush -> "FL"
        | Format.Output_newline -> "NL"
        | Format.Output_spaces n -> "SP" ^ si n
        | Format.Output_indent n -> "IN" ^ si n)
       l)
(* Marshal, Weak, Ephemeron, Obj and Gc fixtures. Values that have
   to die are made inside these helpers, so nothing in a case's own
   frame still names them when the collection runs. *)
let shex s =
  let b = Buffer.create 32 in
  String.iter (fun c -> Printf.bprintf b "%02x" (Char.code c)) s;
  Buffer.contents b
let sweep_weak_dead () =
  let w = Weak.create 3 in
  Weak.set w 0 (Some (String.make 5 'a'));
  Weak.set w 1 (Some (String.make 5 'b'));
  w
let sweep_ephe_dead () =
  Ephemeron.K1.make (String.make 3 'k') (String.make 4 'd')
let sweep_fin c =
  let x = String.make 10 'x' in Gc.finalise (fun v -> c := String.length v) x
let sweep_fin_last c =
  let x = String.make 10 'x' in Gc.finalise_last (fun () -> incr c) x
module SweepWeakSet = Weak.Make (struct
    type t = string
    let equal = String.equal
    let hash = Hashtbl.hash
  end)
let sweep_ws_dead t = SweepWeakSet.add t (String.make 3 'x')
let sweep_ws () =
  let t = SweepWeakSet.create 16 in
  let ks = List.map (fun s -> s ^ "") [ "apple"; "banana"; "cherry"; "date" ] in
  List.iter (SweepWeakSet.add t) ks;
  (t, ks)
module SweepK1 = Ephemeron.K1.Make (struct
    type t = string
    let equal = String.equal
    let hash = Hashtbl.hash
  end)
module SweepK1S = Ephemeron.K1.MakeSeeded (struct
    type t = string
    let equal = String.equal
    let hash seed s = Hashtbl.seeded_hash (seed + 12345) s
  end)
let sweep_words2 = [ ("apple", 1); ("banana", 11); ("cherry", 21); ("date", 31);
                     ("elder", 41); ("fig", 51) ]
let sweep_k1 () =
  let h = SweepK1.create 16 in
  let ks = List.map (fun (k, v) -> let k = k ^ "" in SweepK1.add h k v; k) sweep_words2 in
  (h, ks)
let sweep_k1s () =
  let h = SweepK1S.create ~random:false 16 in
  let ks = List.map (fun (k, v) -> let k = k ^ "" in SweepK1S.add h k v; k) sweep_words2 in
  (h, ks)
let sweep_k1_dead h = SweepK1.add h (String.make 3 'x') 7
let sweep_k1s_dead h = SweepK1S.add h (String.make 3 'x') 7
let ssorted l = skvs (List.sort compare l)
let sstats2 s =
  si s.Hashtbl.num_bindings ^ "/" ^ si s.Hashtbl.num_buckets
let run name f =
  print_string name; print_char '=';
  (try print_string (f ())
   with
   | Failure s -> print_string ("Failure:" ^ s)
   | Invalid_argument s -> print_string ("Invalid:" ^ s)
   | Not_found -> print_string "Not_found"
   | Division_by_zero -> print_string "Division_by_zero"
   | Scanf.Scan_failure s -> print_string ("Scan_failure:" ^ s)
   | End_of_file -> print_string "End_of_file"
   | Queue.Empty -> print_string "Queue.Empty"
   | Stack.Empty -> print_string "Stack.Empty"
   | Seq.Forced_twice -> print_string "Forced_twice");
  print_newline ()
let () =
"""


def surface():
    names = []
    stdlib = subprocess.check_output(["ocamlc", "-where"], text=True).strip()
    for mod in MODULES:
        path = os.path.join(stdlib, mod.lower() + ".mli")
        text = open(path).read()
        # Drop comments so commented-out declarations do not count.
        text = re.sub(r"\(\*.*?\*\)", "", text, flags=re.S)
        if mod == "Scanf":
            # The Scanning signature is not indented, so its vals
            # would read as top-level Scanf values. SIGNATURES picks
            # them up under their real prefix instead.
            text = re.sub(r"module Scanning\s*:\s*sig\b.*?^\s*end\b", "",
                          text, flags=re.S | re.M)
        for m in re.finditer(r"^(?:val|external)\s+([a-z][a-zA-Z0-9_']*)", text, re.M):
            names.append(f"{mod}.{m.group(1)}")
    # The nested surfaces in SIGNATURES. Cut each signature out
    # first and scan only inside it: scanning a whole file for
    # indented vals would also catch the input signatures --
    # OrderedType's compare, HashedType's equal and hash -- which
    # are the caller's to supply, not the library's to test. None
    # of these signatures nests a sig of its own, so the first end
    # at the start of a line closes it; if a future one does nest
    # one, this cut needs to count depth instead.
    for mod, locator, prefix in SIGNATURES:
        path = os.path.join(stdlib, mod.lower() + ".mli")
        text = re.sub(r"\(\*.*?\*\)", "", open(path).read(), flags=re.S)
        sig = re.search(locator + r"(.*?)^\s*end\b",
                        text, flags=re.S | re.M)
        if sig is None:
            raise SystemExit(f"sweep: no {prefix} signature found in {path}")
        for m in re.finditer(r"^\s*(?:val|external)\s+([a-z][a-zA-Z0-9_']*)",
                             sig.group(1), re.M):
            names.append(f"{prefix}.{m.group(1)}")
    # Stdlib's top-level channels live inside stdlib.mli, which is
    # far too big to enumerate whole, so this cuts out its
    # {1 Input/output} section by heading and scans that. The
    # section runs to {1 References}, and LargeFile sits inside it
    # as an indented sig, so its six values are cut out first and
    # kept under their own prefix while the top-level scan, which
    # only matches at the start of a line, cannot double-count
    # them. exit and at_exit are the {1 Program termination}
    # section, not this one, and unsafe_really_input is marked
    # system use only; neither belongs to an IO enumeration, and
    # the termination behaviour has its own harness.
    text = open(os.path.join(stdlib, "stdlib.mli")).read()
    io = re.search(r"\{1 Input/output\}(.*?)\{1 References\}",
                   text, flags=re.S)
    if io is None:
        raise SystemExit("sweep: no Input/output section in stdlib.mli")
    io = re.sub(r"\(\*.*?\*\)", "", io.group(1), flags=re.S)
    for m in re.finditer(r"^(?:val|external)\s+([a-z][a-zA-Z0-9_']*)",
                         io, re.M):
        names.append(f"Stdlib.{m.group(1)}")
    large = re.search(r"module LargeFile\s*:\s*sig\b(.*?)\bend\b",
                      io, flags=re.S)
    if large is None:
        raise SystemExit("sweep: no LargeFile signature in stdlib.mli")
    for m in re.finditer(r"^\s*(?:val|external)\s+([a-z][a-zA-Z0-9_']*)",
                         large.group(1), re.M):
        names.append(f"Stdlib.LargeFile.{m.group(1)}")
    # The one name no scan above can see: Sys.Immediate64 nests a
    # functor whose result sig holds repr, and SIGNATURES' cut
    # stops at the first end, which belongs to Non_immediate. It
    # goes in by hand so the denominator does not quietly lose it.
    names.append("Sys.Immediate64.Make.repr")
    # Ephemeron's K1, K2 and Kn each nest a Bucket sig, so the
    # SIGNATURES cut (first end wins) would mix the bucket's vals
    # into the module's and collide on make and length. Cut each
    # module at its Bucket instead, then scan the bucket on its own.
    # The K2 and Kn functors return the same S and SeededS over the
    # same GenHashTable as K1's, which the SIGNATURES entries
    # already enumerate; GenHashTable itself takes a container
    # signature from the caller, so it has no values of its own.
    text = open(os.path.join(stdlib, "ephemeron.mli")).read()
    text = re.sub(r"\(\*.*?\*\)", "", text, flags=re.S)
    for mod in ("K1", "K2", "Kn"):
        sec = re.search(rf"module {mod} : sig(.*?)^end", text,
                        flags=re.S | re.M)
        if sec is None:
            raise SystemExit(f"sweep: no Ephemeron.{mod} in ephemeron.mli")
        main, _, bucket = sec.group(1).partition("module Bucket")
        for m in re.finditer(r"^\s*val\s+([a-z][a-zA-Z0-9_']*)", main, re.M):
            names.append(f"Ephemeron.{mod}.{m.group(1)}")
        for m in re.finditer(r"^\s*val\s+([a-z][a-zA-Z0-9_']*)", bucket, re.M):
            names.append(f"Ephemeron.{mod}.Bucket.{m.group(1)}")
    return names


def main():
    os.makedirs(WORK, exist_ok=True)
    names = surface()
    covered = [n for n in names if n in CASES]
    missing = [n for n in names if n not in CASES]
    # Count gate, before anything builds: totals pinned above,
    # every uncovered name recorded in UNCOVERED, no stale
    # UNCOVERED entry, and no orphan CASES key outside the
    # enumerated surface (it would silently never run).
    orphans = [n for n in CASES if n not in names]
    unrecorded = [n for n in missing if n not in UNCOVERED]
    stale_early = [n for n in UNCOVERED if n not in missing]
    if (len(names) != EXPECTED_SURFACE
            or len(covered) != EXPECTED_COVERED
            or len(missing) != EXPECTED_UNCOVERED
            or orphans or unrecorded or stale_early):
        print(f"sweep count gate FAIL: surface {len(names)}/"
              f"{EXPECTED_SURFACE} covered {len(covered)}/"
              f"{EXPECTED_COVERED} uncovered {len(missing)}/"
              f"{EXPECTED_UNCOVERED}")
        for label, bad in (("orphan case", orphans),
                           ("unrecorded uncovered", unrecorded),
                           ("stale UNCOVERED", stale_early)):
            for name in bad:
                print(f"  {label}: {name}")
        return 1
    # The three Scanf cases that read stdin run after everything
    # else that touches it, in this order. A scanning buffer takes
    # the channel in 1024-byte chunks, so a scanf in .mli order
    # would swallow the whole read_* script into its buffer and
    # those cases would all read end of input -- on both sides,
    # which is the dangerous part, because the sweep would stay
    # green while covering nothing. The IO harness owns scanf over
    # pipes, files and closed descriptors; here the cases just have
    # to read real input without stealing anyone else's.
    stdin_cases = ["Scanf.scanf", "Scanf.Scanning.stdin",
                   "Scanf.Scanning.stdib"]
    moved = [n for n in stdin_cases if n in covered]
    covered = [n for n in covered if n not in stdin_cases] + moved
    # Hashtbl.randomize is a process-wide, one-way switch, and
    # of_seq and the default create have no ~random:false to hide
    # behind, so the case that flips it runs last whatever order
    # the .mli declares things in. Everything before it can then
    # compare bucket order honestly, defaults included.
    if "Hashtbl.randomize" in covered:
        covered.remove("Hashtbl.randomize")
        covered.append("Hashtbl.randomize")
    src = os.path.join(WORK, "sweep.ml")
    with open(src, "w") as f:
        f.write(HEADER)
        # Cases chunk into small functions: the backend refuses a
        # function past 10000 instructions (FnSizeLimitExceeded),
        # and one main with every case crossed it when String,
        # Bytes, Array and Buffer joined. The limit itself went to
        # bear as a backend gap; chunking here is just the sweep
        # not depending on his answer.
        chunks = [covered[i:i + 40] for i in range(0, len(covered), 40)]
        f.write("  ()\n")
        for i, chunk in enumerate(chunks):
            f.write(f"let chunk{i} () =\n")
            for name in chunk:
                f.write(f"  run {json.dumps(name)} (fun () -> {CASES[name]});\n")
            f.write("  ()\n")
        f.write("let () = " + "; ".join(f"chunk{i} ()" for i in range(len(chunks))) + "\n")
    # An OCAMLRUNPARAM with the R flag in the caller's environment
    # would randomise default hash tables on both sides, each with
    # its own entropy, and the order cases would fail for a reason
    # that has nothing to do with the compiler. The vendored
    # hashtbl reads the same variables stock does, so both runs get
    # them scrubbed.
    env = {k: v for k, v in os.environ.items()
           if k not in ("OCAMLRUNPARAM", "CAMLRUNPARAM",
                        "OCAML_SA_SWEEP_ABSENT")}
    # What the file and system cases get from their surroundings,
    # identical on both sides. The working directory is the work
    # dir itself, so the cases' sandbox lands there whatever
    # directory the sweep was invoked from and Sys.getcwd has a
    # real value to agree on; the cases rebuild that sandbox per
    # case, which is what makes running second in it safe. TMPDIR
    # contains the default-directory temporary files, the two
    # OCAML_SA_SWEEP variables give getenv a value and an empty
    # value to tell apart from the scrubbed absent one, and the
    # umask is fixed here, once, so permissions read back through
    # stat do not depend on the caller's shell. The arguments go
    # after argv.(0) on both sides -- a script path for stock, the
    # binary for us -- and include a space and an empty string,
    # the two arguments quoting bugs eat. stdin is a script the
    # read_* cases consume in .mli order, with a Scanf tail after
    # it that main() runs last, ending past end of input on
    # purpose; nothing else may read it.
    tmp = os.path.join(WORK, "tmp")
    os.makedirs(tmp, exist_ok=True)
    env.update({"TMPDIR": tmp,
                "OCAML_SA_SWEEP": "sweep-value-42",
                "OCAML_SA_SWEEP_EMPTY": ""})
    os.umask(0o022)
    args = ["sweep-arg", "second arg", "--flag=1", ""]
    stdin = ("hello stdin\nnot-an-int\n0x2a\n-17\n12x\n2.5e2\n"
             "not-a-float\n3.25\n42 apples 2.5\nx=7\nlast-no-newline")
    ref = subprocess.run(["ocaml", src] + args, capture_output=True,
                         text=True, env=env, cwd=WORK, input=stdin,
                         timeout=60)
    # The backend recurses with the size of the whole program and
    # crossed the default 8MB stack somewhere between 750 and 800
    # cases (a 5.2MB .sa, "Fatal error: exception Stack overflow"
    # from build-asm within a second, while our frontend compiles
    # the same program fine and 16MB is enough for the backend).
    # That is a backend bug for bear, not something the sweep
    # should hide by shrinking, so the build gets a bigger stack
    # and the reading stays about the library.
    soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
    want = 64 * 1024 * 1024
    if hard != resource.RLIM_INFINITY:
        want = min(want, hard)
    if soft < want:
        resource.setrlimit(resource.RLIMIT_STACK, (want, hard))
    build = subprocess.run(
        [os.path.join(HERE, "compile.sh"), src, "-o", os.path.join(WORK, "sweep")],
        capture_output=True, text=True)
    if build.returncode != 0:
        print("sweep build failed:")
        print(build.stdout[-2000:], build.stderr[-2000:])
        return 1
    # A hang is a result too, and the lines printed before it say
    # exactly which case stopped -- run flushes per case -- so a
    # timeout keeps the partial output instead of raising through
    # the reading.
    try:
        got = subprocess.run([os.path.join(WORK, "sweep")] + args,
                             capture_output=True, text=True, timeout=60,
                             env=env, cwd=WORK, input=stdin)
        got_stdout, got_stderr, got_rc = got.stdout, got.stderr, got.returncode
    except subprocess.TimeoutExpired as e:
        got_stdout = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        got_stderr = (e.stderr or b"").decode() if isinstance(e.stderr, bytes) else (e.stderr or "")
        got_rc = "timeout"
        lines = got_stdout.splitlines()
        print(f"  ours timed out after {len(lines)} lines; last line: "
              f"{lines[-1]!r}" if lines else "  ours timed out silently")
    ref_lines = ref.stdout.splitlines()
    got_lines = got_stdout.splitlines()
    passed = sum(1 for a, b in zip(ref_lines, got_lines) if a == b)
    total = max(len(ref_lines), len(got_lines))
    for a, b in zip(ref_lines, got_lines):
        if a != b:
            print(f"  mismatch: stock {a!r} ours {b!r}")
    # Lines and cases are different numbers now that print_endline
    # and print_newline really end a line each, so the reading
    # gives both rather than calling lines cases. Uncovered names
    # print with the reason recorded in UNCOVERED; one without an
    # entry there is a case somebody still owes.
    if ref.returncode != 0:
        print(f"  stock exited {ref.returncode}: {ref.stderr[-500:]!r}")
    if got_rc != 0:
        print(f"  ours exited {got_rc}: {got_stderr[-500:]!r}")
    print(f"sweep: {passed}/{total} lines match stock 4.14.1 "
          f"({len(covered)} cases); "
          f"coverage {len(covered)}/{len(names)} enumerated .mli values")
    for name in missing:
        print(f"  uncovered: {name} -- "
              f"{UNCOVERED.get(name, 'no recorded reason')}")
    stale = [n for n in UNCOVERED if n not in missing]
    if stale:
        print(f"  UNCOVERED is stale about: {', '.join(stale)}")
    return 0 if (passed == total and ref.returncode == 0
                 and got_rc == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
