#!/usr/bin/env python3
"""Audit: the OCaml telecommunications-library surface.

The audio audit pins codec/device shapes, the
net_time audit pins network-time shapes and the
transportation audit pins vehicle/route shapes,
but nothing pinned the established OCaml
telecommunications library surface (found
2026-12-29): telephony/VoIP/SIP, cellular radio
access, SMS/messaging, operator billing/charging
and broadband access are how comms software is
written, and a user project written against one
of them has no step here. Census: all 443 tracked
.ml name none of the 178 telecommunications words
below (telecom/telephony/voip/sip/pstn/pbx/ivr/
dtmf/voicemail/caller_id, cellular/gsm/cdma/lte/
5g/roaming/sim_card/esim/imei/imsi, sms/rcs/
text_message, base_station/cell_tower/handover,
volte/webrtc/rtp/stun/ice_candidate, sip_trunk/
did_number/number_portability/interconnect,
prepaid/postpaid/cdr/charging_system, hotspot/
tethering/modem/broadband/gpon/ftth/isp,
mimo/beamforming/mmwave/starlink, phone_number/
dialing/ringtone/missed_call etc.), quoted or
bare; mms/operator/operators/handoff/ran/network/
band/voice appear only exactly as censused --
millisecond argument names, let-operator syntax,
mutex FIFO handoff, the past tense of run and
comment prose, not a telecom library -- and no
tracked telecommunications-token path exists
besides this audit. The surface here is the
vendored stdlib core plus the SA extern host
contract; comms data and carrier/network access
is the host side of the contract, deliberately.
That shape should change only deliberately, not
drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent telecommunications-library names appear
  nowhere in any tracked .ml, quoted included;
- mms/operator/operators/handoff/ran/network/
  band/voice totals exactly as censused;
- no tracked telecommunications-token path
  besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_telecommunications_library_surface_audit.py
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

ZERO_WORDS = ['telecom', 'telecommunications', 'telephony', 'telephone', 'telephones', 'voip', 'sip', 'pstn', 'pbx', 'ivr', 'dtmf', 'dialtone', 'dial_tone', 'voicemail', 'caller_id', 'call_forwarding', 'call_waiting', 'conference_call', 'video_call', 'cellular', 'mobile_network', 'gsm', 'cdma', 'lte', 'nr_5g', '5g', '4g', '3g', 'roaming', 'sim_card', 'esim', 'imei', 'imsi', 'msisdn', 'sms', 'rcs', 'text_message', 'texting', 'carrier_network', 'base_station', 'cell_tower', 'small_cell', 'femtocell', 'macrocell', 'handover', 'spectrum_band', 'radio_access', 'core_network', 'epc', 'ngc', 'amf', 'smf', 'upf', 'gnb', 'enb', 'volte', 'vowifi', 'wifi_calling', 'ott_messaging', 'whatsapp', 'telegram', 'signal_messenger', 'wechat', 'facetime', 'zoom_call', 'teams_call', 'webrtc', 'rtp', 'rtcp', 'srtp', 'stun', 'turn_server', 'ice_candidate', 'jitter_buffer', 'echo_cancellation', 'noise_suppression', 'codec_negotiation', 'transcoding', 'sip_trunk', 'did_number', 'toll_free', 'premium_rate', 'number_portability', 'porting_in', 'interconnect', 'termination_rate', 'origination', 'wholesale_voice', 'retail_voice', 'prepaid', 'postpaid', 'billing_system', 'rating_engine', 'charging_system', 'mediation', 'cdr', 'call_detail_record', 'data_usage', 'data_cap', 'throttling', 'fair_usage', 'unlimited_plan', 'family_plan', 'shared_data', 'hotspot', 'tethering', 'dongle', 'modem', 'router_firmware', 'broadband', 'fiber_optic', 'dsl', 'cable_modem', 'docsis', 'gpon', 'ftth', 'fttx', 'isp', 'bandwidth_mbps', 'download_speed', 'upload_speed', 'latency_ms', 'ping_ms', 'packet_loss', 'network_jitter', 'qos_class', 'traffic_shaping', 'deep_packet_inspection', 'dpi', 'lawful_intercept', 'calea', 'emergency_call', 'e911', 'location_based_services', 'lbs', 'cell_id', 'tower_dump', 'stingray', 'imsi_catcher', 'femto', 'picocell', 'distributed_antenna', 'das', 'repeater', 'signal_booster', 'antenna_gain', 'mimo', 'beamforming', 'massive_mimo', 'carrier_aggregation', 'channel_bandwidth', 'frequency_band', 'band_n78', 'mmwave', 'sub6ghz', 'c_band', 'ku_band', 'ka_band', 'satellite_phone', 'iridium', 'starlink', 'phone_number', 'phone_numbers', 'dialing', 'dialer', 'ringtone', 'ringing', 'busy_signal', 'busy_tone', 'call_log', 'missed_call', 'answered_call', 'dropped_call', 'call_quality', 'mos_score', 'pesq', 'polqa', 'e_model']
QUOTED_ZERO = ['"telecom"', '"telephony"', '"voip"', '"cellular"', '"roaming"', '"broadband"']
WORD_TOTALS = {'mms': 2, 'operator': 12, 'operators': 7, 'handoff': 1, 'ran': 59, 'network': 1, 'band': 1, 'voice': 1}
SELF = "scripts/ocaml_telecommunications_library_surface_audit.py"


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
check("absent telecommunications-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent telecommunications-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"telecom|telephony|voip|cellular|roaming|broadband|webrtc|starlink", p.lower())
    and p != SELF)
check("no tracked telecommunications-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
