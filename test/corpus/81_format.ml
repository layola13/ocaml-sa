(* Format: boxes that really break, tabulation, geometry, the
   pp_print family, and stag extensions. The box layout comes from
   the official format.ml, so the interesting question is whether
   our closures, queues and stacks carry it faithfully. *)

let in_buffer ?(margin = 40) f =
  let b = Buffer.create 128 in
  let fmt = Format.formatter_of_buffer b in
  Format.pp_set_margin fmt margin;
  f fmt;
  Format.pp_print_flush fmt ();
  Buffer.contents b

let () =
  (* hv boxes at several margins: the same material fits, then
     breaks everywhere, then breaks only where it must. *)
  List.iter
    (fun margin ->
      print_endline ("-- margin " ^ string_of_int margin);
      print_string
        (in_buffer ~margin (fun fmt ->
             Format.fprintf fmt
               "@[<hv 2>let result =@ first_argument@ second_argument@ \
                third_argument@]@.")))
    [ 80; 40; 24; 12 ];
  print_string
    (in_buffer ~margin:30 (fun fmt ->
         Format.fprintf fmt
           "@[<hov 2>hov packs@ as many@ words on@ a line@ as it@ can@]@."));
  print_string
    (in_buffer (fun fmt ->
         Format.fprintf fmt "@[<v 2>vertical@ always@ breaks@]@."));
  print_string
    (in_buffer ~margin:10 (fun fmt ->
         Format.fprintf fmt "@[<h>horizontal never breaks at all@]@."))

let () =
  (* Nested boxes with indentation, the shape a compiler's own
     pretty-printer makes. *)
  let rec pp_expr fmt = function
    | `Num n -> Format.fprintf fmt "%d" n
    | `Add (a, b) ->
        Format.fprintf fmt "@[<hv 2>(%a +@ %a)@]" pp_expr a pp_expr b
    | `Call (f, args) ->
        Format.fprintf fmt "@[<hv 2>%s(%a)@]" f
          (Format.pp_print_list
             ~pp_sep:(fun fmt () -> Format.fprintf fmt ",@ ") pp_expr)
          args
  in
  let e =
    `Call ("compute",
           [ `Add (`Num 1000, `Num 2000); `Call ("inner", [ `Num 3; `Num 4 ]);
             `Num 5 ])
  in
  List.iter
    (fun margin ->
      print_endline ("-- expr at " ^ string_of_int margin);
      print_string
        (in_buffer ~margin (fun fmt -> Format.fprintf fmt "%a@." pp_expr e)))
    [ 80; 30; 18 ]

let () =
  (* Tabulation: set_tab records columns, print_tab goes to them. *)
  print_string
    (in_buffer (fun fmt ->
         Format.pp_open_tbox fmt ();
         List.iter
           (fun (a, b, c) ->
             Format.pp_set_tab fmt ();
             Format.pp_print_string fmt a;
             Format.pp_print_tab fmt ();
             Format.pp_print_string fmt b;
             Format.pp_print_tab fmt ();
             Format.pp_print_int fmt c;
             Format.pp_print_tbreak fmt 0 0)
           [ ("name", "kind", 0); ("ada", "person", 36);
             ("x86-64", "target", 64) ];
         Format.pp_close_tbox fmt ();
         Format.pp_print_newline fmt ()));
  (* Ellipsis past max_boxes. *)
  print_string
    (in_buffer (fun fmt ->
         Format.pp_set_max_boxes fmt 2;
         Format.pp_set_ellipsis_text fmt "...";
         Format.fprintf fmt "@[<hv>a @[<hv>b @[<hv>c @[<hv>d@]@]@]@]@.";
         Format.pp_set_max_boxes fmt 0))

type Format.stag += Bold | Color of int | RGB of { r : int; g : int; b : int }

let () =
  print_string
    (in_buffer (fun fmt ->
         Format.pp_set_mark_tags fmt true;
         Format.pp_set_formatter_stag_functions fmt
           { Format.mark_open_stag =
               (function
                | Bold -> "<b>"
                | Color n -> "<c" ^ string_of_int n ^ ">"
                | RGB { r; g; b } ->
                    "<rgb " ^ string_of_int r ^ "," ^ string_of_int g ^ ","
                    ^ string_of_int b ^ ">"
                | Format.String_tag s -> "<" ^ s ^ ">"
                | _ -> "<?>");
             mark_close_stag =
               (function
                | Bold -> "</b>"
                | Color _ -> "</c>"
                | RGB _ -> "</rgb>"
                | Format.String_tag s -> "</" ^ s ^ ">"
                | _ -> "</?>");
             print_open_stag = ignore;
             print_close_stag = ignore };
         Format.fprintf fmt "@{<i>italic@} ";
         Format.pp_open_stag fmt Bold;
         Format.pp_print_string fmt "bold";
         Format.pp_close_stag fmt ();
         Format.pp_open_stag fmt (Color 3);
         Format.pp_print_string fmt "c";
         Format.pp_close_stag fmt ();
         Format.pp_open_stag fmt (RGB { r = 1; g = 2; b = 3 });
         Format.pp_print_string fmt "r";
         Format.pp_close_stag fmt ();
         Format.pp_print_newline fmt ()))

let () =
  (* The pp_print family and geometry readings. *)
  print_endline
    (in_buffer (fun fmt ->
         Format.pp_print_list
           ~pp_sep:(fun fmt () -> Format.pp_print_string fmt "; ")
           Format.pp_print_int fmt [ 1; 2; 3 ];
         Format.pp_print_string fmt " | ";
         Format.pp_print_option Format.pp_print_int fmt (Some 4);
         Format.pp_print_option Format.pp_print_int fmt None;
         Format.pp_print_string fmt " | ";
         Format.pp_print_result ~ok:Format.pp_print_int
           ~error:Format.pp_print_string fmt (Error "bad")));
  print_endline (Format.asprintf "%a" Format.pp_print_text "text  with   spaces");
  let fmt = Format.formatter_of_buffer (Buffer.create 16) in
  Format.pp_set_geometry fmt ~max_indent:10 ~margin:50;
  let g = Format.pp_get_geometry fmt () in
  print_endline
    ("geometry " ^ string_of_int g.Format.max_indent ^ "/"
    ^ string_of_int g.Format.margin);
  print_endline
    (try
       Format.pp_set_geometry fmt ~max_indent:60 ~margin:50;
       "accepted"
     with Invalid_argument m -> "refused: " ^ m);
  Format.pp_safe_set_geometry fmt ~max_indent:60 ~margin:50;
  let g = Format.pp_get_geometry fmt () in
  print_endline
    ("safe geometry " ^ string_of_int g.Format.max_indent ^ "/"
    ^ string_of_int g.Format.margin);
  print_endline (Format.asprintf "@[<hv>%d@ %f@ %s@]" 1 1.5 "x");
  print_endline (Format.sprintf "sprintf %d" 6);
  let d = Format.dprintf "dprintf %d@." 7 in
  d Format.std_formatter
