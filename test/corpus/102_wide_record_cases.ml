(* A wide record updated inside match cases. Kept fields are not
   expressions, but each one still costs a load, a store and shadow
   mirrors, so a handful of updates used to grow one generated
   function past sci's 2000-instruction warning while the line
   budget saw only the overrides (ococ Tui_app, 2011 instructions
   on 0.1.24). fn_size.py reads this file's .sa with the rest of
   the gate, so the shape stays split or the suite goes red. *)
type state = { f0 : int; f1 : int; f2 : int; f3 : int; f4 : int; f5 : int; f6 : int; f7 : int; f8 : int; f9 : int; f10 : int; f11 : int; f12 : int; f13 : int; f14 : int; f15 : int; f16 : int; f17 : int; f18 : int; f19 : int; f20 : int; f21 : int; f22 : int; f23 : int; f24 : int; f25 : int; f26 : int; f27 : int; f28 : int; f29 : int; f30 : int; f31 : int; f32 : int; f33 : int; f34 : int; f35 : int; f36 : int; f37 : int; f38 : int; f39 : int; f40 : int; f41 : int; f42 : int; f43 : int; f44 : int; f45 : int; f46 : int; f47 : int; f48 : int; f49 : int; f50 : int; f51 : int; f52 : int; f53 : int; f54 : int; f55 : int; f56 : int; f57 : int; f58 : int; f59 : int; f60 : int; f61 : int; f62 : int; f63 : int; f64 : int; f65 : int; f66 : int; f67 : int; f68 : int; f69 : int; f70 : int; f71 : int; f72 : int; f73 : int; f74 : int; f75 : int; f76 : int; f77 : int; f78 : int; f79 : int; f80 : int; f81 : int; f82 : int; f83 : int; f84 : int; f85 : int; f86 : int; f87 : int; f88 : int; f89 : int; f90 : int; f91 : int; f92 : int; f93 : int; f94 : int; f95 : int; f96 : int; f97 : int; f98 : int; f99 : int; f100 : int; f101 : int; f102 : int; f103 : int; f104 : int; f105 : int; f106 : int; f107 : int; f108 : int; f109 : int; f110 : int; f111 : int; f112 : int; f113 : int; f114 : int; f115 : int; f116 : int; f117 : int; f118 : int; f119 : int }

let init = { f0 = 0; f1 = 1; f2 = 2; f3 = 3; f4 = 4; f5 = 5; f6 = 6; f7 = 7; f8 = 8; f9 = 9; f10 = 10; f11 = 11; f12 = 12; f13 = 13; f14 = 14; f15 = 15; f16 = 16; f17 = 17; f18 = 18; f19 = 19; f20 = 20; f21 = 21; f22 = 22; f23 = 23; f24 = 24; f25 = 25; f26 = 26; f27 = 27; f28 = 28; f29 = 29; f30 = 30; f31 = 31; f32 = 32; f33 = 33; f34 = 34; f35 = 35; f36 = 36; f37 = 37; f38 = 38; f39 = 39; f40 = 40; f41 = 41; f42 = 42; f43 = 43; f44 = 44; f45 = 45; f46 = 46; f47 = 47; f48 = 48; f49 = 49; f50 = 50; f51 = 51; f52 = 52; f53 = 53; f54 = 54; f55 = 55; f56 = 56; f57 = 57; f58 = 58; f59 = 59; f60 = 60; f61 = 61; f62 = 62; f63 = 63; f64 = 64; f65 = 65; f66 = 66; f67 = 67; f68 = 68; f69 = 69; f70 = 70; f71 = 71; f72 = 72; f73 = 73; f74 = 74; f75 = 75; f76 = 76; f77 = 77; f78 = 78; f79 = 79; f80 = 80; f81 = 81; f82 = 82; f83 = 83; f84 = 84; f85 = 85; f86 = 86; f87 = 87; f88 = 88; f89 = 89; f90 = 90; f91 = 91; f92 = 92; f93 = 93; f94 = 94; f95 = 95; f96 = 96; f97 = 97; f98 = 98; f99 = 99; f100 = 100; f101 = 101; f102 = 102; f103 = 103; f104 = 104; f105 = 105; f106 = 106; f107 = 107; f108 = 108; f109 = 109; f110 = 110; f111 = 111; f112 = 112; f113 = 113; f114 = 114; f115 = 115; f116 = 116; f117 = 117; f118 = 118; f119 = 119 }

let step st = function
  | 0 -> { st with f0 = st.f0 + 1; f119 = st.f119 + 0 }
  | 1 -> { st with f1 = st.f1 + 1; f119 = st.f119 + 1 }
  | 2 -> { st with f2 = st.f2 + 1; f119 = st.f119 + 2 }
  | 3 -> { st with f3 = st.f3 + 1; f119 = st.f119 + 3 }
  | 4 -> { st with f4 = st.f4 + 1; f119 = st.f119 + 4 }
  | 5 -> { st with f5 = st.f5 + 1; f119 = st.f119 + 5 }
  | 6 -> { st with f6 = st.f6 + 1; f119 = st.f119 + 6 }
  | 7 -> { st with f7 = st.f7 + 1; f119 = st.f119 + 7 }
  | 8 -> { st with f8 = st.f8 + 1; f119 = st.f119 + 8 }
  | 9 -> { st with f9 = st.f9 + 1; f119 = st.f119 + 9 }
  | _ -> { st with f0 = st.f0 + 100; f119 = st.f119 + 100 }

let () =
  let st = List.fold_left step init [0;1;2;3;4;5;6;7;8;9;42;3;3] in
  Printf.printf "%d %d %d %d %d\n" st.f0 st.f3 st.f9 st.f60 st.f119
