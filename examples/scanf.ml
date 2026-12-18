(* Scanf 解析日志：格式串就是解析器，类型检查器在编译时就知道
   每个 %d、%f、%[^]] 会交出什么类型，所以接收函数的参数对不上
   是编译错误，不是运行时惊喜。官方的 scanf.ml 原样编进来，
   底下只有三个定宽整数解析原语是我们的；浮点走 Printf 那节的
   精确解析，12.5 这种数和原版落在同一个 double 上。

   坏行不让程序倒下：Scan_failure 带字符编号说明哪儿对不上，
   End_of_file 是另一回事——输入就是没了。这个区别正是 Scanf
   最容易被写错的地方，官方源码里它本来就分得清清楚楚。 *)

type entry = {
  time : string;
  level : string;
  worker : int;
  ms : float;
}

let parse line =
  try
    Ok
      (Scanf.sscanf line "%d-%d-%d %d:%d:%d [%[^]]] worker=%d took %fms"
         (fun y mo d h mi s level worker ms ->
           { time = Printf.sprintf "%04d-%02d-%02d %02d:%02d:%02d" y mo d h mi s;
             level; worker; ms }))
  with
  | Scanf.Scan_failure m -> Error m
  | End_of_file -> Error "line ended early"

let () =
  Out_channel.with_open_text "server.log" (fun oc ->
      Out_channel.output_string oc
        "2026-12-18 09:13:01 [INFO] worker=3 took 12.5ms\n\
         2026-12-18 09:13:02 [WARN] worker=1 took 340.25ms\n\
         this line is not a log entry\n\
         2026-12-18 09:13:05 [INFO] worker=3 took 9.75ms\n\
         2026-12-18 09:13:07 [ERROR] worker=2 took 1200ms\n\
         2026-12-18 09:13\n");
  let lines =
    In_channel.with_open_text "server.log" In_channel.input_all
    |> String.split_on_char '\n'
    |> List.filter (fun l -> l <> "")
  in
  let parsed = List.map parse lines in
  let entries = List.filter_map Result.to_option parsed in
  Printf.printf "%-20s %-6s %6s %10s\n" "time" "level" "worker" "ms";
  entries
  |> List.iter (fun e ->
         Printf.printf "%-20s %-6s %6d %10.2f\n" e.time e.level e.worker e.ms);
  (* 按 worker 汇总：Hashtbl 数次数和总耗时，最后排序再印，
     输出才不依赖哈希顺序。 *)
  let totals = Hashtbl.create 8 in
  entries
  |> List.iter (fun e ->
         let n, ms =
           Option.value (Hashtbl.find_opt totals e.worker) ~default:(0, 0.)
         in
         Hashtbl.replace totals e.worker (n + 1, ms +. e.ms));
  Hashtbl.fold (fun w v acc -> (w, v) :: acc) totals []
  |> List.sort compare
  |> List.iter (fun (w, (n, ms)) ->
         Printf.printf "worker %d: %d jobs, %.2fms total, %.2fms each\n" w n ms
           (ms /. float_of_int n));
  parsed
  |> List.iteri (fun i -> function
       | Ok _ -> ()
       | Error m -> Printf.printf "skipped line %d: %s\n" (i + 1) m);

  (* 扫描缓冲是另一半：同一个缓冲区上连续扫，前一次多看的那个
     字符还留在缓冲区里，计数器也接着数。%r 让自己的解析函数
     嵌进格式串，这里读一个带单位的数。 *)
  let ib = Scanf.Scanning.from_string "limit=0x1000 window=30s retries=3" in
  let read_seconds ib =
    Scanf.bscanf ib "%ds" (fun n -> n * 1000)
  in
  let limit = Scanf.bscanf ib "limit=%i " (fun n -> n) in
  let window = Scanf.bscanf ib "window=%r " read_seconds (fun ms -> ms) in
  let retries, chars =
    Scanf.bscanf ib "retries=%d%n" (fun n c -> (n, c))
  in
  Printf.printf "config: limit %d bytes, window %dms, %d retries (%d chars)\n"
    limit window retries chars;

  (* 格式串也能从输入里读。format_from_string 拿一个样本格式
     当类型，读进来的格式对不上就响亮报错，不会扫出垃圾。 *)
  let fmt = Scanf.format_from_string "%05d/%s" "%d/%s" in
  Printf.printf "read-back format %s gives %s\n" (string_of_format fmt)
    (Scanf.sscanf "00042/answer" fmt (fun n s -> Printf.sprintf "%d %s" n s))
