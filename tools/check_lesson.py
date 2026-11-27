#!/usr/bin/env python3
"""Run every check a lesson must pass before it is delivered, and record the result.

  check_lesson.py <lesson-id> <lesson.md> [--run] [--course DIR]
  (--no-mmdc lints diagrams without rendering them; for the kit's self-test only, never for a real lesson)

Runs, in order, and prints each tool's summary line:
  1. structure      header, pin line, "Builds on:", "Verified against", no leftover markers, referenced media files
                    exist; Practice: 2–4 exercises numbered 1..n and answers numbered the same, in a <details> block;
                    every part of the template of each owned catalog item (TUTOR.md §9.3/9.4/9.6/9.7) present as a
                    heading or bold run-in label
  2. lesson_quotes  verify: 0 failed, 0 unresolved, 0 forbidden forms (review the inline claims it lists yourself)
  3. compile_check  0 failed (--run also runs the blocks marked "and run" and prints their output)
  4. coverage_check COVERAGE: OK
  5. check_diagrams 0 failed
On success writes <course>/.checks/<lesson-id>.json (counts and the lesson's md5). record_lesson.py refuses to record
a lesson whose check file is missing, failed, or belongs to a different version of the file.
Exit code 0 only when all five pass; 2 when a tool stopped for the learner.
"""
import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from coverage_check import TEMPLATES, load, template_of
from kit import Course, pop_course_arg, read_norm

HERE = Path(__file__).resolve().parent


def practice(text):
    """Problems with the Practice section: exercises 1..n (2 to 4), answers numbered the same."""
    m = re.search(r"^(#{2,3}) [^\n]*\bPractice\b[^\n]*$", text, flags=re.M | re.I)
    if not m:
        return ["no Practice section (a heading that contains 'Practice')"]
    rest = text[m.end():]
    end = re.search(r"^#{2,%d} |^---\s*$" % len(m.group(1)), rest, flags=re.M)
    body = re.sub(r"^```.*?^```", "", rest[:end.start()] if end else rest, flags=re.M | re.S)
    if "<details>" not in body:
        return ["the Practice section has no <details><summary>Answers</summary> block"]
    asked, answered = body.split("<details>", 1)
    num = re.compile(r"^(?:\*\*)?(\d+)[.)]", flags=re.M)
    q, a = [int(x) for x in num.findall(asked)], [int(x) for x in num.findall(answered)]
    errs = []
    if q != list(range(1, len(q) + 1)):
        errs.append(f"exercises must be numbered 1..n at the start of a line; found {q or 'none'}")
    if not 2 <= len(q) <= 4:
        errs.append(f"Practice needs 2–4 exercises; found {len(q)}")
    if a != q:
        errs.append(f"answers are numbered {a or 'none'}, exercises {q or 'none'}: one answer per exercise, same order")
    return errs


def template_parts(course, lid, text):
    """Missing template parts for the items this lesson owns."""
    items, _ = load(course)
    owned = [i for i, _, ls in items if ls and ls[0] == lid]
    labels = [m.group(1) or m.group(2) for m in re.finditer(r"^(?:#{2,5} (.+)|\*\*([^*\n]+)\*\*)", text, flags=re.M)]
    labels = [s.lower() for s in labels if s]
    need = {}
    for i in owned:
        k = template_of(i)
        if k:
            for part in TEMPLATES[k][1]:
                need.setdefault(part, []).append(i)
    errs = []
    for part, ids in need.items():
        have = sum(1 for s in labels if part.lower() in s)
        if have < len(ids):
            kinds = sorted({TEMPLATES[template_of(i)][0] for i in ids})
            errs.append(f"'{part}' appears as a heading or bold label {have} time(s); the owned item(s) {', '.join(ids)} "
                        f"need it {len(ids)} time(s) ({'; '.join(kinds)})")
    return errs


