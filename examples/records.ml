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

  (* Printf 的宽度把表对齐：%-9s 左对齐名字，%4d 右对齐数字。 *)
  List.iter
    (fun ({ name; price; stock; tags } as item) ->
      Printf.printf "%-9s %4d in stock at %5dc, worth %7dc [%s]\n" name stock
        price (value item) (String.concat ", " tags))
    inventory;

  let total = List.fold_left (fun acc i -> acc + value i) 0 inventory in
  Printf.printf "total value: %dc (%.2f in dollars)\n" total (float_of_int total /. 100.);

  (* with 造一份改过的副本，打折价算出来，标价还在。 *)
  let mug = List.nth inventory 2 in
  let sale = { mug with price = mug.price * 3 / 4 } in
  let pair = (mug.name, mug.price - sale.price) in
  let name, saved = pair in
  Printf.printf "sale on %s saves %dc\n" name saved
