let runs = ref 0
let table = lazy (incr runs; [3; 1; 4; 1; 5])
let answer = lazy (incr runs; 40 + 2)
let scale = Lazy.from_val 1.5
let rec loop = lazy (Lazy.force loop + 1)
