#!/usr/bin/env python3
"""Spawn-transform census, recognition rule v1 (disabled-state work).

Counts Unix.fork call sites in an OCaml source tree and classifies each
site against the final unlock checklist (bear, 2026-12-20; muse 70640
adjudicated R2-R10, muse 70623 kept R1 fail-closed).  This script only
reports: it emits no transform, touches no compiler path, and the
frontend transform switch stays disabled until gates G0-G7 pass
(G0 = the user releasing cf62ab5 in the main chat; relay relaying does
not substitute).

Rule v1 is deliberately conservative: a site is a HIT only when the
child branch is exactly the whitelist shape of checklist section 2
(dup2 to a standard slot, close of a standard slot or of a /dev/null
let-binding, at most one chdir, setsid/setpgid, terminal execv/execve
with a prerr + Unix._exit 127 failure handler).  Anything unrecognised
is a fallback with a named reason, never a silent hit.  Fixed fallback
tokens from the checklist: chdir-first, fd-unproven, dup2-nonstd,
child-write, exit-form, shared-state, r1-sh-fallback.  Additional v1
tokens, each defined here and in docs/SPAWN-TRANSFORM.md (none of them
is an "other" bucket): fork-shape (not match fork with 0 -> ...),
handler-form (exec failure handling is not prerr + _exit 127, e.g. a
silent with _ -> () handler, which would gain prerr bytes under
spawn), no-exec (child never execs), child-continues (child runs
general OCaml), double-fork, forbidden-stmt (signal/umask/chroot/
setuid/ioctl/fcntl/pipe/at_exit and kin), setsid-setpgid (both
present), dup-stmt (repeated chdir/setsid or repeated stdio slot),
empty-argv (literal empty argv or empty path, unpinned semantics),
openfile (opening a non-/dev/null file in the child), stmt-try
(individual statements wrapped in try/with, whose error swallowing
the cfg cannot express).

A site may carry several reasons; the census reports both the primary
reason (first by the precedence order below) and the all-reasons
distribution, so the three census numbers (hits, fallbacks, reason
distribution) can be reconciled site by site (checklist F12).

Usage: spawn_census.py [--json] PATH [PATH ...]
       spawn_census.py --self-test
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

RULE_VERSION = 1

# Primary-reason precedence: semantic blockers first, shape last.
PRECEDENCE = [
    "double-fork", "child-continues", "no-exec", "r1-sh-fallback",
    "exit-form", "handler-form", "child-write", "dup2-nonstd",
    "chdir-first", "fd-unproven", "shared-state", "forbidden-stmt",
    "openfile", "stmt-try", "setsid-setpgid", "dup-stmt", "empty-argv",
    "fork-shape",
]

STD_SLOTS = {"Unix.stdin": 0, "Unix.stdout": 1, "Unix.stderr": 2}
FORBIDDEN = [
    "Unix.signal", "Unix.sigprocmask", "Unix.umask", "Unix.chroot",
    "Unix.setuid", "Unix.setgid", "Unix.ioctl", "Unix.fcntl",
    "Unix.pipe", "at_exit", "Unix.setitimer", "Unix.alarm", "Unix.putenv",
]
WRITE_HEADS = [
    "output_string", "output_bytes", "print_string", "print_endline",
    "prerr_string", "prerr_endline", "flush", "Unix.write",
    "Unix.write_substring", "Printf.fprintf", "Printf.printf",
]


def strip_noise(src):
    """Blank comments and string/char literals, preserving newlines.

    String contents become the token DEVNULL, EMPTYSTR or STR so the
    classifier can still see the /dev/null and empty-path shapes.
    """
    out = []
    i, n = 0, len(src)
    while i < n:
        if src.startswith("(*", i):
            depth = 1
            i += 2
            while i < n and depth:
                if src.startswith("(*", i):
                    depth += 1
                    i += 2
                elif src.startswith("*)", i):
                    depth -= 1
                    i += 2
                else:
                    if src[i] == "\n":
                        out.append("\n")
                    i += 1
            out.append(" ")
        elif src[i] == '"':
            j = i + 1
            body = []
            while j < n and src[j] != '"':
                if src[j] == "\\" and j + 1 < n:
                    body.append(src[j:j + 2])
                    j += 2
                else:
                    body.append(src[j])
                    j += 1
            text = "".join(body)
            token = ("DEVNULL" if text == "/dev/null"
                     else "EMPTYSTR" if text == "" else "STR")
            out.append(" " + token + " ")
            out.append("\n" * src[i:j + 1].count("\n"))
            i = j + 1
        elif src[i] == "'" and i + 2 < n and src[i + 2] == "'":
            out.append(" CHR ")
            i += 3
        else:
            out.append(src[i])
            i += 1
    return "".join(out)


def split_top(text, sep=";"):
    """Split on sep at paren/bracket/brace depth zero."""
    parts, depth, cur = [], 0, []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == sep and depth == 0 and not text.startswith(";;", i):
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    parts.append("".join(cur))
    return [p.strip() for p in parts if p.strip()]


def unwrap_parens(text):
    text = text.strip()
    while text.startswith("(") and text.endswith(")"):
        depth = 0
        ok = True
        for idx, ch in enumerate(text):
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
                if depth == 0 and idx != len(text) - 1:
                    ok = False
                    break
        if not ok or depth != 0:
            break
        text = text[1:-1].strip()
    return text


def classify_child(child):
    """Return (reasons:set, notes:list) for one child-branch body."""
    reasons = set()
    notes = []
    text = unwrap_parens(child)

    # Failure-handler shape: trailing _exit/exit 127, and a final
    # try ... with <pat> -> <handler> statement (possibly preceded by
    # plain statements).  A silent handler would gain the fixed
    # 27-byte prerr under spawn, so it is handler-form; exit 127 is
    # exit-form (R7).  Per-statement try wrappers are unwrapped for
    # classification but recorded as stmt-try.
    handler_ok = False
    saw_try = False
    tail = re.search(r";\s*(Unix\._exit|exit)\s+127\s*$", text)
    if tail:
        if tail.group(1) == "exit":
            reasons.add("exit-form")
        text = unwrap_parens(text[:tail.start()].strip())
    whole = re.match(r"try\b(.*)\bwith\s+(_)\s*->(.*)$", text, re.S)
    if whole and "Unix.exec" in whole.group(1):
        # try wraps the whole child sequence (statements inside it
        # sit at depth zero, so handle before splitting).
        saw_try = True
        handler = whole.group(3).strip()
        if handler in ("()", ""):
            reasons.add("handler-form")
            notes.append("silent with _ -> () handler")
        elif re.search(r"(prerr|output_string\s+stderr)", handler) \
                and ";" not in handler.strip("() "):
            handler_ok = True
        else:
            reasons.add("handler-form")
            notes.append("handler is not one prerr line")
        text = whole.group(1)
    stmts0 = split_top(text)
    if stmts0:
        last = unwrap_parens(stmts0[-1])
        tm = re.match(r"try\b(.*)\bwith\s+(.+?)\s*->(.*)$", last, re.S)
        if tm and "Unix.exec" in tm.group(1):
            saw_try = True
            pat, handler = tm.group(2).strip(), tm.group(3).strip()
            if pat != "_":
                reasons.add("handler-form")
                notes.append("handler pattern %s" % pat[:30])
            elif handler in ("()", ""):
                reasons.add("handler-form")
                notes.append("silent with _ -> () handler")
            elif re.search(r"(prerr|output_string\s+stderr)", handler) \
                    and ";" not in handler.strip("() "):
                handler_ok = True
            else:
                reasons.add("handler-form")
                notes.append("handler is not one prerr line")
            stmts0 = stmts0[:-1] + split_top(tm.group(1))
            text = "; ".join(stmts0)
    if re.search(r"(?<![\w.])exit\s+127\b", text):
        reasons.add("exit-form")
    if "Unix.fork" in text:
        reasons.add("double-fork")
    if ":=" in text or re.search(r"\b(incr|decr)\b", text):
        reasons.add("shared-state")
    for bad in FORBIDDEN:
        if bad in text:
            reasons.add("forbidden-stmt")
            notes.append(bad)

    stmts = stmts0
    # let x = Unix.openfile DEVNULL ... in <rest> is one statement
    # whose rest continues the sequence; flatten it.
    devnull_vars = set()
    flat = []
    for stmt in stmts:
        while True:
            lm = re.match(
                r"let\s+(\w+)\s*=\s*Unix\.openfile\s+DEVNULL\b(.*)\bin\b(.*)$",
                stmt, re.S)
            if not lm:
                break
            devnull_vars.add(lm.group(1))
            stmt = lm.group(3).strip()
            notes.append("devnull let %s" % lm.group(1))
        flat.append(stmt)
    stmts = [s for s in flat if s]

    seen_stdio = {}
    chdir_at = None
    stderr_at = None
    setsid = setpgid = False
    exec_at = None
    for idx, stmt in enumerate(stmts):
        s = unwrap_parens(stmt)
        tm2 = re.match(r"try\b(.*)\bwith\s+.+?\s*->.*$", s, re.S)
        if tm2:
            reasons.add("stmt-try")
            s = unwrap_parens(tm2.group(1).strip())
        s = re.sub(r"^ignore\s*\((.*)\)$", r"\1", s, flags=re.S).strip()
        if s.startswith("Unix.dup2"):
            rest = s[len("Unix.dup2"):].strip()
            dst = rest.split()[-1] if rest.split() else ""
            if dst in STD_SLOTS:
                slot = STD_SLOTS[dst]
                if slot in seen_stdio:
                    reasons.add("dup-stmt")
                    notes.append("stdio slot %d twice" % slot)
                seen_stdio[slot] = idx
                if slot == 2:
                    stderr_at = idx
            else:
                reasons.add("dup2-nonstd")
        elif s.startswith("Unix.close"):
            fd = s[len("Unix.close"):].strip()
            if fd in STD_SLOTS:
                slot = STD_SLOTS[fd]
                if slot in seen_stdio:
                    reasons.add("dup-stmt")
                seen_stdio[slot] = idx
                if slot == 2:
                    stderr_at = idx
            elif fd in devnull_vars:
                pass  # part of the /dev/null pattern, cfg -2
            else:
                reasons.add("fd-unproven")
        elif "Unix.close" in s and s.startswith("List.iter"):
            reasons.add("fd-unproven")
            notes.append("List.iter Unix.close")
        elif s.startswith("Unix.chdir"):
            if chdir_at is not None:
                reasons.add("dup-stmt")
                notes.append("chdir twice")
            chdir_at = idx
        elif s.startswith("Unix.setsid"):
            if setsid:
                reasons.add("dup-stmt")
            setsid = True
        elif s.startswith("Unix.setpgid"):
            setpgid = True
        elif re.match(r"Unix\.exec(v|ve|vp|vpe)\b", s):
            kind = re.match(r"Unix\.(exec\w+)", s).group(1)
            exec_at = idx
            if kind in ("execvp", "execvpe"):
                reasons.add("r1-sh-fallback")
            if "[||]" in s or "EMPTYSTR" in s:
                reasons.add("empty-argv")
            if idx != len(stmts) - 1:
                reasons.add("child-continues")
                notes.append("statements after exec")
        elif s.startswith("Unix.openfile"):
            reasons.add("openfile")
        elif any(s.startswith(w) or (" " + w) in s[:40]
                 for w in WRITE_HEADS):
            reasons.add("child-write")
        elif s in ("()", ""):
            pass
        else:
            reasons.add("child-continues")
            notes.append("stmt: " + " ".join(s.split())[:60])

    if setsid and setpgid:
        reasons.add("setsid-setpgid")
    if chdir_at is not None and stderr_at is not None \
            and chdir_at < stderr_at:
        reasons.add("chdir-first")
    if exec_at is None:
        reasons.add("no-exec")
    elif not saw_try and not handler_ok:
        # Bare terminal exec: failure raises in the child instead of
        # prerr + _exit 127; spawn would change the failure shape.
        reasons.add("handler-form")
        notes.append("bare exec without prerr/_exit handler")
    return reasons, notes


def census_text(src, name):
    clean = strip_noise(src)
    sites = []
    for m in re.finditer(r"Unix\.fork\s*\(\)", clean):
        line = clean.count("\n", 0, m.start()) + 1
        after = clean[m.end():]
        bm = re.match(r"\s*with\s*\n(\s*)\|\s*0\s*->", after)
        if not bm:
            # Also accept same-line: with 0 -> ...
            bm = re.match(r"\s*with\s+0\s*->", after)
            indent = None
        else:
            indent = len(bm.group(1))
        if not bm:
            sites.append({"file": name, "line": line, "verdict": "fallback",
                          "reasons": ["fork-shape"], "notes": []})
            continue
        rest = after[bm.end():]
        # Child branch ends at the next branch line whose indent is
        # no deeper than the 0 branch (nested matches sit deeper).
        child = rest
        for lm in re.finditer(r"\n(\s*)\|\s*(?:\w+|_)\s*->", rest):
            if indent is None or len(lm.group(1)) <= indent:
                child = rest[:lm.start()]
                break
        reasons, notes = classify_child(child)
        sites.append({
            "file": name, "line": line,
            "verdict": "hit" if not reasons else "fallback",
            "reasons": sorted(reasons,
                              key=lambda r: PRECEDENCE.index(r)
                              if r in PRECEDENCE else 99),
            "notes": notes,
        })
    return sites


def census_paths(paths):
    sites = []
    files = 0
    seen = set()
    for p in paths:
        p = Path(p)
        targets = sorted(p.rglob("*.ml")) if p.is_dir() else [p]
        for t in targets:
            if "_build" in t.parts:
                continue
            # The same file reached through overlapping paths (a
            # directory plus a file inside it, or a path given
            # twice) is one file; counting it twice would double
            # its sites in every distribution.
            key = t.resolve()
            if key in seen:
                continue
            seen.add(key)
            files += 1
            sites.extend(census_text(t.read_text(errors="ignore"),
                                     str(t)))
    return files, sites


SELF_TESTS = [
    # (name, source, expected verdict, expected primary reason or None)
    ("hit-execve-prerr",
     "match Unix.fork () with\n| 0 ->\n"
     "    Unix.dup2 out Unix.stdout;\n"
     "    (try Unix.execve prog argv env\n"
     "     with _ -> prerr_endline STR);\n"
     "    Unix._exit 127\n| pid -> pid\n",
     "hit", None),
    ("r1-execvp",
     "match Unix.fork () with\n| 0 ->\n"
     "    (try Unix.execvp prog argv with _ -> prerr_endline STR);\n"
     "    Unix._exit 127\n| pid -> pid\n",
     "fallback", "r1-sh-fallback"),
    ("chdir-first",
     "match Unix.fork () with\n| 0 ->\n"
     "    (try Unix.chdir cwd; Unix.dup2 fd Unix.stderr;\n"
     "       Unix.execve prog argv env\n"
     "     with _ -> prerr_endline STR);\n"
     "    Unix._exit 127\n| pid -> pid\n",
     "fallback", "chdir-first"),
    ("silent-handler",
     "match Unix.fork () with\n| 0 ->\n"
     "    (try Unix.execve prog argv env with _ -> ());\n"
     "    Unix._exit 127\n| pid -> pid\n",
     "fallback", "handler-form"),
    ("exit-form",
     "match Unix.fork () with\n| 0 ->\n"
     "    (try Unix.execvp prog argv with _ -> ());\n"
     "    exit 127\n| pid -> pid\n",
     "fallback", "r1-sh-fallback"),
    ("fd-unproven",
     "match Unix.fork () with\n| 0 ->\n"
     "    Unix.close read_end;\n"
     "    (try Unix.execve prog argv env\n"
     "     with _ -> prerr_endline STR);\n"
     "    Unix._exit 127\n| pid -> pid\n",
     "fallback", "fd-unproven"),
    ("dup2-nonstd",
     "match Unix.fork () with\n| 0 ->\n"
     "    Unix.dup2 fd data_fd;\n"
     "    (try Unix.execve prog argv env\n"
     "     with _ -> prerr_endline STR);\n"
     "    Unix._exit 127\n| pid -> pid\n",
     "fallback", "dup2-nonstd"),
    ("child-continues",
     "match Unix.fork () with\n| 0 -> run_server ()\n| pid -> pid\n",
     "fallback", "child-continues"),
    ("fork-shape",
     "let pid = Unix.fork () in pid\n",
     "fallback", "fork-shape"),
    ("devnull-hit",
     "match Unix.fork () with\n| 0 ->\n"
     "    let devnull = Unix.openfile \"/dev/null\" [Unix.O_RDONLY] 0 in\n"
     "    Unix.dup2 devnull Unix.stdin;\n"
     "    Unix.close devnull;\n"
     "    (try Unix.execve prog argv env\n"
     "     with _ -> prerr_endline STR);\n"
     "    Unix._exit 127\n| pid -> pid\n",
     "hit", None),
]


def self_test():
    failures = 0
    for name, src, verdict, primary in SELF_TESTS:
        sites = census_text(src, name)
        got = sites[0] if sites else {}
        ok = got.get("verdict") == verdict and (
            primary is None or (got.get("reasons") or [None])[0] == primary)
        print("%s %s verdict=%s reasons=%s"
              % ("ok  " if ok else "FAIL", name,
                 got.get("verdict"), got.get("reasons")))
        failures += 0 if ok else 1
    print("self-test: %d/%d passed"
          % (len(SELF_TESTS) - failures, len(SELF_TESTS)))
    return 1 if failures else 0


def main(argv):
    flags = [a for a in argv if a.startswith("--")]
    paths = [a for a in argv if not a.startswith("--")]
    # An unknown or repeated flag is an operator typo (say --jsoon),
    # not a request for the text report; refuse it by name instead
    # of silently swallowing it and exiting 0 with the wrong shape.
    unknown = [f for f in flags if f not in ("--json", "--self-test")]
    if unknown or len(flags) != len(set(flags)):
        print("spawn_census: bad flag %s (want --json or --self-test, "
              "each at most once)"
              % (unknown[0] if unknown else flags[0]), file=sys.stderr)
        return 2
    if "--self-test" in flags:
        if paths or "--json" in flags:
            print("spawn_census: --self-test takes no paths and no "
                  "--json", file=sys.stderr)
            return 2
        return self_test()
    as_json = "--json" in flags
    if not paths:
        print(__doc__)
        return 2
    for a in paths:
        if not Path(a).exists():
            print("spawn_census: %s does not exist" % a, file=sys.stderr)
            return 2
    files, sites = census_paths(paths)
    if files == 0:
        # A census of nothing (empty or wrong tree, or only _build
        # copies) reporting 0 sites at exit 0 reads exactly like a
        # clean tree with no fork sites; refuse it loudly.
        print("spawn_census: no .ml files under %s" % ", ".join(paths),
              file=sys.stderr)
        return 2
    hits = [s for s in sites if s["verdict"] == "hit"]
    primary = Counter(s["reasons"][0] for s in sites if s["reasons"])
    all_reasons = Counter(r for s in sites for r in s["reasons"])
    summary = {
        "rule_version": RULE_VERSION,
        "files_scanned": files,
        "fork_sites": len(sites),
        "hits": len(hits),
        "fallbacks": len(sites) - len(hits),
        "primary_reason_distribution": dict(primary.most_common()),
        "all_reasons_distribution": dict(all_reasons.most_common()),
        "sites": sites,
    }
    if as_json:
        print(json.dumps(summary, indent=1, ensure_ascii=False))
    else:
        print("spawn census rule v%d: %d files, %d fork sites, "
              "%d hits, %d fallbacks"
              % (RULE_VERSION, files, len(sites), len(hits),
                 len(sites) - len(hits)))
        print("primary reasons:", dict(primary.most_common()))
        print("all reasons:    ", dict(all_reasons.most_common()))
        for s in sites:
            print("%s:%d %s %s %s" % (s["file"], s["line"], s["verdict"],
                                      ",".join(s["reasons"]),
                                      "; ".join(s["notes"])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
