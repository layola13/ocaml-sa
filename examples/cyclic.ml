(* 环值：地址先存在，字段后填。
   let rec 不只是递归函数。只要类型检查器看得出每个名字都被构造子
   护着、块的宽度又能提前知道，数据本身就能成环，尾巴指的真是它
   自己，不是展开的一份拷贝。 *)

let rec take n = function
  | [] -> []
  | x :: xs -> if n = 0 then [] else x :: take (n - 1) xs

(* 最小的一环，和互递归的一对。 *)
let rec ones = 1 :: ones
let rec evens = 0 :: odds and odds = 1 :: evens

(* 真正用得上的形状是带父指针的树。父指针让树成了环，过去只能先建
   好再用 mutable 字段补回去；现在定义里就能写全，字段也不必可变。 *)
type node = { name : string; kids : node array; parent : node }

let rec root = { name = "root"; kids = [| left; right |]; parent = root }
and left = { name = "left"; kids = [| leaf |]; parent = root }
and right = { name = "right"; kids = [||]; parent = root }
and leaf = { name = "leaf"; kids = [||]; parent = left }

let rec path n =
  if n.parent == n then [ n.name ] else path n.parent @ [ n.name ]

(* 闭包和环也能互相提：函数在列表里，函数又看得见列表。 *)
let rec counters = next :: counters
and next =
  let r = ref 0 in
  fun () -> incr r; if List.hd counters == next then !r else - !r

let () =
  Printf.printf "ones: %s\n"
    (String.concat " " (List.map string_of_int (take 6 ones)));
  Printf.printf "evens: %s\n"
    (String.concat " " (List.map string_of_int (take 6 evens)));
  Printf.printf "the tail really is the list: %b\n" (List.tl ones == ones);
  Printf.printf "path to leaf: %s\n" (String.concat "/" (path leaf));
  Printf.printf "leaf's grandparent is root: %b\n"
    (leaf.parent.parent == root);
  (* 每次拿到的都是列表里同一个闭包，所以计数接着走。 *)
  let f = List.hd counters and g = List.hd (List.tl counters) in
  Printf.printf "counter: %d %d %d, same closure: %b\n" (f ()) (g ())
    (f ()) (f == g);
  (* hash 对环有上限，十个有意义的值就停；结构比较没有环检测，
     两个不同的等值环在原版里一样不会终止，所以这里不演示它。 *)
  Printf.printf "hash of ones: %d, compare with itself: %d\n"
    (Hashtbl.hash ones) (compare ones ones)
