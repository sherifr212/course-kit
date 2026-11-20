#!/usr/bin/env python3
"""Check a lesson against the course's coverage catalog (catalog.md).

  coverage_check.py <lesson-id> <lesson.md> [--course DIR]
  coverage_check.py --list <lesson-id>        items assigned to a lesson (OWN = teach fully, USE = apply and link back)
  coverage_check.py --summary                 items per lesson, items with no lesson, lessons not in the syllabus

Catalog headings (machine format, do not change):
    ### B01 · Title — lesson P04, L02          #### B01.G3 · Title — lesson P04
The first lesson id is the owner. A lesson covers an item by containing the marker  <!-- cat: B01.G3 -->.
Fails (exit 1) when an assigned item has no marker, a marker names an unknown id, or the lesson has fewer
diagrams (```mermaid blocks plus images under media/) than the items it owns (one diagram per owned item at least).
"""
import re
import sys

from kit import Course, pop_course_arg, read_norm

ID = r"[A-Z]{1,2}\d{2}(?:\.G\d+)?"
HEAD = re.compile(r"^#{3,4} (" + ID + r") · (.+?) — lessons? ([A-Za-z0-9, ]+)$")
UNASSIGNED = re.compile(r"^#{3,4} (" + ID + r") · (.+?)$")


def load(course):
    path = course.root / course.cfg.get("catalog", "catalog.md")
    items, loose = [], []
    for line in read_norm(path).split("\n"):
        m = HEAD.match(line)
        if m:
            items.append((m.group(1), m.group(2), [x.strip() for x in m.group(3).split(",") if x.strip()]))
        elif UNASSIGNED.match(line):
            loose.append(UNASSIGNED.match(line).group(1))
    return items, loose


def main():
    argv = sys.argv[1:]
    course = Course(pop_course_arg(argv))
    if not argv:
        sys.exit(__doc__)
    items, loose = load(course)
    ids = {i for i, _, _ in items}
    if argv[0] == "--summary":
        per = {}
        for i, _, ls in items:
            for k, l in enumerate(ls):
                per.setdefault(l, []).append(i + ("*" if k == 0 else ""))
        for l in sorted(per):
            print(f"{l}: {len(per[l])} items ({sum(1 for x in per[l] if x.endswith('*'))} owned)  " + " ".join(per[l]))
        print(f"\n{len(items)} catalog items; {len(loose)} without a lesson: {' '.join(loose) or '-'}")
        dup = sorted({i for i in ids if sum(1 for j, _, _ in items if j == i) > 1})
        if dup:
            print("DUPLICATE ids:", " ".join(dup))
        sys.exit(1 if loose or dup else 0)
    if argv[0] == "--list" and len(argv) == 2:
        for i, t, ls in items:
            if argv[1] in ls:
                print(f"{'OWN ' if ls[0] == argv[1] else 'USE '} {i} · {t}")
        return
    if len(argv) != 2:
        sys.exit(__doc__)
    lid, path = argv
    text = read_norm(path)
    marks = set(re.findall(r"<!--\s*cat:\s*(" + ID + r")\s*-->", text))
    owned = [i for i, _, ls in items if ls and ls[0] == lid]
    assigned = [i for i, _, ls in items if lid in ls]
    missing = [i for i in assigned if i not in marks]
    unknown = sorted(marks - ids)
    diagrams = len(re.findall(r"^```mermaid", text, flags=re.M)) + len(re.findall(r"\]\((?:\./)?media/", text))
    print(f"{lid}: {len(assigned)} assigned ({len(owned)} owned), {len(assigned) - len(missing)} marked, "
          f"{diagrams} diagrams (need >= {len(owned)})")
    for i in missing:
        print("  MISSING marker:", i)
    for i in unknown:
        print("  UNKNOWN id in marker (add the item to the catalog first):", i)
    ok = not missing and not unknown and diagrams >= len(owned)
    print("COVERAGE:", "OK" if ok else "FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
