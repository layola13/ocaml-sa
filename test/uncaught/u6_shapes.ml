exception E of int list * bool * char
let () = raise (E ([1; 2; 3], true, 'a'))
