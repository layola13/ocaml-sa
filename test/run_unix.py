#!/usr/bin/env python3
"""Differential Unix tests: stock OCaml 4.14.1 against ocaml-sa.

The harness is the IO one with unix.cma on the reference build and
its own case directory, because the comparison Unix needs is the
same comparison: streams, exit code and the whole tree left behind,
permission bits included. Cases print shapes rather than pids, ports
or inode numbers, which differ by construction. A case that exposes
a deviation this section documents -- the bidirectional pipe, the
socket error that arrived compressed -- carries known_fail with the
reason, so the corpus cannot go green over a wrong answer and the
marker cannot outlive the backend exit that fixes it.

Channels and the filesystem cannot be judged from stdout alone, so
every case runs twice in two fresh, independent directories -- once
as the ocamlc-compiled reference, once as ./compile.sh output -- and
the comparison covers stdout, stderr and the exit code byte for
byte, plus the whole directory tree the program leaves behind:
names, types (file, directory, symlink with its target, fifo),
permission bits and file bytes. Buffering timing only shows up in
what a child process can see or what survives an uncaught exception,
and the tree is where most of that evidence lands.

A case is a .ml file in test/unix/, with an optional .json beside it
of the same name. No .json means one plain run: no arguments, the
baseline environment, stdin from /dev/null. The .json may hold the
fields below directly, or a "variants" list of objects holding them,
each variant becoming its own case that reuses the one build. That
is how the same program gets fed stdin through a pipe and through a
regular file, which matters because pos_in starts at -1 on a pipe
and 0 on a file.

  name      variant suffix, shown as case[name] (variants only)
  argv      arguments after the program name
  env       extra environment; a null value unsets the variable
  stdin     {"mode": "pipe"|"file"|"null"|"closed", plus one of
             "text" (latin-1, so \\u0000-\\u00ff are the bytes
             themselves), "utf8", "repeat": [text, count], or
             "file": a path under test/unix/}
  stdout    "pipe" (default) or "file"; pos_out can tell them apart
  fixtures  things to pre-place in both directories:
             {"path": "x", "content": "...", "mode": "0o444"},
             {"path": "d", "dir": true, "mode": "0o755"},
             {"path": "l", "symlink": "target"},
             {"path": "big", "repeat": ["ab", 100000]}
  ignore    globs left out of the tree comparison, for names a
             program cannot help randomising; the corpus prefers
             renaming a temp file to a fixed name where it can,
             because an ignored file's bytes go unchecked too
  timeout   seconds, default 10
  known_fail  a sentence naming a real compiler bug this case
             exposes. The case still runs and still prints its
             diff, and if it starts passing the run fails loudly,
             so the marker cannot outlive the bug.

Two deliberate normalisations, both for inputs that differ by
construction rather than behaviour. The run directory's absolute
path becomes $WORK in stdout, stderr and file bytes, since the two
directories cannot share a path and Sys.getcwd has to print one of
them. And both binaries are called "prog" in their own build
directories, so Sys.executable_name and argv.(0) agree on shape --
absolute, same basename -- while the corpus prints only that shape,
never the differing directory.

Everything else is pinned so a difference means something: umask
022 in the child (permission bits are part of the comparison), a
baseline environment of PATH, HOME, LANG=C and LC_ALL=C with no
OCAMLRUNPARAM or TMPDIR leaking in from the shell, and binaries
built outside the run directories so the tree holds only what the
program itself made.

Usage: test/run_unix.py [substring ...]   run only matching cases
       test/run_unix.py --list
Exit code is 0 only when every case passes, counting an unexpected
pass of a known_fail case as a failure.
"""
import difflib
import fnmatch
import hashlib
import json
import os
import shutil
import signal
import stat
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IO = os.path.join(HERE, "test", "unix")
WORK = os.path.join(HERE, "test", "_work_unix")
CASE_FIELDS = {"name", "argv", "env", "stdin", "stdout", "fixtures",
               "ignore", "timeout", "known_fail"}
