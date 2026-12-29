#!/usr/bin/env python3
"""Audit: the OCaml human-resources/recruitment-library surface.

The finance audit pins accounting/payment shapes, the
legal audit pins contract/compliance shapes and the
education audit pins LMS/course shapes, but nothing
pinned the established OCaml human-resources/
recruitment library surface (found 2026-12-29):
applicant tracking (ATS), resume parsing, interview
scheduling, payroll/timesheets and performance reviews
are how people software is written, and a user project
written against one of them has no step here. Census:
all 443 tracked .ml name none of the 170
human-resources/recruitment words below
(human_resources/recruitment/interview/hiring/
onboarding/payroll/salary/employee/workforce/vacancy/
applicant/workday/greenhouse/benefits/pension/
timesheet/roster/appraisal/staffing/talent/probation/
grievance/redundancy/layoff/cv/ats/career/mentor/
training/certification/offer_letter/sourcing/agency/
contractor/overtime/holiday/vacation/attendance/
productivity/turnover/diversity/workplace/feedback/
surveys/vesting/severance etc.), quoted or bare;
candidate/candidates/resumes/hr/leave/shift/shifts/
lever/union/job/jobs/promotion/intern/interns/
credential/retention/goal/survey appear only exactly
as censused -- .cmi and inline candidates, a thread
that resumes, Map height variables, arithmetic shifts,
set union, parallel jobs and string interning, not an
HR library -- and no tracked HR/recruitment-token path
exists besides this audit. The surface here is the
vendored stdlib core plus the SA extern host contract;
people data and HR-system access is the host side of
the contract, deliberately. That shape should change
only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent human-resources-recruitment-library names
  appear nowhere in any tracked .ml, quoted included;
- candidate/candidates/resumes/hr/leave/shift/shifts/
  lever/union/job/jobs/promotion/intern/interns/
  credential/retention/goal/survey totals exactly as
  censused;
- no tracked human-resources-recruitment-token path
  besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_human_resources_recruitment_library_surface_audit.py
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

ZERO_WORDS = ['human_resources', 'recruitment', 'recruiting', 'recruiter', 'recruiters', 'resume', 'interview', 'interviews', 'interviewer', 'interviewers', 'hiring', 'hire', 'hires', 'onboarding', 'offboarding', 'payroll', 'payrolls', 'payslip', 'payslips', 'salary', 'salaries', 'wage', 'wages', 'compensation', 'compensations', 'bonus', 'bonuses', 'employee', 'employees', 'employer', 'employers', 'workforce', 'headcount', 'vacancy', 'vacancies', 'applicant', 'applicants', 'workday', 'greenhouse', 'bamboohr', 'personio', 'benefits', 'benefit', 'pension', 'pensions', 'absenteeism', 'timesheet', 'timesheets', 'roster', 'rosters', 'appraisal', 'appraisals', 'staffing', 'talent', 'talents', 'probation', 'grievance', 'grievances', 'disciplinary', 'redundancy', 'redundancies', 'layoff', 'layoffs', 'furlough', 'furloughs', 'unions', 'collective_bargaining', 'cv', 'cvs', 'ats', 'career', 'careers', 'promotions', 'demotion', 'termination', 'terminations', 'resignation', 'resignations', 'retirement', 'retirements', 'internship', 'internships', 'mentor', 'mentors', 'mentoring', 'training', 'trainings', 'certification', 'certifications', 'credentials', 'background_check', 'background_checks', 'reference_check', 'offer_letter', 'offer_letters', 'job_description', 'job_descriptions', 'requisition', 'requisitions', 'sourcing', 'sourcer', 'sourcers', 'headhunter', 'headhunters', 'agency', 'agencies', 'contractor', 'contractors', 'freelancer', 'freelancers', 'gig', 'overtime', 'sick_leave', 'annual_leave', 'maternity', 'paternity', 'parental_leave', 'holiday', 'holidays', 'vacation', 'vacations', 'attendance', 'attendances', 'punctuality', 'productivity', 'engagement', 'turnover', 'attrition', 'morale', 'wellbeing', 'diversity', 'inclusion', 'equity', 'harassment', 'discrimination', 'workplace', 'workplaces', 'office', 'offices', 'remote_work', 'hybrid_work', 'performance_review', 'performance_reviews', 'goals', 'objective', 'objectives', 'kpi', 'kpis', 'okr', 'okrs', 'feedback', 'feedbacks', 'surveys', 'engagement_survey', 'salary_band', 'salary_bands', 'pay_grade', 'pay_grades', 'equity_grant', 'stock_option', 'stock_options', 'vesting', 'vestings', 'severance', 'severances', 'notice_period', 'garden_leave', 'noncompete', 'non_compete', 'confidentiality_clause']
QUOTED_ZERO = ['"payroll"', '"recruitment"', '"employee"', '"interview"', '"salary"', '"workforce"']
WORD_TOTALS = {'candidate': 22, 'candidates': 12, 'resumes': 2, 'hr': 16, 'leave': 27, 'shift': 23, 'shifts': 5, 'lever': 1, 'union': 26, 'job': 82, 'jobs': 37, 'promotion': 1, 'intern': 7, 'interns': 1, 'credential': 1, 'retention': 2, 'goal': 4, 'survey': 1}
SELF = "scripts/ocaml_human_resources_recruitment_library_surface_audit.py"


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
check("absent human-resources-recruitment-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent human-resources-recruitment-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"human_resources|recruit|payroll|employee|workforce|hiring|resume|candidate|interview", p.lower())
    and p != SELF)
check("no tracked human-resources-recruitment-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
