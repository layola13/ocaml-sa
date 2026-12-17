exception E of int Lazy.t * string
let () =
  let x = lazy (1 + 1) in
  raise (E (x, "still a suspension"))
