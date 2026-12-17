let pi n = print_int n; print_newline ()

let () =
  let q = Queue.create () in
  pi (if Queue.is_empty q then 1 else 0);
  Queue.add 1 q; Queue.push 2 q; Queue.add 3 q;
  pi (Queue.length q);
  pi (Queue.peek q);
  pi (Queue.take q);
  pi (Queue.pop q);
  pi (Queue.fold ( + ) 0 q);
  Queue.iter (fun x -> print_int x) q; print_newline ();
  let q2 = Queue.copy q in
  Queue.clear q;
  pi (Queue.length q);
  pi (Queue.length q2);
  Queue.transfer q2 q;
  pi (Queue.take q);
  (try ignore (Queue.take q) with Queue.Empty -> print_endline "qempty");
  pi (Queue.peek_opt q |> Option.value ~default:(-1));
  pi (Queue.take_opt q |> Option.value ~default:(-1));
  Queue.add_seq q (Seq.take 3 (Seq.ints 10));
  pi (Queue.fold ( + ) 0 q);
  pi (Queue.to_seq q |> Seq.fold_left ( + ) 0);
  let q3 = Queue.of_seq (Seq.take 2 (Seq.ints 5)) in
  pi (Queue.length q3);
  let s = Stack.create () in
  pi (if Stack.is_empty s then 1 else 0);
  Stack.push 1 s; Stack.push 2 s; Stack.push 3 s;
  pi (Stack.length s);
  pi (Stack.top s);
  pi (Stack.pop s);
  pi (Stack.fold ( + ) 0 s);
  Stack.iter (fun x -> print_int x) s; print_newline ();
  let s2 = Stack.copy s in
  Stack.clear s;
  pi (Stack.length s);
  pi (Stack.length s2);
  (try ignore (Stack.pop s) with Stack.Empty -> print_endline "sempty");
  pi (Stack.top_opt s |> Option.value ~default:(-1));
  pi (Stack.pop_opt s |> Option.value ~default:(-1));
  Stack.add_seq s (Seq.take 3 (Seq.ints 1));
  pi (Stack.fold ( + ) 0 s);
  pi (Stack.to_seq s |> Seq.fold_left ( + ) 0);
  let s3 = Stack.of_seq (Seq.take 2 (Seq.ints 5)) in
  pi (Stack.length s3);
  pi (Stack.pop s3)
