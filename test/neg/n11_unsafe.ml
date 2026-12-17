let () = Gc.finalise (fun _ -> ()) (ref 1)
