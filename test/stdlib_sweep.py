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
           "Bool", "Int", "Char"]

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
}

HEADER = """
let si = string_of_int
let sb b = if b then "true" else "false"
let sl l =
  "[" ^ List.fold_left (fun a x -> a ^ string_of_int x ^ ";") "" l ^ "]"
let so = function Some n -> "Some " ^ string_of_int n | None -> "None"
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
    return names


def main():
    os.makedirs(WORK, exist_ok=True)
    names = surface()
    covered = [n for n in names if n in CASES]
    missing = [n for n in names if n not in CASES]
    src = os.path.join(WORK, "sweep.ml")
    with open(src, "w") as f:
        f.write(HEADER)
        for name in covered:
            f.write(f"  run {json.dumps(name)} (fun () -> {CASES[name]});\n")
        f.write("  ()\n")
    ref = subprocess.run(["ocaml", src], capture_output=True, text=True)
    build = subprocess.run(
        [os.path.join(HERE, "compile.sh"), src, "-o", os.path.join(WORK, "sweep")],
        capture_output=True, text=True)
    if build.returncode != 0:
        print("sweep build failed:")
        print(build.stdout[-2000:], build.stderr[-2000:])
        return 1
    got = subprocess.run([os.path.join(WORK, "sweep")],
                         capture_output=True, text=True, timeout=30)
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
