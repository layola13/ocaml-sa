(* 一行管道的 CLI：读文件、挑行、打印、写回去。

   这一行是用户原样贴来的，AI 写 OCaml 时最常见的形状——
   In_channel.with_open_text 读整块，split_on_char 拆行，
   List.filter 挑含 S 的，concat 拼回，Out_channel 写出。
   它当场撞出一个真缺口：右手是函数字面量的 |> 以前不支持，
   现在通了，语料里锁着求值顺序。程序先自己造 greet.ml，
   所以在哪个目录跑都自包含，跑完当前目录多 greet.ml 和
   found.txt 两个文件。 *)

let () =
  Out_channel.with_open_text "greet.ml" (fun oc ->
      Out_channel.output_string oc
        "let () = print_endline \"Hello, world!\"\n\
         let names = [ \"OCaml\"; \"SA\"; \"x86-64\" ]\n\
         let () = List.iter (fun s -> print_endline s) names\n\
         (* SA is the middle layer *)\n")

let () = "greet.ml" |> (fun f -> In_channel.with_open_text f In_channel.input_all) |> String.split_on_char '\n' |> List.filter (fun l -> String.contains l 'S') |> String.concat "\n" |> (fun s -> print_endline s; s) |> (fun s -> Out_channel.with_open_text "found.txt" (fun oc -> Out_channel.output_string oc s))
