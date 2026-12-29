#!/usr/bin/env python3
"""Audit: the OCaml email-library surface.

The web-framework audit pins the Dream/Cohttp absence
and the crypto audit pins the TLS absence, but nothing
pinned the established OCaml email-library surface
(found 2026-12-29): letters, mrmime, emile and
colombe, plus SMTP/IMAP/POP3/MIME clients, are how
OCaml programs send and receive mail, and a user
project written against one of them has no step here.
Census: no tracked .ml names Letters, mrmime, Mrmime,
emile, Emile, colombe, Colombe, sendmail, Sendmail,
smtp, SMTP, Smtp, imap, IMAP, Imap, pop3, POP3, mime,
MIME, Mime, email, Email, EMAIL, mail, Mail, mailbox,
Mailbox, inbox, Inbox, gmail, Gmail, outlook, Outlook,
postfix, Postfix, exim, Exim, dovecot, Dovecot,
msmtp, mutt, Mutt, thunderbird, Thunderbird,
attachment, Attachment, multipart, Multipart, Base64,
quoted_printable, DKIM, dkim, SPF, spf, dmarc, DMARC,
message_id or Message_id -- all zero, quoted or bare;
the words letters and base64 appear only exactly as
censused below -- English-letter and encoding senses
in the frontend and probes, not mail -- no tracked
mail file exists, and no tracked path carries an
email-library token besides this audit.
The byte surface here is vendored String/Bytes/Buffer
plus the vendored Unix socket surface over the SA
extern host contract; mail protocols and delivery are
the host side of the contract, deliberately.
That shape should change only deliberately, not
drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent email-library names appear nowhere in any
  tracked .ml, quoted names included;
- the words letters/base64 count exactly as censused;
- no tracked mail file, and no email-library-token
  path besides this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_email_library_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BIN_ML = ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"]
STDLIB_ML = [
    "stdlib/arg.ml", "stdlib/array.ml", "stdlib/atomic.ml",
    "stdlib/bool.ml", "stdlib/buffer.ml", "stdlib/bytes.ml",
    "stdlib/camlinternalAtomic.ml", "stdlib/camlinternalFormat.ml", "stdlib/camlinternalFormatBasics.ml",
    "stdlib/char.ml", "stdlib/condition.ml", "stdlib/ephemeron.ml",
    "stdlib/event.ml", "stdlib/filename.ml", "stdlib/format.ml",
    "stdlib/fun.ml", "stdlib/hashtbl.ml", "stdlib/in_channel.ml",
    "stdlib/int.ml", "stdlib/list.ml", "stdlib/map.ml",
    "stdlib/marshal.ml", "stdlib/mutex.ml", "stdlib/obj.ml",
    "stdlib/option.ml", "stdlib/out_channel.ml", "stdlib/printexc.ml",
    "stdlib/printf.ml", "stdlib/queue.ml", "stdlib/random.ml",
    "stdlib/result.ml", "stdlib/scanf.ml", "stdlib/semaphore.ml",
    "stdlib/seq.ml", "stdlib/set.ml", "stdlib/stack.ml",
    "stdlib/string.ml", "stdlib/thread.ml", "stdlib/uchar.ml",
    "stdlib/unix.ml", "stdlib/weak.ml",
]

ZERO_WORDS = ["Letters", "mrmime", "Mrmime", "emile",
              "Emile", "colombe", "Colombe", "sendmail",
              "Sendmail", "smtp", "SMTP", "Smtp", "imap",
              "IMAP", "Imap", "pop3", "POP3", "mime",
              "MIME", "Mime", "email", "Email", "EMAIL",
              "mail", "Mail", "mailbox", "Mailbox",
              "inbox", "Inbox", "gmail", "Gmail",
              "outlook", "Outlook", "postfix", "Postfix",
              "exim", "Exim", "dovecot", "Dovecot",
              "msmtp", "mutt", "Mutt", "thunderbird",
              "Thunderbird", "attachment", "Attachment",
              "multipart", "Multipart", "Base64",
              "quoted_printable", "DKIM", "dkim", "SPF",
              "spf", "dmarc", "DMARC", "message_id",
              "Message_id"]
QUOTED_ZERO = ['"email"', '"smtp"', '"imap"', '"mime"',
               '"mrmime"', '"letters"', '"sendmail"',
               '"mailbox"']
WORD_COUNTS = {'base64': {'bin/main.ml': 5},
 'letters': {'bin/dce.ml': 1,
             'bin/main.ml': 1,
             'examples/strings.ml': 1,
             'test/corpus/61_lazy_patterns.ml': 1,
             'test/threads/16_channels_concurrent.ml': 4}}
SELF = "scripts/ocaml_email_library_surface_audit.py"


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
stdlib_ml = sorted(p for p in tracked
                   if p.startswith("stdlib/")
                   and p.endswith(".ml"))
check("vendored stdlib .ml set exactly as censused",
      stdlib_ml == STDLIB_ML, str(stdlib_ml))
all_ml = [p for p in tracked if p.endswith(".ml")]
texts = {p: read_text(p) for p in all_ml}
zero_hits = collections.Counter()
for word in ZERO_WORDS:
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + word] += n
check("absent email-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent email-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_COUNTS.items()):
    counts = {}
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            counts[p] = n
    check("word count %s exactly as censused" % word,
          counts == expected, str(counts))
mail_files = sorted(
    p for p in tracked
    if re.search(r"\.(eml|mbox|msg|pst|ost)$", p.lower()))
check("no tracked mail file", not mail_files,
      str(mail_files))
paths = sorted(
    p for p in tracked
    if re.search(r"email|smtp|imap|mime|mrmime|email_library", p.lower())
    and p != SELF)
check("no tracked email-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