# Roster pin (2026-12-31): load_cases enumerates test/unix
# dynamically, so deleting a program or the sigpipe variant,
# or adding a known_fail marker, would shrink or soften the
# gate silently and it would still exit 0 on what remains
# (red probe: a 2-program subset loaded 2 cases with no
# complaint).  Adding a case means updating these pins in
# the same commit.
EXPECTED_PROGRAMS = (
    '01_error_shapes', '02_stat_links', '03_fd_io',
    '04_pipe_dup2', '05_select', '06_process_basic',
    '07_process_env', '08_process_signals', '09_open_process',
    '10_cloexec', '11_time_zones', '12_dirs_access',
    '13_tcp_server', '14_unix_socket', '15_addresses_dns',
    '16_channels', '17_sqlite_shape', '18_ids_passwd',
    '19_labels', '20_pipe_direction', '21_exec',
    '22_fork_wait', '23_fork_groups', '24_fork_sqlite',
    '25_execve_env', '26_lockf', '27_descriptors',
    '28_sigpipe', '29_sigmask', '30_spawn_stdio_edges',
    '31_access_path', '32_socket_cloexec', '33_nonblock_write',
    '34_select_many_waiters',
)
EXPECTED_CASES = 35
EXPECTED_KNOWN_FAIL = 0
BASE_ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": os.environ.get("HOME", "/nonexistent"),
            "LANG": "C", "LC_ALL": "C"}


def die(msg):
    print("run_unix: " + msg, file=sys.stderr)
    sys.exit(2)


def load_cases():
    cases = []
    for fn in sorted(os.listdir(IO)):
        if not fn.endswith(".ml"):
            continue
        base = fn[:-3]
        cfg_path = os.path.join(IO, base + ".json")
        cfg = {}
        if os.path.exists(cfg_path):
            with open(cfg_path) as fh:
                cfg = json.load(fh)
        variants = cfg.pop("variants", None)
        if variants is not None and cfg:
            die(f"{base}.json mixes variants with top-level fields {sorted(cfg)}")
        for var in variants if variants is not None else [cfg]:
            unknown = set(var) - CASE_FIELDS
            if unknown:
                die(f"{base}.json: unknown fields {sorted(unknown)}")
            if variants is not None and "name" not in var:
                die(f"{base}.json: every variant needs a name")
            cases.append((base, var))
    # A .json without its .ml is a typo, and typos should be loud.
    for fn in sorted(os.listdir(IO)):
        if fn.endswith(".json") and not os.path.exists(
                os.path.join(IO, fn[:-5] + ".ml")):
            die(f"{fn} has no matching .ml")
    programs = tuple(sorted({b for b, _ in cases}))
    if programs != EXPECTED_PROGRAMS:
        die("unix roster drift: missing "
            + " ".join(sorted(set(EXPECTED_PROGRAMS) - set(programs)))
            + " extra "
            + " ".join(sorted(set(programs) - set(EXPECTED_PROGRAMS))))
    if len(cases) != EXPECTED_CASES:
        die(f"unix case total {len(cases)} != {EXPECTED_CASES}")
    known = sum(1 for _, var in cases if "known_fail" in var)
    if known != EXPECTED_KNOWN_FAIL:
        die(f"unix known_fail total {known} != {EXPECTED_KNOWN_FAIL}")
    return cases


def case_label(base, var):
    return base + ("[" + var["name"] + "]" if "name" in var else "")


def stdin_bytes(spec, base):
    keys = [k for k in ("text", "utf8", "repeat", "file") if k in spec]
    if len(keys) > 1:
        die(f"{base}: stdin has several sources {keys}")
    if "text" in spec:
        return spec["text"].encode("latin-1")
    if "utf8" in spec:
        return spec["utf8"].encode("utf-8")
    if "repeat" in spec:
        text, count = spec["repeat"]
        return text.encode("latin-1") * count
    if "file" in spec:
        with open(os.path.join(IO, spec["file"]), "rb") as fh:
            return fh.read()
    return b""


