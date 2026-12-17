(* Format：盒子排版，编译器打印自己的树时用的就是它。
   同一份材料在宽处一行放下，窄处在断点整齐地折，缩进跟着盒子
   走。官方 format.ml 原样编进来，所以断行决定和原版一样。 *)

type expr =
  | Num of int
  | Add of expr * expr
  | Call of string * expr list

let rec pp fmt = function
  | Num n -> Format.fprintf fmt "%d" n
  | Add (a, b) -> Format.fprintf fmt "@[<hv 2>(%a +@ %a)@]" pp a pp b
  | Call (f, args) ->
      Format.fprintf fmt "@[<hv 2>%s(%a)@]" f
        (Format.pp_print_list
           ~pp_sep:(fun fmt () -> Format.fprintf fmt ",@ ") pp)
        args

let () =
  let e =
    Call
      ("compute",
       [ Add (Num 1000, Num 2000); Call ("inner", [ Num 3; Num 4 ]); Num 5 ])
  in
  List.iter
    (fun margin ->
      Printf.printf "-- at margin %d\n" margin;
      let b = Buffer.create 128 in
      let fmt = Format.formatter_of_buffer b in
      Format.pp_set_margin fmt margin;
      Format.fprintf fmt "%a@." pp e;
      print_string (Buffer.contents b))
    [ 80; 30; 18 ];

  (* hov 盒子尽量往一行里装，v 盒子每处都断。 *)
  let b = Buffer.create 128 in
  let fmt = Format.formatter_of_buffer b in
  Format.pp_set_margin fmt 30;
  Format.fprintf fmt
    "@[<hov 2>hov packs@ as many@ words on@ a line@ as it@ can@]@.";
  Format.fprintf fmt "@[<v 2>vertical@ always@ breaks@]@.";
  print_string (Buffer.contents b);

  (* 语义标签能自己扩：type Format.stag += ...，然后给 formatter
     一套标记函数，@{<b>...@} 和自己的构造器走同一条路。 *)
  let b = Buffer.create 128 in
  let fmt = Format.formatter_of_buffer b in
  Format.pp_set_mark_tags fmt true;
  Format.fprintf fmt "@{<b>bold@} and @{<i>italic@}@.";
  print_string (Buffer.contents b)
