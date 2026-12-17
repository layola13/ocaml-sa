type point = { x : float; y : float }

let origin = { x = 0.; y = 0. }
let make x y = { x; y }

let distance a b =
  let dx = a.x -. b.x and dy = a.y -. b.y in
  sqrt (dx *. dx +. dy *. dy)

let midpoint a b = { x = (a.x +. b.x) /. 2.; y = (a.y +. b.y) /. 2. }

let show p = "(" ^ string_of_float p.x ^ ", " ^ string_of_float p.y ^ ")"
