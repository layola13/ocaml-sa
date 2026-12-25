#!/bin/bash
# Flatten ococ 0.1.192 (908b1321) for ocaml-sa: lib/*.ml +
# bin/main.ml into OUT, strip the Ocaml_opencode_lib. prefix,
# drop c_flags.ml (build-flag probe, not part of the program),
# and stub the externals ocaml-sa has no primitive rows for
# (gc_policy mem, Gc.Memprof, POSIX C-stub semantics).
# The result is the pristine tree patches/komodo192-v73.patch
# applies to (patch -p1). Do not skip the stubs or the patch:
# a bare flatten is not the shipped program.
# usage: flatten-ococ192.sh OCOC_REPO OUT_DIR
set -euo pipefail
OCOC=${1:?usage: flatten-ococ192.sh OCOC_REPO OUT_DIR}
OUT=${2:?usage: flatten-ococ192.sh OCOC_REPO OUT_DIR}
REF=908b132104ea481854c5ec45153db7049947aa4e
HEAD=$(git -C "$OCOC" rev-parse HEAD)
if [ "$HEAD" != "$REF" ]; then
  echo "ococ HEAD is $HEAD, need $REF (0.1.192); checkout it first" >&2
  exit 1
fi
rm -rf "$OUT" "$OUT.extract"
mkdir -p "$OUT" "$OUT.extract"
git -C "$OCOC" archive "$REF" lib bin | tar -x -C "$OUT.extract"
cp "$OUT.extract"/lib/*.ml "$OUT"/
cp "$OUT.extract"/bin/main.ml "$OUT"/
rm -rf "$OUT.extract"
rm -f "$OUT/c_flags.ml"
sed -i 's/Ocaml_opencode_lib\.//g' "$OUT"/*.ml
export FLATTEN_OUT="$OUT"
python3 - <<'PY'
import pathlib, re
import os
E = pathlib.Path(os.environ["FLATTEN_OUT"])
# gc_policy: same four probe stubs as 181
p = E/"gc_policy.ml"; s = p.read_text()
s2 = re.sub(r'external malloc_tune[^\n]*\n', 'let malloc_tune _ _ = false (* PROBE STUB *)\n', s)
s2 = re.sub(r'external malloc_trim[^\n]*\n', 'let malloc_trim () = false (* PROBE STUB *)\n', s2)
s2 = re.sub(r'external trim_file_text[^\n]*\n', 'let trim_file_text () = 0 (* PROBE STUB *)\n', s2)
s2 = re.sub(r'external trim_file_data[^\n]*\n', 'let trim_file_data () = 0 (* PROBE STUB *)\n', s2)
assert s2 != s and 'PROBE STUB' in s2 and 'external malloc' not in s2
p.write_text(s2)
# memdiag: replace start_memprof_full body with stub, same as 181.
# Body runs from 'let start_memprof_full rate =' to the blank line before 'let dump_memprof'.
p = E/"memdiag.ml"; s = p.read_text()
s2, n = re.subn(r'let start_memprof_full rate =.*?\n(?=\nlet dump_memprof)',
                'let start_memprof_full _rate = () (* PROBE STUB: Gc.Memprof missing *)\n',
                s, flags=re.S)
assert n == 1, n
p.write_text(s2)
print("stubs ok")
PY

# 187 new externals (25): no primitive-table rows. POSIX C semantics
# (spawn_stubs.c / term_stubs.c / pty_stubs.c / winsize.c non-Win32
# branches) reimplemented in OCaml as probe stubs; Windows branches
# are not faked -- ConPTY entry points raise ENOSYS exactly as the
# POSIX C stubs do.
python3 - <<'PY2'
import pathlib, re
import os
E = pathlib.Path(os.environ["FLATTEN_OUT"])
DEFS = {
 "platform.ml": {
  "mem_total_kb_stub": """let mem_total_kb_stub () = (* PROBE STUB POSIX ocaml_platform_mem_total_kb *)
  try
    let ic = open_in "/proc/meminfo" in
    let rec go () =
      match input_line ic with
      | line when String.length line > 9 && String.sub line 0 9 = "MemTotal:" ->
          close_in ic;
          (try Scanf.sscanf (String.sub line 9 (String.length line - 9)) " %d" (fun kb -> kb)
           with _ -> 0)
      | _ -> go ()
    in go ()
  with _ -> 0""",
  "random_bytes": """let random_bytes n = (* PROBE STUB POSIX caml_spawn_random_bytes *)
  if n < 0 then failwith "random_bytes: negative length";
  let buf = Bytes.create n in
  if n > 0 then begin
    let ic = try open_in_bin "/dev/urandom"
      with _ -> failwith "random_bytes: /dev/urandom unavailable" in
    (try really_input ic buf 0 n
     with _ -> close_in_noerr ic; failwith "random_bytes: /dev/urandom read failed");
    close_in ic
  end;
  buf""",
  "fd_is_pipe": 'let fd_is_pipe fd = (* PROBE STUB POSIX caml_spawn_fd_is_pipe *) try (Unix.fstat fd).Unix.st_kind = Unix.S_FIFO with _ -> false',
  "fd_kind": """let fd_kind fd = (* PROBE STUB POSIX caml_spawn_fd_kind *)
  try match (Unix.fstat fd).Unix.st_kind with
      | Unix.S_FIFO -> 1 | Unix.S_REG | Unix.S_CHR -> 3 | _ -> 0
  with _ -> 0""",
  "pipe_available": """let pipe_available fd = (* PROBE STUB POSIX caml_spawn_pipe_available *)
  try (match Unix.select [ fd ] [] [] 0. with r, _, _ -> r <> []) with _ -> false""",
  "console_available": 'let console_available fd = pipe_available fd (* PROBE STUB POSIX caml_spawn_console_available *)',
  "console_event_kind": 'let console_event_kind fd = if pipe_available fd then 1 else 0 (* PROBE STUB POSIX caml_spawn_console_event_kind *)',
  "console_take_focus_in": 'let console_take_focus_in () = false (* PROBE STUB POSIX caml_spawn_console_take_focus_in *)',
  "process_alive": """let process_alive pid = (* PROBE STUB POSIX caml_spawn_process_alive *)
  pid > 0 && (try Unix.kill pid 0; true
              with Unix.Unix_error (Unix.EPERM, _, _) -> true | _ -> false)""",
  "real_pid": 'let real_pid pid = pid (* PROBE STUB POSIX caml_spawn_real_pid *)',
  "wait_handles": """let wait_handles _fds ms = (* PROBE STUB POSIX caml_spawn_wait *)
  if ms > 0 then Unix.sleepf (float_of_int ms /. 1000.); -1""",
  "console_get_mode": 'let console_get_mode _fd = -1 (* PROBE STUB POSIX ocaml_term_console_get_mode *)',
  "console_set_mode": 'let console_set_mode _fd _mode = false (* PROBE STUB POSIX ocaml_term_console_set_mode *)',
  "console_get_cp": 'let console_get_cp _output = -1 (* PROBE STUB POSIX ocaml_term_console_get_cp *)',
  "console_set_cp": 'let console_set_cp _output _cp = false (* PROBE STUB POSIX ocaml_term_console_set_cp *)',
 },
 "pty.ml": {
  "spawn_conpty_native": 'let spawn_conpty_native _ _ _ _ _ = raise (Unix.Unix_error (Unix.ENOSYS, "pty_spawn_conpty", "")) (* PROBE STUB POSIX ocaml_pty_spawn_conpty *)',
  "write_pipe_native": 'let write_pipe_native _ _ _ _ = raise (Unix.Unix_error (Unix.ENOSYS, "pty_write_pipe", "")) (* PROBE STUB POSIX ocaml_pty_write_pipe *)',
  "read_pipe_native": 'let read_pipe_native _ _ _ _ = raise (Unix.Unix_error (Unix.ENOSYS, "pty_read_pipe", "")) (* PROBE STUB POSIX ocaml_pty_read_pipe *)',
  "pipe_available_native": 'let pipe_available_native _ = false (* PROBE STUB POSIX ocaml_pty_pipe_available *)',
  "resize_conpty_native": 'let resize_conpty_native _ _ _ = raise (Unix.Unix_error (Unix.ENOSYS, "pty_resize_conpty", "")) (* PROBE STUB POSIX ocaml_pty_resize_conpty *)',
  "close_conpty_native": 'let close_conpty_native _ = () (* PROBE STUB POSIX ocaml_pty_close_conpty *)',
  "wait_conpty_native": 'let wait_conpty_native _ = raise (Unix.Unix_error (Unix.ENOSYS, "pty_wait_conpty", "")) (* PROBE STUB POSIX ocaml_pty_wait_conpty *)',
  "kill_conpty_native": 'let kill_conpty_native _ _ = () (* PROBE STUB POSIX ocaml_pty_kill_conpty *)',
  "close_handle_conpty_native": 'let close_handle_conpty_native _ = () (* PROBE STUB POSIX ocaml_pty_close_handle_conpty *)',
 },
 "tui_notty.ml": {
  "console_setup": 'let console_setup _fd _nosig = 0 (* PROBE STUB POSIX caml_notty_console_setup *)',
 },
}
total = 0
for fname, defs in DEFS.items():
    p = E/fname; s = p.read_text()
    for name, definition in defs.items():
        s, n = re.subn(r'external ' + name + r'\b.*?"[a-z_]+"', lambda m: definition, s, count=1, flags=re.S)
        assert n == 1, (fname, name, n)
        total += 1
    p.write_text(s)
print(f"187 externals stubbed: {total}")
PY2
grep -rn '^external' "$OUT"/*.ml || true

ls "$OUT"/*.ml | wc -l
wc -l "$OUT"/*.ml | tail -1
grep -rn 'Ocaml_opencode_lib' "$OUT"/*.ml | head || true
grep -rn 'PROBE STUB' "$OUT"/*.ml | wc -l
