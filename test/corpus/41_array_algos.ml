let () =
  (* sieve *)
  let n = 100 in
  let prime = Array.make (n + 1) true in
  prime.(0) <- false; prime.(1) <- false;
  for i = 2 to n do
    if prime.(i) then begin
      let j = ref (i * i) in
      while !j <= n do prime.(!j) <- false; j := !j + i done
    end
  done;
  let count = ref 0 and last = ref 0 in
  for i = 2 to n do if prime.(i) then (incr count; last := i) done;
  print_int (!count * 1000 + !last); print_newline ();
  (* insertion sort in place, duplicates included *)
  let a = [|5;2;9;2;7;1;8;3;3;6;0;4|] in
  for i = 1 to Array.length a - 1 do
    let x = a.(i) and j = ref (i - 1) in
    while !j >= 0 && a.(!j) > x do a.(!j + 1) <- a.(!j); decr j done;
    a.(!j + 1) <- x
  done;
  for i = 0 to Array.length a - 1 do print_int a.(i) done; print_newline ();
  (* matrix multiply *)
  let m = [|[|1;2|]; [|3;4|]|] and k = [|[|5;6|]; [|7;8|]|] in
  let r = Array.make_matrix 2 2 0 in
  for i = 0 to 1 do for j = 0 to 1 do
    for t = 0 to 1 do r.(i).(j) <- r.(i).(j) + m.(i).(t) * k.(t).(j) done
  done done;
  print_int (r.(0).(0) * 1000000 + r.(0).(1) * 10000 + r.(1).(0) * 100 + r.(1).(1));
  print_newline ();
  (* a big one, and dynamic growth through append *)
  let big = Array.init 100000 (fun i -> i mod 7) in
  let s = ref 0 in
  for i = 0 to Array.length big - 1 do s := !s + big.(i) done;
  print_int !s; print_newline ();
  let v = ref [||] in
  for i = 1 to 50 do v := Array.append !v [|i|] done;
  print_int (Array.length !v + (!v).(49)); print_newline ()
