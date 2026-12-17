(* Buffer：拼大字符串的正道。
   反复用 ^ 是平方级的，Buffer 自己倍增扩容，拼完一次取出。
   这里生成一张乘法表，顺便看它长到了多大。 *)

let () =
  let b = Buffer.create 64 in
  Buffer.add_string b "multiplication table\n";
  for i = 1 to 5 do
    for j = 1 to 5 do
      let cell = string_of_int (i * j) in
      Buffer.add_string b (String.make (4 - String.length cell) ' ');
      Buffer.add_string b cell
    done;
    Buffer.add_char b '\n'
  done;
  print_string (Buffer.contents b);
  print_endline ("(" ^ string_of_int (Buffer.length b) ^ " bytes)");

  (* Buffer 也能当输出目标一点点喂，最后整块写到 channel。 *)
  Buffer.clear b;
  List.iter
    (fun n ->
      Buffer.add_string b (string_of_int n);
      Buffer.add_char b ';')
    (List.init 10 (fun i -> i * i));
  Buffer.output_buffer stdout b;
  print_newline ();

  let big = Buffer.create 16 in
  for i = 1 to 10000 do Buffer.add_string big (string_of_int i) done;
  print_endline
    ("1..10000 written out is " ^ string_of_int (Buffer.length big)
    ^ " bytes")
