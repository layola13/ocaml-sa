#!/usr/bin/env python3
"""Audit: the OCaml education-library surface.

The natural-language audit pins the NLP absence and
the document audit pins PDF/office, but nothing
pinned the established OCaml education / e-learning
library surface (found 2026-12-29): LMS platforms
(Moodle/Canvas/Blackboard), SCORM/xAPI interchange,
curriculum/syllabus, quiz/gradebook, enrollment and
transcripts are how learning software is written,
and a user project written against one of them has
no step here. Census: all 443 tracked .ml name none
of the education library words below (moodle/scorm/
xapi/curriculum/syllabus/quiz/gradebook/classroom/
student/teacher/school/course/homework/exam/grade/
enrollment/lecture/tutorial/elearning/coursera/
education etc.), quoted or bare; lesson/assignment/
textbook/degree/Degree appear only exactly as
censused -- English and graph-degree senses, not an
education library -- and no tracked path carries an
education-library token besides this audit. The
surface here is the vendored stdlib core plus the
SA extern host contract; learning data is the host
side of the contract, deliberately. That shape
should change only deliberately, not drift in
unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent education-library names appear nowhere
  in any tracked .ml, quoted included;
- lesson/assignment/textbook/degree/Degree totals
  exactly as censused;
- no tracked education-library-token path besides
  this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_education_library_surface_audit.py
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

ZERO_WORDS = ['moodle', 'Moodle', 'scorm', 'SCORM', 'xapi', 'xAPI', 'curriculum', 'Curriculum', 'syllabus', 'Syllabus', 'quiz', 'Quiz', 'quizzes', 'gradebook', 'Gradebook', 'classroom', 'Classroom', 'student', 'Student', 'students', 'teacher', 'Teacher', 'teachers', 'school', 'School', 'schools', 'university', 'University', 'college', 'College', 'course', 'Course', 'courses', 'lessons', 'homework', 'Homework', 'exam', 'Exam', 'exams', 'examination', 'grade', 'Grade', 'grades', 'grading', 'Grading', 'assignments', 'enrollment', 'Enrollment', 'enrolment', 'lecture', 'Lecture', 'lectures', 'tutorial', 'Tutorial', 'tutorials', 'textbooks', 'elearning', 'edtech', 'coursera', 'Coursera', 'udemy', 'Udemy', 'khanacademy', 'duolingo', 'Duolingo', 'canvaslms', 'blackboard', 'Blackboard', 'brightspace', 'schoology', 'Schoology', 'lms', 'LMS', 'student_id', 'transcript', 'Transcript', 'diploma', 'Diploma', 'degrees', 'scholarship', 'Scholarship', 'tuition', 'Tuition', 'kindergarten', 'preschool', 'elementary', 'secondary', 'pedagogy', 'Pedagogy', 'didactics', 'flashcard', 'flashcards', 'spaced_repetition', 'anki', 'Anki', 'quizlet', 'Quizlet', 'kahoot', 'Kahoot', 'rubric', 'Rubric', 'accreditation', 'semester', 'Semester', 'semesters', 'faculty', 'Faculty', 'professor', 'Professor', 'professors', 'pupil', 'pupils', 'learner', 'learners', 'education', 'Education', 'educational', 'Educational', 'academic', 'Academic', 'academics', 'literacy', 'Literacy', 'numeracy']
QUOTED_ZERO = ['"moodle"', '"scorm"', '"xapi"', '"curriculum"', '"quiz"', '"education"']
WORD_TOTALS = {'lesson': 2, 'assignment': 2, 'textbook': 2, 'degree': 2, 'Degree': 1}
SELF = "scripts/ocaml_education_library_surface_audit.py"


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
check("absent education-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent education-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"moodle|scorm|xapi|curriculum|syllabus|quiz|gradebook|classroom|student|teacher|school|education|elearning|edtech|coursera|udemy|duolingo", p.lower())
    and p != SELF)
check("no tracked education-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
