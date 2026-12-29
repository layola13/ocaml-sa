#!/usr/bin/env python3
"""Audit: the OCaml cybersecurity library surface.

No earlier audit pinned the established cybersecurity
library surface (found 2026-12-29): intrusion
detection, vulnerability scanning, SIEM/SOAR, threat
intelligence and digital forensics are how security
operations software is written, and a user project
written against one of them has no step here; the
crypto audit pins cryptographic primitives and
observability pins telemetry, neither pins the
security-operations surface. Census: all 443 tracked
.ml name none of the 158 cybersecurity words below
(cybersecurity/infosec/siem/soar/edr/xdr/
intrusion_detection/firewall/antivirus/malware/
ransomware/phishing/cve/cvss/owasp/pentest/
threat_intelligence/yara/snort/suricata/zeek/
splunk/crowdstrike/clamav/virustotal/honeypot/dlp/
zero_trust/soc/incident_response/digital_forensics/
chain_of_custody/audit_trail/iso_27001/pci_dss/
password_manager/secrets_management/credential_stuffing/
brute_force/bot_detection/modsecurity/fail2ban/
wazuh/osquery/wireshark/tcpdump/nmap/metasploit/
nessus/tenable/openvas/sqlmap/hashcat/exploit/
shellcode/rootkit/keylogger/trojan/backdoor/botnet/
lateral_movement/privilege_escalation/exfiltration/
data_breach/attack_surface/phishing_simulation/
security/virus/worm/sandbox/forensic/compliance/
breach/attack/threat/vulnerability/incident/password/
authentication/authorization/encryption/decryption/
certificate etc.), quoted or bare; the ambiguous
words appear only exactly as censused -- ids only
compiler identifier sets, sentinel only sentinel
values, payload only value/record payload fields,
audit/credential/secret/cookie only compiler and
vendored senses -- and no tracked cybersecurity-token
path exists besides this audit. The surface here is
the vendored stdlib core plus the SA extern host
contract; security tooling is the host side of the
contract, deliberately. That shape should change
only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent cybersecurity-library names appear nowhere
  in any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked cybersecurity-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_cybersecurity_library_surface_audit.py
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

ZERO_WORDS = ['cybersecurity', 'cyber_security', 'infosec', 'siem', 'soar', 'edr', 'xdr', 'ndr', 'ips', 'intrusion_detection', 'intrusion_prevention', 'firewall', 'waf', 'antivirus', 'antimalware', 'malware', 'ransomware', 'phishing', 'spear_phishing', 'vishing', 'smishing', 'vulnerability_scanner', 'vulnerability_management', 'cve', 'cvss', 'owasp', 'penetration_testing', 'pentest', 'red_team', 'blue_team', 'purple_team', 'threat_intelligence', 'threat_hunting', 'threat_modeling', 'mitre_attck', 'sigma_rule', 'yara', 'snort', 'suricata', 'zeek', 'splunk', 'crowdstrike', 'carbon_black', 'sophos', 'mcafee', 'norton', 'kaspersky', 'clamav', 'virustotal', 'sandboxing', 'honeypot', 'honeynet', 'deception_technology', 'dlp', 'data_loss_prevention', 'casb', 'sase', 'zero_trust', 'ztna', 'microsegmentation', 'soc', 'security_operations', 'incident_response', 'digital_forensics', 'forensics', 'chain_of_custody', 'disk_imaging', 'memory_forensics', 'log_analysis', 'audit_trail', 'compliance_scanner', 'cis_benchmark', 'nist_csf', 'iso_27001', 'pci_dss', 'gdpr', 'hipaa_soc2', 'password_manager', 'vault', 'hashicorp_vault', 'secrets_management', 'credential_stuffing', 'brute_force', 'account_takeover', 'bot_detection', 'captcha_recaptcha', 'waf_rule', 'modsecurity', 'fail2ban', 'ossec', 'wazuh', 'osquery', 'velociraptor', 'volatility', 'autopsy', 'sleuthkit', 'wireshark', 'tcpdump', 'nmap', 'masscan', 'metasploit', 'burp_suite', 'nessus', 'qualys', 'rapid7', 'tenable', 'openvas', 'nikto', 'sqlmap', 'hydra', 'john_the_ripper', 'hashcat', 'aircrack', 'exploit', 'exploitdb', 'shellcode', 'rootkit', 'keylogger', 'trojan', 'backdoor', 'botnet', 'command_and_control', 'c2_server', 'lateral_movement', 'privilege_escalation', 'persistence_mechanism', 'defense_evasion', 'exfiltration', 'data_breach', 'breach_notification', 'security_posture', 'attack_surface', 'shadow_it', 'phishing_simulation', 'security_awareness', 'training_platform', 'gophish', 'knowbe4', 'dark_web_monitoring', 'brand_protection', 'takedown_service', 'security', 'virus', 'worm', 'sandbox', 'forensic', 'compliance', 'breach', 'attack', 'threat', 'vulnerability', 'incident', 'password', 'authentication', 'authorization', 'encryption', 'decryption', 'certificate']
QUOTED_ZERO = ['"cybersecurity"', '"infosec"', '"siem"', '"malware"', '"phishing"', '"pentest"']
WORD_TOTALS = {'audit': 17, 'cookie': 2, 'credential': 1, 'ids': 49, 'payload': 30, 'secret': 14, 'sentinel': 31}
SELF = "scripts/ocaml_cybersecurity_library_surface_audit.py"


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
check("absent cybersecurity-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent cybersecurity-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"cyber|infosec|siem|malware|phishing|forensic|pentest", p.lower())
    and p != SELF)
check("no tracked cybersecurity-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
