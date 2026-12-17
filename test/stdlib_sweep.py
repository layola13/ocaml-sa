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
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work", "sweep")
MODULES = ["List", "Seq", "Option", "Result", "Queue", "Stack",
           "Bool", "Int", "Char", "String", "Bytes", "Array", "Buffer",
           "Hashtbl", "Random", "Digest"]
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
]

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
    # Digest's string face. channel, file and input need real file
    # IO and stay out of CASES on purpose: the enumeration still
    # counts them, the report names them uncovered, and the exit
    # code judges only the lines that ran, so honest coverage does
    # not turn the gate red before the IO section lands.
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

HEADER = """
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
let run name f =
  print_string name; print_char '=';
  (try print_string (f ())
   with
   | Failure s -> print_string ("Failure:" ^ s)
   | Invalid_argument s -> print_string ("Invalid:" ^ s)
   | Not_found -> print_string "Not_found"
   | Division_by_zero -> print_string "Division_by_zero"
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
    return names


def main():
    os.makedirs(WORK, exist_ok=True)
    names = surface()
    covered = [n for n in names if n in CASES]
    missing = [n for n in names if n not in CASES]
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
           if k not in ("OCAMLRUNPARAM", "CAMLRUNPARAM")}
    ref = subprocess.run(["ocaml", src], capture_output=True, text=True,
                         env=env)
    build = subprocess.run(
        [os.path.join(HERE, "compile.sh"), src, "-o", os.path.join(WORK, "sweep")],
        capture_output=True, text=True)
    if build.returncode != 0:
        print("sweep build failed:")
        print(build.stdout[-2000:], build.stderr[-2000:])
        return 1
    got = subprocess.run([os.path.join(WORK, "sweep")],
                         capture_output=True, text=True, timeout=30,
                         env=env)
    ref_lines = ref.stdout.splitlines()
    got_lines = got.stdout.splitlines()
    passed = sum(1 for a, b in zip(ref_lines, got_lines) if a == b)
    total = max(len(ref_lines), len(got_lines))
    for a, b in zip(ref_lines, got_lines):
        if a != b:
            print(f"  mismatch: stock {a!r} ours {b!r}")
    print(f"sweep: {passed}/{total} cases match stock 4.14.1; "
          f"coverage {len(covered)}/{len(names)} enumerated .mli values"
          + (f"; uncovered: {', '.join(missing)}" if missing else ""))
    return 0 if passed == total and ref.returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