def structure(course, lid, path, text):
    errs = []
    lines = text.split("\n")
    if not re.match(r"^# " + re.escape(lid) + r" — \S", lines[0] if lines else ""):
        errs.append(f"line 1 must be '# {lid} — Title'")
    head = "\n".join(lines[:25])
    if not re.search(r"^> .*Pins:", head, flags=re.M):
        errs.append("the header blockquote needs a 'Pins:' line naming the tags and commits")
    for key, pin in course.pins["sources"].items():
        name = pin.get("tag") or pin.get("commit", "")[:7]
        if course.sources.get(key, {}).get("role") == "primary" and name not in head:
            errs.append(f"the pin line does not name the primary source's {'tag' if pin.get('tag') else 'commit'} {name}")
    if "**Builds on:**" not in head:
        errs.append("no '**Builds on:**' line under the header (write 'none' for the first lesson)")
    if "<summary>Answers</summary>" not in text:
        errs.append("practice answers must be in <details><summary>Answers</summary>")
    errs += practice(text)
    errs += template_parts(course, lid, text)
    if not re.search(r"^#{2,3} Verified against\s*$", text, flags=re.M):
        errs.append("no 'Verified against' section")
    if "@@QUOTE" in text or re.search(r"^@@\w+", text, flags=re.M):
        errs.append("leftover @@ marker: the lesson was not expanded from its source")
    for m in re.finditer(r"!\[[^\]]*\]\(([^)\s]+)", text):
        ref = m.group(1)
        if not ref.startswith(("http://", "https://", "data:")) and not (Path(path).parent / ref).exists():
            errs.append(f"image not found next to the lesson: {ref}")
    for m in re.finditer(r"^(#{2,4}) (.+)$", text, flags=re.M):
        if m.group(2).strip().lower() in ("introduction", "conclusion", "summary", "overview"):
            errs.append(f"generic heading '{m.group(2)}': name what the section says")
    return errs


def main():
    argv = sys.argv[1:]
    course_dir = pop_course_arg(argv)
    course = Course(course_dir)
    do_run = "--run" in argv
    args = [a for a in argv if not a.startswith("--")]
    if len(args) != 2:
        sys.exit(__doc__)
    lid, path = args
    text = read_norm(path)
    results, stop = {}, False

    errs = structure(course, lid, path, text)
    for e in errs:
        print("  STRUCTURE:", e)
    print(f"STRUCTURE: {'OK' if not errs else str(len(errs)) + ' problem(s)'}")
    results["structure"] = not errs

    def tool(name, *cmd):
        nonlocal stop
        r = subprocess.run([sys.executable, str(HERE / name), *cmd, "--course", str(course_dir)], capture_output=True, text=True)
        out = (r.stdout + r.stderr).rstrip()
        print(f"\n---- {name} ----")
        print(out)
        if r.returncode == 2:
            stop = True
        return r.returncode == 0, out

    ok, out = tool("lesson_quotes.py", "verify", path)
    results["quotes"] = ok
    m = re.search(r"CODE BLOCKS: (\d+) verified, (\d+) failed, (\d+) illustrative.*?(\d+) run output", out)
    n = re.search(r"INLINE CLAIMS: (\d+) listed", out)
    counts = {"quoted_blocks": int(m.group(1)) if m else 0, "illustrative_blocks": int(m.group(3)) if m else 0,
              "inline_claims": int(n.group(1)) if n else 0}
    if course.cfg.get("compile_check"):
        ok, out = tool("compile_check.py", path, *(["--run"] if do_run else []))
        results["compile"] = ok
        m = re.search(r"COMPILE CHECK: (\d+) passed, (\d+) failed, (\d+) marked not-compiled, (\d+) run", out)
        counts.update(compiled=int(m.group(1)) if m else 0, run=int(m.group(4)) if m else 0)
    ok, out = tool("coverage_check.py", lid, path)
    results["coverage"] = ok
    m = re.search(r"(\d+) assigned \((\d+) owned\)", out)
    counts.update(catalog_assigned=int(m.group(1)) if m else 0, catalog_owned=int(m.group(2)) if m else 0)
    ok, out = subprocess.run([sys.executable, str(HERE / "check_diagrams.py"), path, *(["--no-mmdc"] if "--no-mmdc" in argv else [])],
                             capture_output=True, text=True), None
    print("\n---- check_diagrams.py ----")
    print((ok.stdout + ok.stderr).rstrip())
    stop = stop or ok.returncode == 2
    results["diagrams"] = ok.returncode == 0
    m = re.search(r"DIAGRAMS: (\d+) found", ok.stdout)
    counts["diagrams"] = int(m.group(1)) if m else 0

    passed = all(results.values())
    print("\n==== " + ("ALL CHECKS PASSED" if passed else "FAILED: " + ", ".join(k for k, v in results.items() if not v)) + " ====")
    if passed:
        d = course.root / ".checks"
        d.mkdir(exist_ok=True)
        (d / f"{lid}.json").write_text(json.dumps({
            "lesson": lid, "file": str(Path(path).resolve().relative_to(course.root)).replace("\\", "/"),
            "md5": hashlib.md5(Path(path).read_bytes()).hexdigest(), "date": dt.date.today().isoformat(),
            "pins": course.pins["name"], "counts": counts}, indent=2), encoding="utf-8")
        print("counts:", json.dumps(counts))
    sys.exit(0 if passed else (2 if stop else 1))


if __name__ == "__main__":
    main()
