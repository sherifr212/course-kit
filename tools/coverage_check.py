#!/usr/bin/env python3
"""Check a lesson against the course's coverage catalog (catalog.md).

  coverage_check.py <lesson-id> <lesson.md> [--course DIR]
  coverage_check.py --list <lesson-id>        items assigned to a lesson (OWN = teach fully, USE = apply and link back)
  coverage_check.py --summary                 items per lesson, items with no lesson, lessons not in the syllabus,
                                              every syllabus entry whose "Catalog duties" disagree with the catalog, and
                                              every coverage unit (course.json "coverage_units", e.g. each sample folder)
                                              that is not skipped and that no assigned item of its kind names as an anchor
  coverage_check.py --units                   every candidate unit: teach (with the item that names it) or skip (with the
                                              reason from course.json coverage_units "skip")

Catalog headings (machine format, do not change):
    ### B01 · Title — lesson P04, L02          #### B01.G3 · Title — lesson P04
The first lesson id is the owner. A lesson covers an item by containing the marker  <!-- cat: B01.G3 -->.
Fails (exit 1) when an assigned item has no marker, a marker names an unknown id, the lesson has fewer
diagrams (```mermaid blocks plus images under media/) than the items it owns (one diagram per owned item at least),
or the lesson's syllabus entry disagrees with the catalog. The syllabus entry must carry the line
    - Catalog duties: OWN B01, D02; USE E01          (write "none" for an empty side)
and OWN/USE must equal what the catalog headings say. Listing B01 covers its usage groups B01.Gn of the same role.
"""
import re
import sys

from kit import Course, pop_course_arg, read_norm

ID = r"[A-Z]{1,2}\d{2}(?:\.G\d+)?"
HEAD = re.compile(r"^#{3,4} (" + ID + r") · (.+?) — lessons? ([A-Za-z0-9, ]+)$")
UNASSIGNED = re.compile(r"^#{3,4} (" + ID + r") · (.+?)$")
LESSON = re.compile(r"^\*\*([A-Z]\d{2}) · (.+?)\*\*(.*)$")
NOT_MODULE = ("delivery order", "pins", "modules and lessons", "status")

# The parts of each item template (TUTOR.md §9.3, 9.4, 9.6, 9.7). In a lesson each part starts with a heading or a
# bold run-in label that contains its name, so check_lesson.py can see that none was skipped.
TEMPLATES = {
    "B": ("builder guide, TUTOR.md §9.3", ["Identity card", "Usage-group map", "Permutation matrix", "Under the hood",
                                          "Extending the builder", "Member coverage"]),
    "C": ("decorator family, TUTOR.md §9.4", ["Contract", "Family table", "Composition", "Calling side", "Writing one"]),
    "O": ("options object, TUTOR.md §9.7", ["Identity card", "What it carries", "Precedence", "Copy or share",
                                           "Extension", "Misuse"]),
    "P": ("pattern item, TUTOR.md §9.6", ["Intent", "Forces", "Participants", "Occurrences", "Use it yourself",
                                         "Philosophy", "Misuse"]),
    "S": ("sample walkthrough, TUTOR.md §9.9", ["What it demonstrates", "Architecture", "Composition root",
                                               "Every project", "Running it", "Variations"]),
}


def template_of(item_id):
    """Template key of a catalog item, or None (usage groups Bnn.Gm are covered by their builder's guide)."""
    if ".G" in item_id:
        return None
    k = item_id[0]
    return "P" if k in "ADEFX" else (k if k in TEMPLATES else None)


def sections(course):
    """{item id: text of its catalog section}, to find the anchors an item names."""
    text = read_norm(course.root / course.cfg.get("catalog", "catalog.md"))
    out, cur = {}, None
    for line in text.split("\n"):
        m = re.match(r"^#{3,4} (" + ID + r") · ", line)
        if m:
            cur = m.group(1)
            out[cur] = []
        elif re.match(r"^#{2} |^---\s*$", line):
            cur = None
        elif cur:
            out[cur].append(line)
    return {k: "\n".join(v) for k, v in out.items()}


def coverage_units(course):
    """[(kind, 'key/unit')] for every unit course.json "coverage_units" says must be taught: each candidate folder of a
    source (every sample of a samples repository, for example) that is not skipped with a reason."""
    from kit import coverage_plan
    return [(p["kind"], u) for p in coverage_plan(course) for u in p["teach"]]


def unit_pattern(unit):
    return re.compile("`" + re.escape(unit) + r"(?:/[^`]*)?`")


def unit_owners(course, items):
    """{'key/unit': [ids of assigned items of the unit's kind whose section names it]} for every candidate unit."""
    from kit import coverage_plan
    secs = sections(course)
    assigned = {i for i, _, ls in items if ls}
    out = {}
    for p in coverage_plan(course):
        for u in p["teach"] + list(p["skip"]):
            pat = unit_pattern(u)
            out[u] = [i for i in secs if i.startswith(p["kind"]) and i in assigned and pat.search(secs.get(i, ""))]
    return out


def untaught_units(course, items):
    owners = unit_owners(course, items)
    return [(kind, u) for kind, u in coverage_units(course) if not owners.get(u)]


