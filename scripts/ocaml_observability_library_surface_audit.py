#!/usr/bin/env python3
"""Audit: the OCaml observability-library surface.

The robotics audit pins the ROS/sensor absence, the
scientific audit pins GSL/Lacaml, and the
web-framework audit pins Dream/Opium, but nothing
pinned the established OCaml observability library
surface (found 2026-12-29): Prometheus metrics,
OpenTelemetry tracing and Sentry/Datadog-style
error reporting are how OCaml services report
health, and a user project written against one of
them has no step here. Census: all 443 tracked .ml
name none of the observability library words below
(prometheus/opentelemetry/grafana/jaeger/zipkin/
sentry/datadog/splunk/syslog/flamegraph etc.),
quoted or bare; vector/histogram/profiling/perf/slo
appear only exactly as censused -- frontend and
probe senses, not an observability library -- and
no tracked path carries an observability-library
token besides this audit. The surface here is the
vendored stdlib Printexc/Format core plus the SA
extern host contract; reporting is the host side
of the contract, deliberately. That shape should
change only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent observability-library names appear
  nowhere in any tracked .ml, quoted included;
- vector/histogram/profiling/perf/slo counts
  exactly as censused;
- no tracked observability-library-token path
  besides this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_observability_library_surface_audit.py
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

ZERO_WORDS = ['prometheus', 'Prometheus', 'opentelemetry', 'OpenTelemetry', 'otel', 'OTel', 'grafana', 'Grafana', 'jaeger', 'Jaeger', 'zipkin', 'Zipkin', 'sentry', 'Sentry', 'datadog', 'Datadog', 'newrelic', 'NewRelic', 'splunk', 'Splunk', 'honeycomb', 'Honeycomb', 'lightstep', 'dynatrace', 'Dynatrace', 'appdynamics', 'AppDynamics', 'instana', 'Instana', 'kibana', 'Kibana', 'logstash', 'Logstash', 'fluentd', 'Fluentd', 'fluentbit', 'syslog', 'Syslog', 'rsyslog', 'journald', 'tracing', 'Tracing', 'tracer', 'Tracer', 'metric', 'Metric', 'metrics', 'Metrics', 'gauge', 'Gauge', 'observability', 'Observability', 'logging', 'Logging', 'logger', 'Logger', 'dashboard', 'Dashboard', 'monitoring', 'Monitoring', 'healthcheck', 'Healthcheck', 'uptime', 'Uptime', 'flamegraph', 'Flamegraph', 'pprof', 'pyroscope', 'Pyroscope', 'parca', 'Parca', 'ebpf', 'eBPF', 'bpftrace', 'strace', 'dtrace', 'kprobe', 'uprobe']
QUOTED_ZERO = ['"prometheus"', '"opentelemetry"', '"grafana"', '"jaeger"', '"sentry"', '"datadog"']
WORD_COUNTS = {'vector': {'bin/main.ml': 2, 'stdlib/unix.ml': 4}, 'histogram': {'test/corpus/76_hashtbl.ml': 2, 'test/corpus/77_random_digest.ml': 4}, 'profiling': {'bin/dce.ml': 2}, 'perf': {'bin/main.ml': 2}, 'slo': {'bin/main.ml': 2}}
SELF = "scripts/ocaml_observability_library_surface_audit.py"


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
check("absent observability-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent observability-library names nowhere in tracked .ml",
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
paths = sorted(
    p for p in tracked
    if re.search(r"prometheus|opentelemetry|grafana|jaeger|zipkin|sentry|datadog|splunk|observability|tracing|metrics|logging|syslog|flamegraph", p.lower())
    and p != SELF)
check("no tracked observability-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
