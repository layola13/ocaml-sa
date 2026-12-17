(* 用户原样贴来的 Printf 管道版 hello。它当场撞出两个缺口——
   右手是函数字面量的 |>，还有 Printf 本身——现在两个都通了，
   这一行没改一个字。hello.ml 留着 print_endline 版作对照。 *)

let () = print_endline "Hello, world!"; [ "OCaml"; "SA"; "x86-64" ] |> List.fold_left (fun (n, t) s -> Printf.printf "  hello, %s!\n" s; (n + 1, t + String.length s)) (0, 0) |> fun (n, t) -> Printf.printf "greeted %d names, %d characters in all\n" n t
