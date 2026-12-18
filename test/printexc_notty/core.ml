(* notty's pure core, shaped by ococ's actual use: truecolor images,
   Render.to_buffer under both caps, the terminal machine's frame
   diffing, and Unescape over the key, mouse and paste sequences a
   TUI really receives. The Tmachine half matters because it is what
   Term.image writes, and it needs no terminal, so the frame bytes
   compare against stock directly even while Term.create waits on a
   signal exit. *)
open Notty

let hex s =
  let b = Buffer.create (String.length s * 2) in
  String.iter (fun c -> Printf.bprintf b "%02x" (Char.code c)) s;
  Buffer.contents b

let attr =
  A.(empty ++ fg (rgb_888 ~r:200 ~g:120 ~b:40)
     ++ bg (rgb_888 ~r:10 ~g:10 ~b:18) ++ st bold)

let img =
  let title = I.string attr "科莫多 TUI — hello" in
  let body =
    I.vcat
      [ I.string A.empty "plain line";
        I.(string A.(fg red ++ st italic) "red italic"
           <|> char A.empty ' ' 3 1
           <|> string A.(fg (gray 12)) "gray12");
        I.string A.(st underline ++ st reverse) "e\u{301} combining + 宽字符表格";
        I.hcat [ I.string A.empty "a"; I.void 2 1; I.string A.empty "b" ] ]
  in
  I.(title <-> body <-> char (A.bg (A.rgb ~r:1 ~g:2 ~b:3)) '=' 30 1)

let () =
  Printf.printf "size %d x %d\n" (I.width img) (I.height img);
  Printf.printf "empty %d %d equal %b\n" (I.width I.empty)
    (I.height I.empty) (I.equal img img);
  let buf = Buffer.create 4096 in
  Render.to_buffer buf Cap.dumb (0, 0) (34, 7) img;
  Printf.printf "dumb:\n%s[END]\n" (Buffer.contents buf);
  Buffer.clear buf;
  Render.to_buffer buf Cap.ansi (0, 0) (34, 7) img;
  Printf.printf "ansi hex: %s\n" (hex (Buffer.contents buf));
  Buffer.clear buf;
  Render.to_buffer buf Cap.ansi (2, 1) (10, 3) img;
  Printf.printf "ansi crop hex: %s\n" (hex (Buffer.contents buf));
  (* The terminal machine: create, size, image, a small change (the
     diff is the interesting part), cursor, refresh, release. *)
  let tm = Tmachine.create ~mouse:true ~bpaste:true Cap.ansi in
  let dump label =
    Buffer.clear buf;
    Tmachine.output tm buf;
    Printf.printf "tm %s hex: %s\n" label (hex (Buffer.contents buf))
  in
  Tmachine.set_size tm (34, 7);
  dump "create";
  Tmachine.image tm img;
  dump "frame1";
  Tmachine.image tm I.(img </> string A.(fg green) "X" |> hpad 5 0 |> vpad 2 0);
  dump "frame2-diff";
  Tmachine.cursor tm (Some (4, 3));
  dump "cursor";
  Tmachine.cursor tm None;
  dump "nocursor";
  Tmachine.set_size tm (20, 5);
  dump "resize";
  Tmachine.refresh tm;
  dump "refresh";
  Printf.printf "tm size %d %d dead %b release %b\n"
    (fst (Tmachine.size tm)) (snd (Tmachine.size tm))
    (Tmachine.dead tm) (Tmachine.release tm);
  dump "released";
  Printf.printf "dead after %b release again %b\n" (Tmachine.dead tm)
    (Tmachine.release tm);
  Buffer.clear buf;
  Direct.show_cursor buf Cap.ansi true;
  Direct.move_cursor buf Cap.ansi (`To (3, 2));
  Printf.printf "direct hex: %s\n" (hex (Buffer.contents buf))

let show_event = function
  | `Key (k, mods) ->
      let m =
        String.concat "+"
          (List.map
             (function `Meta -> "M" | `Ctrl -> "C" | `Shift -> "S")
             mods)
      in
      let k =
        match k with
        | `ASCII c -> Printf.sprintf "ASCII %C" c
        | `Uchar u -> Printf.sprintf "Uchar %x" (Uchar.to_int u)
        | `Escape -> "Escape"
        | `Enter -> "Enter"
        | `Tab -> "Tab"
        | `Backspace -> "Backspace"
        | `Insert -> "Insert"
        | `Delete -> "Delete"
        | `Home -> "Home"
        | `End -> "End"
        | `Arrow d ->
            "Arrow "
            ^ (match d with
               | `Up -> "up" | `Down -> "down" | `Left -> "left"
               | `Right -> "right")
        | `Page d -> "Page " ^ (match d with `Up -> "up" | `Down -> "down")
        | `Function n -> Printf.sprintf "F%d" n
      in
      Printf.sprintf "Key %s [%s]" k m
  | `Mouse (what, (x, y), mods) ->
      let w =
        match what with
        | `Press `Left -> "Press L"
        | `Press `Middle -> "Press M"
        | `Press `Right -> "Press R"
        | `Press (`Scroll `Up) -> "Scroll up"
        | `Press (`Scroll `Down) -> "Scroll down"
        | `Drag -> "Drag"
        | `Release -> "Release"
      in
      Printf.sprintf "Mouse %s %d %d mods=%d" w x y (List.length mods)
  | `Paste `Start -> "Paste start"
  | `Paste `End -> "Paste end"
  | `End -> "End"
  | `Await -> "Await"

let () =
  let t = Unescape.create () in
  let feed s =
    let b = Bytes.of_string s in
    Unescape.input t b 0 (Bytes.length b)
  in
  let rec drain () =
    match Unescape.next t with
    | `Await -> Printf.printf "  Await pending=%b\n" (Unescape.pending t)
    | e ->
        Printf.printf "  %s\n" (show_event e);
        drain ()
  in
  List.iter
    (fun (label, s) ->
      Printf.printf "input %s:\n" label;
      feed s;
      drain ())
    [ ("plain+chinese", "ab中文c");
      ("ctrl", "\x03\x04\x10\x18\r\n\t\x7f\x08");
      ("arrows", "\x1b[A\x1b[B\x1b[C\x1b[D\x1bOA\x1b[1;5C\x1b[1;2D");
      ("shift-tab+keys", "\x1b[Z\x1b[H\x1b[F\x1b[2~\x1b[3~\x1b[5~\x1b[6~");
      ("function", "\x1bOP\x1bOQ\x1b[15~\x1b[17~\x1b[23~\x1b[24~");
      ("alt", "\x1bx\x1b\x7f");
      ("mouse-sgr", "\x1b[<0;10;5M\x1b[<0;10;5m\x1b[<64;3;4M\x1b[<65;3;4M\x1b[<32;11;6M\x1b[<2;1;1M");
      ("paste", "\x1b[200~hello 中文\x1b[201~");
      ("split-esc-1", "\x1b[");
      ("split-esc-2", "A");
      ("lone-esc-then-a", "\x1b");
      ("cont", "a");
      ("invalid-utf8", "\xff\xfe a\xc3");
      ("combining", "e\xcc\x81") ];
  feed "";
  Printf.printf "after empty feed: %s\n" (show_event (Unescape.next t))
