#!/usr/bin/env python3
"""Write the skeleton of a lesson source from the syllabus, the catalog and the pins. Step 4 of TUTOR.md §8.3 starts here.

  new_lesson.py <lesson-id> [--slug SLUG] [--force] [--course DIR]

Writes lesson-src/<ID>-<slug>.src.md with everything the tools already know filled in: the title line, the header
blockquote with module, depth and every pin, the "Builds on:" line with the titles of the prerequisites, the §4 arc,
a "Patterns in this lesson" section with one subsection and marker per owned catalog item and the labelled parts of
its template (TUTOR.md §9.3/9.4/9.6/9.7), a marker line per used item, the Practice section with matching answers,
the bridge to the next lesson in the delivery order, and the "Verified against" list.

What is left for the tutor is marked @@TODO: … @@. `lesson_quotes.py expand` refuses a source that still has one,
so nothing unfinished can be checked or delivered. Fill the skeleton in place with targeted edits; do not rewrite
the whole file.

Refuses when the lesson is not in syllabus.md, or when lesson-src/ already holds a source for it (a draft from an
interrupted turn: read it and decide, LESSONS-LEARNED S8); --force overwrites.
"""
import argparse
import json
import re
import sys

from coverage_check import TEMPLATES, load, syllabus, template_of
from kit import Course, read_norm


def todo(text):
    return f"@@TODO: {text}@@"


def slugify(title):
    words = re.sub(r"[^a-z0-9]+", " ", title.lower()).split()
    return "-".join(words[:6]) or "lesson"


def pin_lines(course):
    """(header text, verified-against bullets) for the current pin set."""
    head, bullets = [], []
    for key, src in course.sources.items():
        if src["kind"] == "git":
            pin = course.pins["sources"].get(key)
            if not pin:
                continue
            commit = pin.get("commit", "")[:7]
            text = f"`{key}` at `{pin['tag']}`" + (f" (`{commit}`)" if commit else "") if pin.get("tag") else f"`{key}` at commit `{commit}`"
            head.append(text)
            bullets.append(f"- {text}: {src.get('url', '')}")
        else:
            base = (course.root / src.get("dir", key)) if src.get("in_course", True) else course.source_dir(key)
            date = ""
            meta = base / "mirror.json"
            if meta.exists():
                try:
                    date = json.loads(meta.read_text(encoding="utf-8")).get("started_utc", "")[:10]
                except (ValueError, OSError):
                    date = ""
            text = f"`{key}` mirrored {date or todo('mirror date')}"
            head.append(text)
            bullets.append(f"- {text}")
    return "; ".join(head), bullets


