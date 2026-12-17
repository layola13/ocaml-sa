type wide = [ Tok.t | `Eof ]
val value : wide -> int
val total : Tok.t list -> int
