(* 闭包和高阶函数。
   函数是普通值：能捕获环境、能部分应用、能放进列表。
   尾调用是常数栈，所以最后那个百万级循环不会爆栈。 *)

let compose f g x = f (g x)
let twice f x = f (f x)

let counter start =
  let n = ref start in
  fun () -> incr n; !n

let () =
  let add = fun a b -> a + b in
  let add10 = add 10 in                       (* 部分应用 *)
  print_endline ("add10 5 = " ^ string_of_int (add10 5));

  let f = compose (fun x -> x * 2) (fun x -> x + 1) in
  print_endline ("(3 + 1) * 2 = " ^ string_of_int (f 3));
  print_endline ("twice square 2 = " ^ string_of_int (twice (fun x -> x * x) 2));

  (* 每个 counter 捕获自己的 ref，互不干扰。 *)
  let a = counter 0 and b = counter 100 in
  print_endline
    ("counters: "
    ^ String.concat " " (List.map string_of_int [ a (); a (); b (); a (); b () ]));

  let pipeline =
    List.init 20 (fun i -> i + 1)
    |> List.filter (fun n -> n mod 2 = 0)
    |> List.map (fun n -> n * n)
    |> List.fold_left ( + ) 0
  in
  print_endline ("sum of even squares to 20: " ^ string_of_int pipeline);

  let apply_all fs x = List.map (fun f -> f x) fs in
  print_endline
    ("one input, three functions: "
    ^ String.concat " "
        (List.map string_of_int
           (apply_all [ (fun x -> x + 1); (fun x -> x * x); abs ] (-4))));

  let rec loop n acc = if n = 0 then acc else loop (n - 1) (acc + 1) in
  print_endline ("two million tail calls: " ^ string_of_int (loop 2000000 0))
