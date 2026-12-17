(* 多文件工程的入口。
   编法：./compile.sh --project examples/project -o /tmp/project
   ocamldep 决定顺序，官方 ocamlc 出 .cmi，所以接口对不上时
   你看到的是官方诊断；ocaml-sa 自己逐个单元类型检查再链成一个 .sa。 *)

let () =
  let points =
    [ Geom.origin; Geom.make 3. 4.; Geom.make 6. 4.; Geom.make 6. 0. ]
  in
  List.iter (fun p -> print_endline ("  point " ^ Geom.show p)) points;
  print_endline ("path length: " ^ string_of_float (Path.length points));
  (match Path.bounds points with
   | Some (lo, hi) ->
       print_endline ("bounds: " ^ Geom.show lo ^ " to " ^ Geom.show hi)
   | None -> print_endline "no points");
  print_endline
    ("midpoint of the first leg: "
    ^ Geom.show (Geom.midpoint Geom.origin (Geom.make 3. 4.)))
