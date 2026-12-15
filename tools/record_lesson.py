#!/usr/bin/env python3
"""Record a finished lesson in the course memory (progress.md, glossary.md, catalog.md). Idempotent.

  record_lesson.py <record.json> [--course DIR] [--no-commit]

record.json (write it next to the lesson source, e.g. lesson-src/L03.record.json):
  {
    "lesson": "L03", "title": "Tools at the chat-client level",
    "next": "L04 Structured output",                 // id and title from syllabus.md; "" when the course is finished
    "note": "one sentence on what the lesson established",          // optional
    "defects": ["L03 (source): ..."],                // defects found in official material
    "behaviours": ["..."],                           // behaviour worth knowing, confirmed in source or by a run
    "workflow_notes": ["..."],                       // a new problem, its fix and how to prevent it
    "open_threads": ["..."],
    "glossary": [{"term": "...", "definition": "...", "source": "key/path/File.cs"}],
    "catalog_notes": [{"id": "B01", "note": "..."}]  // dated note appended to that catalog item
  }
What it does:
  - refuses unless .checks/<lesson>.json exists, passed, and matches the lesson file's current md5 (run check_lesson.py);
  - refuses unless progress.md "- Next:" names this lesson (one lesson per turn, in delivery order);
  - replaces "- Next: ..." with a completion line (date, counts from the check file) plus the new Next line;
  - appends the bullets under their sections, glossary rows to the table, and notes to catalog items;
  - preserves each file's line endings; running it twice changes nothing;
  - when the course is a git repository, commits the course as "<ID> <title>: lesson recorded" (lesson, source,
    record, check file and memory files together), so the state after every lesson can be restored. --no-commit skips it.
"""
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

from kit import Course, git_commit, git_repo, pop_course_arg, read_norm, write_preserving_eol


def insert_under(text, heading, bullets, stamp):
    """Append bullets at the end of the section that starts with '## heading'."""
    if not bullets:
        return text
    m = re.search(r"^## " + re.escape(heading) + r"[^\n]*\n", text, flags=re.M)
    if not m:
        sys.exit(f"progress.md has no '## {heading}' section")
    nxt = re.search(r"^## ", text[m.end():], flags=re.M)
    end = m.end() + (nxt.start() if nxt else len(text) - m.end())
    section = text[m.end():end]
    add = "".join(f"- ({stamp}) {b}\n" for b in bullets if f"({stamp}) {b}" not in section)
    if not add:
        return text
    return text[:m.end()] + section.rstrip("\n") + "\n" + add + "\n" + text[end:]


def main():
    argv = sys.argv[1:]
    commit = "--no-commit" not in argv
    argv = [x for x in argv if x != "--no-commit"]
    course = Course(pop_course_arg(argv))
    if len(argv) != 1:
        sys.exit(__doc__)
    rec = json.loads(Path(argv[0]).read_text(encoding="utf-8-sig"))
    lid, title = rec["lesson"], rec["title"]
    today = dt.date.today().isoformat()
    stamp = f"{today}, {lid}"

    chk_path = course.root / ".checks" / f"{lid}.json"
    if not chk_path.exists():
        sys.exit(f"{chk_path} is missing: run check_lesson.py {lid} <lesson.md> first")
    chk = json.loads(chk_path.read_text(encoding="utf-8"))
    lesson_file = course.root / chk["file"]
    if hashlib.md5(lesson_file.read_bytes()).hexdigest() != chk["md5"]:
        sys.exit(f"{chk['file']} changed after it was checked: run check_lesson.py again")

    p = course.root / "progress.md"
    text = read_norm(p)
    done_marker = f"- [x] {lid} "
    if done_marker not in text:
        m = re.search(r"^- Next: (.*)$", text, flags=re.M)
        if not m:
            sys.exit("progress.md has no '- Next:' line")
        if not m.group(1).strip().startswith(lid + " "):
            sys.exit(f"progress.md says Next is '{m.group(1).strip()}', not {lid}: lessons are delivered in order, one per turn")
        c = chk["counts"]
        counts = (f"{c.get('quoted_blocks', 0)} code blocks verified byte-for-byte, {c.get('compiled', 0)} illustrative blocks compile-checked"
                  f" ({c.get('run', 0)} run), {c.get('inline_claims', 0)} inline line references reviewed, catalog items "
                  f"{c.get('catalog_owned', 0)} owned of {c.get('catalog_assigned', 0)} assigned (COVERAGE: OK), {c.get('diagrams', 0)} diagrams")
        line = f"- [x] {lid} {title} — `{chk['file']}` ({today}; pins {chk['pins']}). {counts}." + (f" {rec['note']}" if rec.get("note") else "")
        nxt = f"- Next: {rec['next']}" if rec.get("next") else "- Next: (course complete)"
        text = text[:m.start()] + line + "\n" + nxt + text[m.end():]
    text = insert_under(text, "Defects found in official material", rec.get("defects", []), stamp)
    text = insert_under(text, "Behaviour to know", rec.get("behaviours", []), stamp)
    text = insert_under(text, "Workflow notes", rec.get("workflow_notes", []), stamp)
    text = insert_under(text, "Open threads", rec.get("open_threads", []), stamp)
    print("progress.md:", "updated" if write_preserving_eol(p, text) else "unchanged")

    g = course.root / "glossary.md"
    gt = read_norm(g)
    rows = "".join(f"| {r['term']} | {r['definition']} | `{r['source']}` | {lid} |\n" for r in rec.get("glossary", [])
                   if f"| {r['term']} |" not in gt)
    if rows:
        gt = gt.rstrip("\n") + "\n" + rows
    print("glossary.md:", "updated" if write_preserving_eol(g, gt) else "unchanged")

    cpath = course.root / course.cfg.get("catalog", "catalog.md")
    ct = read_norm(cpath)
    for n in rec.get("catalog_notes", []):
        note = f"*Note {stamp}:* {n['note']}"
        if note in ct:
            continue
        m = re.search(r"^#{3,4} " + re.escape(n["id"]) + r" · [^\n]*\n", ct, flags=re.M)
        if not m:
            sys.exit(f"catalog has no item {n['id']}")
        nxt = re.search(r"^(#{2,4} |---\s*$)", ct[m.end():], flags=re.M)
        end = m.end() + (nxt.start() if nxt else len(ct) - m.end())
        ct = ct[:end].rstrip("\n") + "\n" + note + "\n\n" + ct[end:]
    print(f"{cpath.name}:", "updated" if write_preserving_eol(cpath, ct) else "unchanged")
    if commit and git_repo(course.root):
        try:
            sha = git_commit(course.root, f"{lid} {title}: lesson recorded")
        except RuntimeError as e:
            sys.exit(f"recorded, but the commit failed: {e}\nFix it, then: commit.py -m \"{lid} {title}: lesson recorded\"")
        print(f"git: committed {sha}" if sha else "git: nothing to commit")
    elif commit:
        print("git: the course is not a git repository (new_course.py --git-only adds one)")


if __name__ == "__main__":
    main()
