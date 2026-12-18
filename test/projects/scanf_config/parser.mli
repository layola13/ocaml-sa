type config = { host : string; port : int; ratio : float; tags : string list }

val parse : string -> config
val defaults : config
