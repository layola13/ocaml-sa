(* 平面几何，接口只露出外面该知道的。 *)

type point = { x : float; y : float }

val origin : point
val make : float -> float -> point
val distance : point -> point -> float
val midpoint : point -> point -> point
val show : point -> string
