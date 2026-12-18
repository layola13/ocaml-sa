let () =
  let s = ref 0 in
  for i = 1 to 100000 do s := !s + i done;
  let rec f n a = if n = 0 then a else f (n-1) (a+1) in
  Printf.printf "plain %d %d %s\n" !s (f 100000 0) (String.concat "," (List.map string_of_int [1;2;3]))