def place_fixtures(fixtures, root, base):
    for fx in fixtures:
        path = os.path.join(root, fx["path"])
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        if "symlink" in fx:
            os.symlink(fx["symlink"], path)
            continue
        if fx.get("dir"):
            os.makedirs(path, exist_ok=True)
        else:
            data = b""
            if "content" in fx:
                data = fx["content"].encode("latin-1")
            elif "repeat" in fx:
                text, count = fx["repeat"]
                data = text.encode("latin-1") * count
            elif "file" in fx:
                with open(os.path.join(IO, fx["file"]), "rb") as fh:
                    data = fh.read()
            with open(path, "wb") as fh:
                fh.write(data)
        if "mode" in fx:
            os.chmod(path, int(fx["mode"], 8))


def scan_tree(root, ignore):
    """Relative path -> (kind, mode, payload). Symlinks are recorded
    by target and never followed; big files are hashed in chunks so
    a sparse multi-gigabyte file costs time, not memory."""
    tree = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        names = list(dirnames) + sorted(filenames)
        for name in names:
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root)
            if any(fnmatch.fnmatch(rel, g) for g in ignore):
                if name in dirnames:
                    dirnames.remove(name)
                continue
            st = os.lstat(path)
            mode = stat.S_IMODE(st.st_mode)
            if stat.S_ISLNK(st.st_mode):
                tree[rel] = ("symlink", mode, os.readlink(path))
                if name in dirnames:
                    dirnames.remove(name)
            elif stat.S_ISDIR(st.st_mode):
                tree[rel] = ("dir", mode, None)
            elif stat.S_ISFIFO(st.st_mode):
                tree[rel] = ("fifo", mode, None)
            elif stat.S_ISREG(st.st_mode):
                # A case may leave a 000 file on purpose. The mode is
                # already recorded above, so borrowing read access
                # here only lets the bytes be compared too.
                if not os.access(path, os.R_OK):
                    os.chmod(path, mode | 0o400)
                h = hashlib.sha256()
                data = b""
                with open(path, "rb") as fh:
                    while True:
                        chunk = fh.read(1 << 20)
                        if not chunk:
                            break
                        h.update(chunk)
                        if len(data) <= 65536:
                            data += chunk
                tree[rel] = ("file", mode,
                             (st.st_size, h.hexdigest(), data[:65536]))
            else:
                tree[rel] = ("other", mode, None)
    return tree


def normalise(data, root):
    for p in {root, os.path.realpath(root)}:
        data = data.replace(p.encode(), b"$WORK")
    return data


def run_one(binary, var, base, root, scratch):
    """Run in a fresh directory; return (code, stdout, stderr, tree)
    or a string describing why the run itself broke."""
    if os.path.exists(root):
        # A case may leave read-only directories behind.
        subprocess.run(["chmod", "-R", "u+rwx", root], capture_output=True)
        shutil.rmtree(root)
    os.makedirs(root)
    place_fixtures(var.get("fixtures", []), root, base)

    env = dict(BASE_ENV)
    for k, v in var.get("env", {}).items():
        if v is None:
            env.pop(k, None)
        else:
            env[k] = v

    spec = var.get("stdin", {"mode": "null"})
    mode = spec.get("mode", "null")
    data = stdin_bytes(spec, base)
    stdin_arg, feed, handles = subprocess.DEVNULL, None, []
    if mode == "pipe":
        stdin_arg, feed = subprocess.PIPE, data
    elif mode == "file":
        p = os.path.join(scratch, "stdin.data")
        with open(p, "wb") as fh:
            fh.write(data)
        handles.append(open(p, "rb"))
        stdin_arg = handles[-1]
    elif mode not in ("null", "closed"):
        die(f"{base}: unknown stdin mode {mode!r}")

    out_path = None
    if var.get("stdout", "pipe") == "file":
        out_path = os.path.join(scratch, "stdout.data")
        handles.append(open(out_path, "wb"))
        stdout_arg = handles[-1]
    elif var.get("stdout", "pipe") == "pipe":
        stdout_arg = subprocess.PIPE
    else:
        die(f"{base}: unknown stdout mode {var.get('stdout')!r}")

    def setup_child():
        os.umask(0o022)
        if mode == "closed":
            os.close(0)

    proc = subprocess.Popen(
        [binary] + var.get("argv", []), cwd=root, env=env,
        stdin=stdin_arg, stdout=stdout_arg, stderr=subprocess.PIPE,
        preexec_fn=setup_child, start_new_session=True)
    try:
        out, err = proc.communicate(feed, timeout=var.get("timeout", 10))
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        for h in handles:
            h.close()
        return f"timed out after {var.get('timeout', 10)}s"
    for h in handles:
        h.close()
    if out_path is not None:
        with open(out_path, "rb") as fh:
            out = fh.read()
    tree = scan_tree(root, var.get("ignore", []))
    # File bytes get the same $WORK treatment as the streams, and the
    # hash follows the normalised bytes for files small enough to
    # hold; a huge file's hash stays raw, since nothing that big is
    # going to embed its own directory's name in a checked place.
    for rel, (kind, m, payload) in tree.items():
        if kind == "file" and payload[0] <= 65536:
            data_n = normalise(payload[2], root)
            tree[rel] = (kind, m, (len(data_n),
                                   hashlib.sha256(data_n).hexdigest(),
                                   data_n))
    return (proc.returncode, normalise(out or b"", root),
            normalise(err or b"", root), tree)


