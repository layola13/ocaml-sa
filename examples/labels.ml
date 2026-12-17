(* 标签参数和可选参数。
   标签让调用处自己说明每个数是什么，顺序随便写；
   可选参数带默认值，默认值在调用时才算。 *)

let rectangle ~width ~height = width * height

let greet ?(greeting = "hello") ?(punct = "!") name =
  greeting ^ ", " ^ name ^ punct

let window ?(start = 0) ?(step = 1) n =
  List.init n (fun i -> start + i * step)

let () =
  print_endline ("area: " ^ string_of_int (rectangle ~width:6 ~height:7));
  print_endline ("same, written backwards: "
                 ^ string_of_int (rectangle ~height:7 ~width:6));
  print_endline (greet "world");
  print_endline (greet ~greeting:"good morning" "world");
  print_endline (greet ~punct:"." ~greeting:"hi" "there");

  (* 部分应用留下的洞还能继续填，标签不会丢。 *)
  let wide = rectangle ~width:100 in
  print_endline ("100 wide, 3 tall: " ^ string_of_int (wide ~height:3));

  let show l = String.concat " " (List.map string_of_int l) in
  print_endline ("window 5: " ^ show (window 5));
  print_endline ("from 10 by 3: " ^ show (window ~start:10 ~step:3 5));

  (* String.concat 这类标准库函数也一样，标签在签名里。 *)
  print_endline
    ("defaulted: "
    ^ string_of_int (Option.value ~default:(-1) (List.find_opt (fun n -> n > 9) [1; 2])))
