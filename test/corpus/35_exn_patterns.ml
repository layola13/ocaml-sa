let p n = print_int n; print_newline ()
let b v = p (if v then 1 else 0)
exception E of int
exception F of string
exception G
exception H of int
let () =
  (* Guards: a failed guard moves to the next case, and a guard that
     raises goes to the outer handler, not the next case. *)
  p (try raise (E 5) with E n when n > 10 -> 1 | E n -> n);
  p (try (try raise (E 5) with E _ when (raise G) -> 1 | E _ -> 2)
       with G -> 3);
  (* Or-patterns with bindings, and falling off the handler
     re-raises the original value. *)
  p (try raise (H 6) with E n | H n -> n | _ -> 0);
  p (try (try raise (F "abcd") with E n -> n) with F s -> String.length s);
  (* Re-raise by hand, identity intact. *)
  let e = E 12 in
  b (try (try raise e with x -> raise x) with x -> x == e);
  (* match with exception cases, including the or form that joins a
     value and an exception in one case. *)
  let f g = match g () with exception E n -> n + 100 | n -> n in
  p (f (fun () -> 3));
  p (f (fun () -> raise (E 4)));
  let h g = match g () with exception E n | n -> n in
  p (h (fun () -> 5));
  p (h (fun () -> raise (E 6)));
  p (try (match (fun () -> raise G) () with n -> n | exception E n -> n)
       with G -> 77);
  (* A local exception is fresh at every evaluation: two makers must
     not catch each other, structurally either. *)
  let make () =
    let exception L of int in
    ((fun () -> raise (L 7)), (fun e -> match e with L n -> n | _ -> -1))
  in
  let r1, c1 = make () in
  let r2, c2 = make () in
  let e1 = try r1 () with e -> e in
  let e2 = try r2 () with e -> e in
  p (c1 e1); p (c2 e1); p (c2 e2);
  b (e1 = e2);
  (* The finally shape, written by hand the way Fun.protect does it:
     cleanup runs on both paths and the exception keeps travelling.
     Fun.protect itself takes a labelled argument, so it waits for
     labelled parameters and refuses by name until then. *)
  let log = ref [] in
  let protect f =
    match f () with
    | v -> log := 1 :: !log; v
    | exception e -> log := 2 :: !log; raise e
  in
  p (protect (fun () -> 10));
  p (try protect (fun () -> raise (E 20)) with E n -> n);
  p (match !log with a :: b :: _ -> (a * 10) + b | _ -> 0)
