let () = ignore (Fun.protect ~finally:(fun () -> failwith "fin") (fun () -> 1))
