let () =
  print_string "before";
  Printexc.catch (fun () -> failwith "caught by catch") ()
