let pf x = print_endline (string_of_float x)
let pb b = print_endline (if b then "true" else "false")
let pi n = print_int n; print_newline ()
type point = { x : float; y : float }
type mut = { mutable a : float; b : float }
type mixed = { m : float; n : int }
let () =
 let a = [|1.5; 2.5; 3.5|] in
 pf a.(0); a.(1) <- 9.5; pf a.(1); pi (Array.length a);
 (* polymorphic code meeting a float array at runtime *)
 let get x i = x.(i) in pf (get a 2); pi (get [|10; 20|] 1);
 let set x i v = x.(i) <- v in set a 0 7.5; pf a.(0);
 let mk n x = Array.make n x in
 let b = mk 3 1.25 in b.(2) <- 5.; pf b.(0); pf b.(2);
 let lit x = [|x; x|] in let c = lit 2.5 in c.(1) <- 3.5; pf c.(0); pf c.(1);
 let d = Array.init 4 (fun i -> float_of_int i *. 1.5) in pf d.(3);
 let e = Array.append [|1.|] [|2.; 3.|] in pi (Array.length e); pf e.(2);
 let e2 = Array.append [||] [|4.|] in pf e2.(0);
 let f = Array.concat [[|1.|]; [||]; [|2.; 3.|]] in pf f.(2);
 let g = Array.sub [|1.; 2.; 3.|] 1 2 in pf g.(0); pf g.(1);
 let h = Array.copy a in h.(0) <- 0.; pf a.(0); pf h.(0);
 Array.fill h 1 2 8.5; pf h.(1); pf h.(2);
 let i2 = Array.create_float 3 in i2.(0) <- 0.5; i2.(1) <- 1.; pf i2.(0); pf i2.(1);
 pb (Array.create_float 0 == [||]); pb (Array.make 0 1.5 == [||]);
 let m = Array.make_matrix 2 3 1.5 in m.(1).(2) <- 9.; pf m.(0).(0); pf m.(1).(2);
 Array.blit [|5.; 6.|] 0 h 0 2; pf h.(0); pf h.(1);
 print_endline (match a with [|x; y; z|] -> string_of_float (x +. y +. z) | _ -> "no");
 let pat x = match x with [|v|] -> v | _ -> 0. in pf (pat [|4.5|]);
 pb ([|nan|] = [|nan|]); pi (compare [|nan|] [|1.|]); pi (compare [|-0.|] [|0.|]);
 pb ([1.; nan] < [1.; 2.]); pi (compare [1.; nan] [1.; 2.]);
 let aa = [|nan|] in pb (aa = aa); pi (compare aa aa);
 (try ignore (Array.create_float (-1))
  with Invalid_argument s -> print_endline s);
 (try ignore a.(3) with Invalid_argument s -> print_endline s);
 (* records *)
 let p = { x = 1.5; y = 2.5 } in pf p.x; pf p.y;
 let p2 = { p with y = 9. } in pf p2.x; pf p2.y; pf p.y;
 print_endline (match p with { x; y } -> string_of_float (x +. y));
 let mu = { a = 1.; b = 2. } in mu.a <- 5.; pf mu.a; pf mu.b;
 let mx = { m = 1.5; n = 3 } in pf mx.m; pi mx.n;
 pi (compare { x = 1.; y = nan } { x = 1.; y = 2. });
 pb ({ x = nan; y = 1. } = { x = nan; y = 1. });
 let refs = [|ref 1.; ref 2.|] in refs.(0) := 3.; pf !(refs.(0))
