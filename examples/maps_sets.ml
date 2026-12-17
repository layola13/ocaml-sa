(* 函子、Map 和 Set。
   Map.Make 吃一个有序类型，吐一整个映射模块；这里两个应用
   各自独立。官方 map.ml 和 set.ml 是未改一字 vendored 的。 *)

module StringMap = Map.Make (String)
module IntSet = Set.Make (Int)

(* 自己写的小函子：给任何类型套一个带计数的盒子。 *)
module Counted (X : sig type t val name : string end) = struct
  let made = ref 0
  let make (x : X.t) = incr made; x
  let report () = X.name ^ "s made: " ^ string_of_int !made
end

module Ints = Counted (struct type t = int let name = "int" end)
module Names = Counted (struct type t = string let name = "name" end)

let () =
  let ages =
    List.fold_left
      (fun m (k, v) -> StringMap.add k v m)
      StringMap.empty
      [ ("ada", 36); ("alan", 41); ("grace", 85); ("edsger", 72) ]
  in
  (* bindings 按键有序，插入顺序不影响。 *)
  StringMap.iter
    (fun name age -> print_endline ("  " ^ name ^ " is " ^ string_of_int age))
    ages;
  print_endline ("grace: " ^ string_of_int (StringMap.find "grace" ages));
  print_endline
    ("linus: "
    ^ (match StringMap.find_opt "linus" ages with
       | Some n -> string_of_int n
       | None -> "not in the map"));
  let older = StringMap.filter (fun _ age -> age > 50) ages in
  print_endline ("over 50: " ^ string_of_int (StringMap.cardinal older));

  let a = IntSet.of_list [ 5; 1; 9; 3; 1; 5 ] in
  let b = IntSet.of_list [ 3; 4; 5; 6 ] in
  let show s =
    String.concat " " (List.map string_of_int (IntSet.elements s))
  in
  print_endline ("set a: " ^ show a);
  print_endline ("union: " ^ show (IntSet.union a b));
  print_endline ("both:  " ^ show (IntSet.inter a b));
  print_endline ("only a: " ^ show (IntSet.diff a b));

  ignore (Ints.make 1); ignore (Ints.make 2); ignore (Names.make "x");
  print_endline (Ints.report ());
  print_endline (Names.report ())
