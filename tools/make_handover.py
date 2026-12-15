#!/usr/bin/env python3
"""Generate the handover prompt that starts a fresh conversation on a course. Run it only when the learner asks.

  make_handover.py --kit-path "<kit folder as the learner's computer names it>"
                   --course-path "<course folder as the learner's computer names it>" [--course DIR] [--note "..."]

Writes <course>/HANDOVER.md and prints it. Everything in it comes from course.json, progress.md and syllabus.md at
this moment, so it is always current; nothing is remembered from the conversation except the optional --note
(use it for work in flight: a half-written lesson, a question waiting for an answer).
The two paths are written as the learner gave them (for example D:\\repo\\course-kit), because the new conversation
must ask for access to exactly those folders.
"""
import argparse
import datetime as dt
import re
import sys
from pathlib import Path

from kit import KIT_VERSION, Course, git_state, read_norm


def section(text, heading):
    m = re.search(r"^## " + re.escape(heading) + r"[^\n]*\n(.*?)(?=^## |\Z)", text, flags=re.M | re.S)
    return m.group(1).strip() if m else ""


def plan_approved(syllabus):
    """True when syllabus.md records the Phase 0 approval.

    The template's line is "Status: draft, not yet approved." and the approval gate replaces it with
    "Status: Approved <date>". Only a status that BEGINS with "approved" counts, because the draft line itself
    contains the word. A "## Status" section is accepted too, judged by its first line.
    """
    m = re.search(r"^Status:[ \t]*(.*)$", syllabus, flags=re.M)
    status = m.group(1) if m else (section(syllabus, "Status").split("\n", 1)[0])
    return re.sub(r"^[\s*_]+", "", status).lower().startswith("approved")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kit-path", required=True)
    ap.add_argument("--course-path", required=True)
    ap.add_argument("--course", default=None)
    ap.add_argument("--note", default="")
    a = ap.parse_args()
    root = Path(a.course) if a.course else Path.cwd()
    course = Course(root)
    cfg = course.cfg
    progress = read_norm(root / "progress.md")
    nxt = re.search(r"^- Next: (.*)$", progress, flags=re.M)
    nxt = nxt.group(1).strip() if nxt else "(not recorded; read progress.md)"
    done = len(re.findall(r"^- \[x\] ", progress, flags=re.M))
    syllabus = read_norm(root / "syllabus.md")
    order = section(syllabus, "Delivery order") or "(see syllabus.md)"
    approved = plan_approved(syllabus) or done > 0
    pins = course.pins
    pin_lines = []
    for key, src in course.sources.items():
        if src["kind"] == "git":
            p = pins["sources"].get(key, {})
            pin_lines.append(f"  - `{key}` ({src.get('role', 'dependency')}): {src['url']} at `{p.get('tag') or 'commit'}` ({p.get('commit')})")
        else:
            pin_lines.append(f"  - `{key}` (files): `{src.get('dir', key)}`")
    fresh = cfg.get("freshness", {})
    threads = section(progress, "Open threads")
    state = git_state(root)
    history = (f"The course folder is a git repository; last commit `{state[0]}`"
               + (f", with {state[1]} uncommitted path(s) (work in flight)" if state[1] else "") + "."
               if state else "The course folder is not a git repository yet: ask me before running new_course.py --git-only.")
    out = f"""You are continuing a long-running course: "{cfg['course']['title']}". Lessons are delivered one at a time as Markdown files. The course's whole memory is in files on my computer; treat them as the source of truth and do not rely on anything else.

Generated {dt.date.today().isoformat()} by make_handover.py (kit {KIT_VERSION}). State at that moment: {done} lesson(s) delivered; next is **{nxt}**.

## 1. Folders (ask me once for access if they are not connected)
- The kit: `{a.kit_path}` (rules and tools, shared by all courses)
- The course: `{a.course_path}` (this course's memory, sources and lessons)

## 2. Read before doing anything
- `{a.kit_path}` -> `TUTOR.md`, in full: the standing rules, the lesson format, the per-lesson pipeline, the patterns and diagram requirements.
- `{a.kit_path}` -> `LESSONS-LEARNED.md`: problems already solved; do not rediscover them.
- `{a.course_path}` -> `COURSE.md` (learner profile, scope, course-specific rules), `course.json` (sources, pins, packages, hosts), `syllabus.md` (delivery order and the entry of the next lesson), `progress.md` (decisions, known differences, workflow notes, open threads, the "Next:" line).
- The catalog items of the next lesson: `python tools/coverage_check.py --list <lesson-id>` (run from the kit, with `--course`).
- **Never open earlier lessons** (`lessons/`, `lesson-src/`). I have studied them. New lessons name what they build on by id and title from syllabus.md. The one exception: a draft of the lesson named above (`lesson-src/<its id>-*.src.md`, `<its id>.record.json`) left by an interrupted turn; read it and decide whether to continue or replace it.
- Batch independent reads: open these files, and run the `--list` and preflight, in one step rather than one after another.

## 3. Start of every turn
Run `python "{a.kit_path}/tools/preflight.py" --course "{a.course_path}"` where the tools run. If it prints STOP, report the list to me and wait: allowing hosts, installing tools and granting folder access are my job, and you must not work around them. If the sources are missing (new or reset workspace), run `stage.py` first.

## 4. What to do now
{"Deliver the lesson named above, following TUTOR.md section 8 exactly: start from new_lesson.py's skeleton, pass check_lesson.py, then record it with record_lesson.py." if approved else "Phase 0 is not finished: continue it per TUTOR.md section 7 and stop for my approval of the plan."}
After that, each time I say **"Continue"**, deliver exactly ONE next lesson in the delivery order. When I say **"handover"**, run make_handover.py with the two paths above and give me its output.

Delivery order:
{order}

## 5. Pins and sources (pin set `{pins['name']}`)
{chr(10).join(pin_lines)}
- Freshness: check {fresh.get('kind', 'the package feed')} `{fresh.get('package', '')}` each lesson (preflight does it). Pinned release: {fresh.get('pinned', pins['name'])}. If a newer release exists, stop and tell me.
- Hosts the tools must reach: {', '.join(cfg.get('hosts', [])) or '(none listed)'}

## 6. Non-negotiables (details in TUTOR.md)
- Code is quoted verbatim from the pinned sources with `@@QUOTE`; anything else is compile-checked illustrative code with the exact label. Every citation's sentence names, in backticks, a member that occurs in the cited lines.
- Never edit files under `_sources/`; they are checked out at the pins, and preflight stops if they move or change.
- No web for the technology's content; the local mirrors are the sources. The package feed is the only exception.
- Every pattern is taught where it appears, with the diagram levels of TUTOR.md section 9; `check_lesson.py` must pass before a lesson is delivered.
- The deliverable is the lesson's `.md` file, complete in itself. Chat reply after each lesson: a short note only (coverage, new defects, what is next).
- History: {history} `record_lesson.py` commits each recorded lesson; commit other work with `commit.py -m "..."` (TUTOR.md section 7). Never rewrite history; restore an earlier state only when I ask.
"""
    if threads:
        out += f"\n## 7. Open threads (from progress.md)\n{threads}\n"
    if a.note:
        out += f"\n## 8. Work in flight\n{a.note}\n"
    out += "\nStart now: read the files, run preflight, then do section 4.\n"
    (root / "HANDOVER.md").write_text(out, encoding="utf-8", newline="\n")
    # Handle Windows console encoding
    try:
        sys.stdout.write(out)
    except UnicodeEncodeError:
        sys.stdout.buffer.write(out.encode('utf-8', errors='replace'))


if __name__ == "__main__":
    main()
