let () = print_endline "geom init"
let area ~w ?(h = 1) () = w * h
let scale ~factor ~x = factor * x
let counter ?(start = 0) () =
  let n = ref start in
  fun ~step () -> n := !n + step; !n