def syllabus(course):
    """{lesson id: {title, depth, module, prereqs, duties}} from syllabus.md. duties is (own, use) or None."""
    path = course.root / "syllabus.md"
    out, cur, module = {}, None, ""
    if not path.exists():
        return out
    for line in read_norm(path).split("\n"):
        h = re.match(r"^#{2,3} (.+)$", line)
        if h:
            if h.group(1).strip().lower() not in NOT_MODULE:
                module = h.group(1).strip()
            cur = None
            continue
        m = LESSON.match(line)
        if m:
            cur = m.group(1)
            depth = re.search(r"\b(core|deep|survey)\b", m.group(3))
            out[cur] = {"title": m.group(2).strip(), "depth": depth.group(1) if depth else "", "module": module,
                        "prereqs": [], "duties": None}
            continue
        if not cur:
            continue
        m = re.match(r"^\s*- Prerequisites:\s*(.*)$", line)
        if m:
            out[cur]["prereqs"] = re.findall(r"\b[A-Z]\d{2}\b", m.group(1))
        m = re.match(r"^\s*- Catalog duties:\s*(.*)$", line)
        if m:
            own, use = re.search(r"\bOWN\b([^;]*)", m.group(1)), re.search(r"\bUSE\b([^;]*)", m.group(1))
            if own and use:
                out[cur]["duties"] = (set(re.findall(ID, own.group(1))), set(re.findall(ID, use.group(1))))
    return out


def duty_errors(items, syl, lid):
    """Where the syllabus entry of a lesson and the catalog disagree about what it owns and uses."""
    entry = syl.get(lid)
    if entry is None:
        return [f"{lid} has no entry in syllabus.md (a line '**{lid} · Title** — core|deep|survey')"]
    if entry["duties"] is None:
        return [f"{lid}: the syllabus entry needs the line '- Catalog duties: OWN <ids or none>; USE <ids or none>'"]
    errs = []
    for role, k in (("OWN", 0), ("USE", 1)):
        listed = set(entry["duties"][k])
        cat = {i for i, _, ls in items if ls and ((ls[0] == lid) if k == 0 else (lid in ls[1:]))}
        listed |= {i for i in cat if ".G" in i and i.split(".")[0] in listed}
        for i in sorted(cat - listed):
            errs.append(f"{lid}: the catalog gives it {i} as {role}, its syllabus entry doesn't list it under {role}")
        for i in sorted(listed - cat):
            errs.append(f"{lid}: its syllabus entry lists {i} under {role}, the catalog heading of {i} doesn't agree")
    return errs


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
        syl = syllabus(course)
        absent = sorted(set(per) - set(syl))
        if absent:
            print("lessons in the catalog but not in syllabus.md:", " ".join(absent))
        errs = [e for lid in syl for e in duty_errors(items, syl, lid)]
        for e in errs:
            print("  DUTIES:", e)
        print(f"syllabus duties: {len(syl)} lessons, {len(errs)} disagreement(s)")
        from kit import coverage_plan
        plans = coverage_plan(course)
        owners = unit_owners(course, items)
        untaught = untaught_units(course, items)
        for kind, unit in untaught:
            print(f"  UNTAUGHT: `{unit}` has no {kind} item with a lesson that names it as an anchor"
                  " (teach it, or skip it with a reason in course.json coverage_units)")
        clash = [(u, owners[u]) for p in plans for u in p["skip"] if owners.get(u)]
        for unit, ids in clash:
            print(f"  SKIPPED BUT TAUGHT: `{unit}` is skipped in course.json, yet {', '.join(ids)} names it")
        unit_problems = [x for p in plans for x in p["problems"]]
        for x in unit_problems:
            print("  UNITS:", x)
        if plans:
            teach = sum(len(p["teach"]) for p in plans)
            skip = sum(len(p["skip"]) for p in plans)
            print(f"coverage units: {teach + skip} candidates, {teach} to teach, {skip} skipped with a reason, {len(untaught)} untaught")
        sys.exit(1 if loose or dup or absent or errs or untaught or clash or unit_problems else 0)
    if argv[0] == "--units":
        from kit import coverage_plan
        plans = coverage_plan(course)
        if not plans:
            sys.exit("course.json has no coverage_units")
        owners = unit_owners(course, items)
        for p in plans:
            print(f"## {p['source']} ({p['kind']} items): {len(p['teach'])} to teach, {len(p['skip'])} skipped")
            for u in sorted(p["teach"] + list(p["skip"])):
                if u in p["skip"]:
                    print(f"  skip    {u}  — {p['skip'][u]}" + (f"  (but named by {', '.join(owners[u])})" if owners.get(u) else ""))
                else:
                    print(f"  teach   {u}  — " + (", ".join(owners[u]) if owners.get(u) else "no item yet"))
            for x in p["problems"]:
                print("  UNITS:", x)
        return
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
    duties = duty_errors(items, syllabus(course), lid)
    for e in duties:
        print("  DUTIES:", e)
    ok = not missing and not unknown and not duties and diagrams >= len(owned)
    print("COVERAGE:", "OK" if ok else "FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