def next_lesson(course, syl, lid):
    m = re.search(r"^## Delivery order[^\n]*\n(.*?)(?=^## |\Z)", read_norm(course.root / "syllabus.md"), flags=re.M | re.S)
    order = re.findall(r"\b[A-Z]\d{2}\b", m.group(1)) if m else []
    if lid in order and order.index(lid) + 1 < len(order):
        nid = order[order.index(lid) + 1]
        return f"{nid} {syl.get(nid, {}).get('title', todo('title from syllabus.md'))}"
    return ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lesson")
    ap.add_argument("--slug")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--course")
    a = ap.parse_args()
    from kit import pop_course_arg
    course = Course(pop_course_arg(["--course", a.course] if a.course else []))
    lid = a.lesson
    syl = syllabus(course)
    entry = syl.get(lid)
    if not entry:
        sys.exit(f"{lid} is not in syllabus.md (an entry starts '**{lid} · Title** — core|deep|survey')")
    out_dir = course.root / "lesson-src"
    out_dir.mkdir(exist_ok=True)
    existing = sorted(out_dir.glob(f"{lid}-*.src.md"))
    if existing and not a.force:
        sys.exit(f"{existing[0].name} already exists: it is a draft of this lesson. Read it and continue it, or pass "
                 f"--force to replace it (LESSONS-LEARNED S8)")
    path = out_dir / f"{lid}-{a.slug or slugify(entry['title'])}.src.md"

    items, _ = load(course)
    titles = {i: t for i, t, _ in items}
    owned = [i for i, _, ls in items if ls and ls[0] == lid]
    used = [(i, ls[0]) for i, _, ls in items if ls and lid in ls[1:]]
    pins, verified = pin_lines(course)
    builds = " · ".join(f"{p} {syl.get(p, {}).get('title', todo('title'))}" for p in entry["prereqs"]) or "none"
    module = entry["module"] or todo("Module X · name")
    nxt = next_lesson(course, syl, lid)

    md = [f"# {lid} — {entry['title']}", "",
          f"> {module} · {entry['depth'] or todo('core|deep|survey')}",
          f"> Pins: {pins}.",
          "> Code in this lesson is quoted verbatim from those sources. "
          + todo("say what was compile-checked and what was run with what, or delete this marker"), "",
          f"**Builds on:** {builds}", ""]

    def section(heading, guide):
        md.extend([f"## {todo(heading)}", "", todo(guide), ""])

    section("a heading that states the problem", "§4.1 The problem: what breaks or gets ugly without this abstraction, shown concretely.")
    section("a heading that states the mental model", "§4.2 Mental model: an official figure (copied to lessons/media/) or a Mermaid "
            "diagram of the real mechanism, with a sentence before it and 'The takeaway:' after it.")
    section("a heading that states what the code shows", "§4.3 Show it in code: QUOTE marker lines; the paragraph before each ends with "
            "`key/path`, lines A–B and its sentence names, in backticks, the member the quote shows.")
    section("a heading that states what the source does at runtime", "§4.4 Under the hood: the interface or base, the default "
            "implementation, the call path (a sequence diagram when helpful), quoted verbatim.")

    md += ["## Patterns in this lesson", ""]
    if not owned and not used:
        md += [todo("this lesson owns and uses no catalog item; name any builder, decorator, pattern or options object its "
                    "material contains and add it to catalog.md (TUTOR.md §9.1, growing it), or state that there is none"), ""]
    for i in owned:
        level = "####" if ".G" in i else "###"
        md += [f"{level} {titles[i]}", "", f"<!-- cat: {i} -->", ""]
        k = template_of(i)
        if k:
            name, parts = TEMPLATES[k]
            md += [todo(f"teach {i} with the {name}; at least one diagram at the levels of §9.5"), ""]
            for part in parts:
                md += [f"**{part}.** {todo(part.lower() + ' of ' + i)}", ""]
        elif ".G" in i:
            md += [todo(f"usage group {i} (§9.3 point 3): its rule, one sample using every member, a D2 diagram, overload table, pitfalls"), ""]
    for i, owner in used:
        md += [todo(f"apply or recall {i} · {titles[i]} and point to (see {owner})") + f" <!-- cat: {i} -->", ""]

    section("a heading that states the design decision", "§4.6 Design decisions and trade-offs: why the authors chose this, what it "
            "costs, when the learner would fight it, the extension points.")
    section("a heading that states the pitfall", "§4.7 Pitfalls and misconceptions, including every defect found in official material.")
    md += ["## Practice", ""]
    kinds = ["predict what happens", "read the source and find …", "a design or composition question"]
    for n, kind in enumerate(kinds, 1):
        md += [f"**{n}.** {todo(kind)}", ""]
    md += ["<details><summary>Answers</summary>", ""]
    for n in range(1, len(kinds) + 1):
        md += [f"**{n}.** {todo('answer ' + str(n))}", ""]
    md += ["</details>", ""]
    section("a heading that states what this sets up", f"§4.9 Bridge: one paragraph on how this concept sets up "
            f"{nxt or 'the next lesson (check syllabus.md)'}.")
    md += ["---", "", "### Verified against", "", *verified, ""]

    path.write_text("\n".join(md), encoding="utf-8", newline="\n")
    print(f"wrote {path}")
    print(f"  {len(owned)} owned and {len(used)} used catalog item(s); {sum(l.count('@@TODO') for l in md)} @@TODO marker(s) to fill")
    print("Fill it in place with targeted edits, then: lesson_quotes.py expand (it refuses while a @@TODO is left).")


if __name__ == "__main__":
    main()
