#!/usr/bin/env python3
"""Audit: the OCaml marketing-library surface.

The retail audit pins e-commerce/cart, the finance audit
pins transactions/accounting and the email audit pins
mail protocols, but nothing pinned the established OCaml
marketing/advertising library surface (found
2026-12-29): campaigns/SEO/CRM, HubSpot/Salesforce/
Mailchimp audiences and conversion-funnel analytics are
how marketing software is written, and a user project
written against one of them has no step here. Census:
all 443 tracked .ml name none of the marketing-library
words below (marketing/advertising/campaign/seo/crm/
hubspot/salesforce/mailchimp/newsletter/subscriber/
engagement/funnel/prospect/branding/influencer/
affiliate/analytics/mixpanel/amplitude/impression/
banner/adwords/retargeting/utm/cpc/cpm/ctr etc.),
quoted or bare; sem/audience/conversion/lead/leads/
segment/churn/retention/funnels appear only exactly as
censused -- compiler/runtime senses (semaphore
abbreviation, code conversion, segment/churn of the
heap), not a marketing library -- and no tracked path
carries a marketing token besides this audit. The
surface here is the vendored stdlib core plus the SA
extern host contract; campaign and audience data is
the host side of the contract, deliberately. That
shape should change only deliberately, not drift in
unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent marketing-library names appear nowhere in
  any tracked .ml, quoted included;
- sem/audience/conversion/lead/leads/segment/churn/
  retention/funnels totals exactly as censused;
- no tracked marketing-token path besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_marketing_library_surface_audit.py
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

ZERO_WORDS = ['marketing', 'advertisement', 'advertising', 'campaign', 'campaigns', 'seo', 'crm', 'hubspot', 'HubSpot', 'salesforce', 'Salesforce', 'mailchimp', 'Mailchimp', 'newsletter', 'newsletters', 'subscriber', 'subscribers', 'engagement', 'funnel', 'prospect', 'prospects', 'branding', 'influencer', 'influencers', 'affiliate', 'affiliates', 'referral', 'referrals', 'analytics', 'google_analytics', 'mixpanel', 'Mixpanel', 'amplitude', 'Amplitude', 'click_through', 'impression', 'impressions', 'banner', 'banners', 'adwords', 'AdWords', 'meta_ads', 'facebook_ads', 'instagram', 'Instagram', 'twitter', 'Twitter', 'linkedin', 'LinkedIn', 'tiktok', 'TikTok', 'youtube', 'YouTube', 'podcast', 'podcasts', 'webinar', 'webinars', 'landing_page', 'ab_test', 'onboarding', 'drip', 'email_marketing', 'content_marketing', 'growth_hacking', 'viral', 'kpi', 'roi', 'cpc', 'cpm', 'ctr', 'utm', 'retargeting', 'remarketing', 'tracking_pixel', 'conversion_rate', 'open_rate', 'bounce_rate', 'unsubscribe', 'unsubscribes', 'marketeer', 'marketer', 'marketers', 'copywriting', 'seo_audit', 'keyword_research', 'backlink', 'backlinks', 'domain_authority', 'serp', 'google_ads', 'bing_ads', 'linkedin_ads', 'snapchat', 'pinterest', 'reddit_ads', 'programmatic', 'dsp', 'ssp', 'ad_exchange', 'ad_network', 'demand_side', 'supply_side', 'header_bidding', 'viewability', 'fraud_detection', 'brand_safety', 'audience_segment', 'lookalike', 'custom_audience', 'lead_generation', 'lead_scoring', 'marketing_automation', 'customer_journey', 'touchpoint', 'attribution', 'multi_touch', 'first_click', 'last_click']
QUOTED_ZERO = ['"marketing"', '"campaign"', '"hubspot"', '"salesforce"', '"mailchimp"', '"newsletter"']
WORD_TOTALS = {'sem': 7, 'audience': 1, 'conversion': 45, 'lead': 3, 'leads': 5, 'segment': 62, 'churn': 153, 'retention': 2, 'funnels': 1}
SELF = "scripts/ocaml_marketing_library_surface_audit.py"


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
check("absent marketing-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent marketing-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"marketing|advertising|campaign|hubspot|salesforce|mailchimp", p.lower())
    and p != SELF)
check("no tracked marketing-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
