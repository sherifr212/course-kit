#!/usr/bin/env python3
"""Create the folder skeleton of a new course from the kit's templates.

  new_course.py --course <new folder> --title "<course title>"

Creates the folder (it must not already contain course files) with COURSE.md, syllabus.md, progress.md, glossary.md,
catalog.md, .gitignore and the folders lessons/, lesson-src/, plan/ and tools/. It does not create course.json:
discover.py writes plan/course.draft.json, and the approved version is saved as course.json (see TUTOR.md, Phase 0).
"""
import argparse
import datetime as dt
import sys
from pathlib import Path

from kit import KIT_ROOT, KIT_VERSION


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--course", required=True)
    ap.add_argument("--title", required=True)
    a = ap.parse_args()
    root = Path(a.course)
    root.mkdir(parents=True, exist_ok=True)
    names = ["COURSE.md", "syllabus.md", "progress.md", "glossary.md", "catalog.md"]
    clash = [n for n in names if (root / n).exists()]
    if clash:
        sys.exit(f"{root} already has {', '.join(clash)}; refusing to overwrite an existing course")
    for n in names:
        text = (KIT_ROOT / "templates" / n).read_text(encoding="utf-8")
        text = text.replace("{{TITLE}}", a.title).replace("{{DATE}}", dt.date.today().isoformat()).replace("{{KIT_VERSION}}", KIT_VERSION)
        (root / n).write_text(text, encoding="utf-8", newline="\n")
    (root / ".gitignore").write_text("_sources/\n.checks/\n**/_raw/\n*.part\n", encoding="utf-8")
    for d in ("lessons/media", "lesson-src", "plan", "tools"):
        (root / d).mkdir(parents=True, exist_ok=True)
    print(f"created {root} from kit {KIT_VERSION}. Next: discover.py --out {root / 'plan'}")


if __name__ == "__main__":
    main()
