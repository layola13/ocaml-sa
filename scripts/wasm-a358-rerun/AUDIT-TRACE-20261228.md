# wasm-trace-runner-audit（2026-12-28，muse 103438 派单）

上一节 wasm-rerun-kit-audit 对 trace-version.mjs 只做了 node --check。
本节专审它的失败模式，内存门未达（约 1.3-1.6GB < 3GB）期间只跑
stub，不碰 ococ.wasm 本体、不冒充 trace 已亲跑。

## 查到并已修

1. host hook 缺失静默：mmap/mprotect 不在 host 上时 continue 跳过，
   summary 无痕，python 侧只看到 mmap lens 不符、归因错位。已修：
   missing_hooks 进 summary，classify_trace 明报。
2. BigInt 崩 summary：main 返回 BigInt（或 exitCode/heap_ptr/addr/len
   为 BigInt）时 JSON.stringify 直接抛，summary 整条丢失，python 报
   runner failed 误归因。已修：toNum 归一（超安全整数范围记 null）。
3. mmap/mprotect 抛错不留痕：wrapper 无 try/catch，guest 捕获后
   trace 里查无此笔。已修：error 字段落 [trace] 与 mmap_calls，
   原错误对象照样上抛，classify 明报。
4. grow 抛错不留痕：已修 [grow-failed] 日志加 grow_failures 计数，
   classify 明报。
5. instantiate 抛错无 summary：证据只剩散行，且 classify 拿到
   None byteLength 会在格式化时崩。已修：照样发 summary 带
   instantiate_error，classify 守 None 并明报。
6. writeOut 非字符串：Uint8Array 直接 += 变成逗号数字串，版本串
   搜索假失败。已修：TextDecoder 解码；guestOut 封顶 64KiB 并报
   truncated，guestErr 只留尾 8KiB 防无界增长。
7. byteLength/heapPtr 读取抛错会掩盖原错误：已修安全读取记 null/-1。

## 读数

- rerun --self-check：23/23 PASS（原 19 加 missing_hooks /
  grow_failures / mmap error / instantiate error 四项）。
- node test-trace-stub.mjs：8/8 PASS。假 glue/host 两场景：
  缺 mprotect、BigInt exit/heap/len、字节 writeOut、mmap 抛错被
  guest 捕获、instantiate 抛错发 summary。
- 319 亲跑与 ococ.wasm --version trace 本体仍未跑，内存达门后跑。
