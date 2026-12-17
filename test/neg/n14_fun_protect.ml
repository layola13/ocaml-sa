let () = ignore (Fun.protect ~finally:(fun () -> ()) (fun () -> 1))
