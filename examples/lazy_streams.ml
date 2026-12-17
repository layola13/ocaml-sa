(* lazy：只在真要的时候算，算完记住。
   无穷流是它的招牌用法，Seq 也是建在同一件事上。 *)

type 'a stream = Cons of 'a * 'a stream Lazy.t

let rec from n = Cons (n, lazy (from (n + 1)))

let rec take n (Cons (x, rest)) =
  if n = 0 then [] else x :: take (n - 1) (Lazy.force rest)

let rec filter p (Cons (x, rest)) =
  if p x then Cons (x, lazy (filter p (Lazy.force rest)))
  else filter p (Lazy.force rest)

let () =
  let naturals = from 1 in
  print_endline
    ("first ten: "
    ^ String.concat " " (List.map string_of_int (take 10 naturals)));
  let odds = filter (fun n -> n mod 2 = 1) naturals in
  print_endline
    ("odd ones:  "
    ^ String.concat " " (List.map string_of_int (take 8 odds)));

  (* 计数器证明它只算了一次。 *)
  let runs = ref 0 in
  let expensive =
    lazy (incr runs; List.fold_left ( + ) 0 (List.init 1000 (fun i -> i)))
  in
  print_endline ("before forcing, runs = " ^ string_of_int !runs);
  let a = Lazy.force expensive in
  let b = Lazy.force expensive in
  print_endline
    ("forced twice: " ^ string_of_int a ^ " and " ^ string_of_int b
    ^ ", runs = " ^ string_of_int !runs);

  (* Seq 是标准库版的同一想法，管道写起来顺手。 *)
  let first_squares =
    Seq.ints 1 |> Seq.map (fun n -> n * n) |> Seq.take 6 |> List.of_seq
  in
  print_endline
    ("Seq squares: "
    ^ String.concat " " (List.map string_of_int first_squares))
