(* This case used to be Scanf.scanf. Scanf is vendored now, so the
   refusal it locks moved to a module that still is not: a Stdlib
   name with no vendored unit and no primitive row refuses by name
   rather than compiling to something plausible. *)
let () = print_float (Complex.norm { Complex.re = 3.; im = 4. })