def show_bytes(data, limit=4000):
    text = data.decode("latin-1")
    lines = []
    for line in text.split("\n"):
        lines.append("".join(c if 32 <= ord(c) < 127 or c == "\t"
                             else "\\x%02x" % ord(c) for c in line))
    joined = "\n".join(lines)
    return joined[:limit] + ("\n... truncated" if len(joined) > limit else "")


def stream_diff(label, ref, got):
    if ref == got:
        return []
    out = [f"  {label} differs (ref {len(ref)} bytes, ours {len(got)}):"]
    diff = difflib.unified_diff(
        show_bytes(ref).splitlines(), show_bytes(got).splitlines(),
        "ref " + label, "ours " + label, lineterm="")
    out += ["    " + line for line in list(diff)[:80]]
    return out


def tree_diff(ref, got):
    out = []
    for rel in sorted(set(ref) | set(got)):
        a, b = ref.get(rel), got.get(rel)
        if a == b:
            continue
        def describe(e):
            if e is None:
                return "absent"
            kind, mode, payload = e
            s = f"{kind} {mode:04o}"
            if kind == "symlink":
                s += f" -> {payload}"
            elif kind == "file":
                s += f" {payload[0]} bytes sha256={payload[1][:12]}"
            return s
        out.append(f"  tree {rel}: ref {describe(a)}; ours {describe(b)}")
        if (a and b and a[0] == b[0] == "file"
                and a[2][0] <= 4096 and b[2][0] <= 4096
                and a[2][2] != b[2][2]):
            diff = difflib.unified_diff(
                show_bytes(a[2][2]).splitlines(),
                show_bytes(b[2][2]).splitlines(),
                "ref " + rel, "ours " + rel, lineterm="")
            out += ["    " + line for line in list(diff)[:40]]
    return out


