(* 元组和记录：小仓库的库存。
   记录字段能带 mutable，更新时 { item with stock = ... } 造新记录，
   原来的不动；元组适合一次性的 (名字, 数量) 这种配对。 *)

type item = {
  name : string;
  price : int;          (* 分，钱别用浮点存 *)
  mutable stock : int;
  tags : string list;
}

let value item = item.price * item.stock

let () =
  let inventory =
    [ { name = "pencil"; price = 50; stock = 120; tags = [ "desk" ] };
      { name = "notebook"; price = 450; stock = 35; tags = [ "desk"; "paper" ] };
      { name = "mug"; price = 1200; stock = 8; tags = [ "kitchen" ] } ]
  in
  (* 卖掉三支铅笔：mutable 字段原地改，列表里那条记录跟着变。 *)
  (match inventory with pencil :: _ -> pencil.stock <- pencil.stock - 3 | [] -> ());

  List.iter
    (fun ({ name; price; stock; tags } as item) ->
      print_endline
        (name ^ ": " ^ string_of_int stock ^ " in stock at "
        ^ string_of_int price ^ "c, worth " ^ string_of_int (value item)
        ^ "c [" ^ String.concat ", " tags ^ "]"))
    inventory;

  let total = List.fold_left (fun acc i -> acc + value i) 0 inventory in
  print_endline ("total value: " ^ string_of_int total ^ "c");

  (* with 造一份改过的副本，打折价算出来，标价还在。 *)
  let mug = List.nth inventory 2 in
  let sale = { mug with price = mug.price * 3 / 4 } in
  let pair = (mug.name, mug.price - sale.price) in
  let name, saved = pair in
  print_endline ("sale on " ^ name ^ " saves " ^ string_of_int saved ^ "c")