def build(base):
    """Compile both binaries once, each named prog in its own
    directory. Returns (ref, ours, error_lines)."""
    src = os.path.join(IO, base + ".ml")
    dirs = {}
    for side in ("ref", "ours"):
        d = os.path.join(WORK, "build", base, side)
        if os.path.exists(d):
            shutil.rmtree(d)
        os.makedirs(d)
        dirs[side] = d
    # ocamlc names the unit after the file, and uncaught-exception
    # messages carry that name, so both sides compile a copy under
    # the original name rather than anything path-shaped.
    ref_src = os.path.join(dirs["ref"], base + ".ml")
    shutil.copy(src, ref_src)
    # A case that spawns threads needs the threads library on the
    # reference side; linking it into every case would change the
    # runtime shape (fork, signals) of cases that never asked for
    # threads, so it goes in only where the source names Thread.
    with open(src) as fh:
        threaded = "Thread." in fh.read()
    ref_cmd = ["ocamlc", "-w", "-8-32", "-I", "+unix"]
    if threaded:
        ref_cmd += ["-thread", "unix.cma", "threads.cma"]
    else:
        ref_cmd += ["unix.cma"]
    r = subprocess.run(ref_cmd + ["-o", os.path.join(dirs["ref"], "prog"),
                                  ref_src],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return None, None, (["  reference build failed (corpus bug):"]
                            + ["    " + l for l in (r.stdout + r.stderr).splitlines()])
    ours_src = os.path.join(dirs["ours"], base + ".ml")
    shutil.copy(src, ours_src)
    r = subprocess.run([os.path.join(HERE, "compile.sh"), ours_src, "-o",
                        os.path.join(dirs["ours"], "prog")],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return (os.path.join(dirs["ref"], "prog"), None,
                ["  our build failed:"]
                + ["    " + l for l in (r.stdout + r.stderr).splitlines()[:30]])
    return (os.path.join(dirs["ref"], "prog"),
            os.path.join(dirs["ours"], "prog"), [])


def main():
    args = sys.argv[1:]
    cases = load_cases()
    if "--list" in args:
        for base, var in cases:
            print(case_label(base, var)
                  + ("  (known_fail)" if "known_fail" in var else ""))
        print(f"{len(cases)} cases from "
              f"{len({b for b, _ in cases})} programs")
        return 0
    filters = [a for a in args if not a.startswith("-")]
    if filters:
        cases = [(b, v) for b, v in cases
                 if any(f in case_label(b, v) for f in filters)]
        if not cases:
            die("no case matches " + " ".join(filters))

    r = subprocess.run(["dune", "build", "-j", "2"], cwd=HERE,
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout + r.stderr)
        die("dune build failed")
    version = subprocess.run(["ocamlc", "-version"], capture_output=True,
                             text=True).stdout.strip()
    print(f"reference: ocamlc {version}; {len(cases)} cases")

    passed = failed = known = 0
    failures = []
    builds = {}
    for base, var in cases:
        label = case_label(base, var)
        if base not in builds:
            builds[base] = build(base)
        ref_bin, our_bin, build_err = builds[base]
        problems = []
        summary = ""
        if ref_bin is None or our_bin is None:
            problems = build_err
        else:
            results = {}
            for side, binary in (("ref", ref_bin), ("ours", our_bin)):
                root = os.path.join(WORK, "run", label.replace("[", "_").rstrip("]"),
                                    side, "work")
                scratch = os.path.join(os.path.dirname(root), "scratch")
                os.makedirs(scratch, exist_ok=True)
                results[side] = run_one(binary, var, base, root, scratch)
            ref, ours = results["ref"], results["ours"]
            if isinstance(ref, str):
                problems = [f"  reference run broke (corpus bug): {ref}"]
            elif isinstance(ours, str):
                problems = [f"  our run broke: {ours}"]
            else:
                if ref[0] != ours[0]:
                    problems.append(
                        f"  exit code: ref {ref[0]}, ours {ours[0]}"
                        + (" (negative is a signal)" if min(ref[0], ours[0]) < 0 else ""))
                problems += stream_diff("stdout", ref[1], ours[1])
                problems += stream_diff("stderr", ref[2], ours[2])
                problems += tree_diff(ref[3], ours[3])
                summary = (f"exit {ref[0]}, stdout {len(ref[1])}B, "
                           f"stderr {len(ref[2])}B, tree {len(ref[3])} entries")
        if not problems and "known_fail" in var:
            print(f"XPASS {label}: marked known_fail ({var['known_fail']}) "
                  f"but it passes now; drop the marker")
            failed += 1
            failures.append(label)
        elif not problems:
            print(f"ok    {label} ({summary})")
            passed += 1
        elif "known_fail" in var:
            print(f"KNOWN {label}: {var['known_fail']}")
            print("\n".join(problems[:60]))
            known += 1
        else:
            print(f"FAIL  {label}")
            print("\n".join(problems))
            failed += 1
            failures.append(label)
    print()
    print(f"{passed} passed; {known} known-fail; {failed} failed"
          + (f"; failed: {' '.join(failures)}" if failures else ""))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
