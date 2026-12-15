#!/usr/bin/env python3
"""Create the folder skeleton of a new course from the kit's templates, as a git repository.

  new_course.py --course <new folder> --title "<course title>" [--no-git]
  new_course.py --course <existing course> --git-only        add the git repository to a course made before kit 2.2

Creates the folder (it must not already contain course files) with COURSE.md, syllabus.md, progress.md, glossary.md,
catalog.md, .gitignore and the folders lessons/, lesson-src/, plan/ and tools/, then runs git init and makes the first
commit, so every later state of the course can be restored (TUTOR.md §7, "The course's history"). It does not create
course.json: discover.py writes plan/course.draft.json, and the approved version is saved as course.json.
.gitignore keeps out what stage.py rebuilds (_sources/, tools/compile-check/, node_modules, venvs, bin, obj).
"""
import argparse
import datetime as dt
import sys
from pathlib import Path

from kit import COURSE_GITIGNORE, KIT_ROOT, KIT_VERSION, Stop, find_tool, git_commit, git_repo, run


def init_git(root, message):
    if not find_tool("git"):
        raise Stop("git is not installed where the tools run", "install git, or pass --no-git")
    gi = root / ".gitignore"
    if not gi.exists() or "_sources/" not in gi.read_text(encoding="utf-8"):
        gi.write_text(COURSE_GITIGNORE, encoding="utf-8", newline="\n")
    if not git_repo(root):
        r = run(["git", "-C", str(root), "init", "-q"])
        if r.returncode != 0:
            sys.exit(f"git init failed: {r.stderr.strip()}")
    try:
        sha = git_commit(root, message)
    except RuntimeError as e:
        sys.exit(f"first commit failed: {e}")
    return sha


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--course", required=True)
    ap.add_argument("--title")
    ap.add_argument("--no-git", action="store_true")
    ap.add_argument("--git-only", action="store_true")
    a = ap.parse_args()
    root = Path(a.course).resolve()
    if a.git_only:
        if not (root / "progress.md").exists():
            sys.exit(f"{root} is not a course folder (no progress.md)")
        if git_repo(root):
            sys.exit(f"{root} is already a git repository")
        gi = root / ".gitignore"
        if gi.exists() and "tools/compile-check/" not in gi.read_text(encoding="utf-8"):
            gi.write_text(gi.read_text(encoding="utf-8").rstrip("\n") + "\n" + COURSE_GITIGNORE, encoding="utf-8", newline="\n")
        sha = init_git(root, f"Course: existing course put under git (kit {KIT_VERSION})")
        print(f"git repository created in {root}; first commit {sha}")
        return
    if not a.title:
        sys.exit("--title is required")
    names = ["COURSE.md", "syllabus.md", "progress.md", "glossary.md", "catalog.md"]
    clash = [n for n in names if (root / n).exists()]
    if clash:
        sys.exit(f"{root} already has {', '.join(clash)}; refusing to overwrite an existing course")
    if not a.no_git and not find_tool("git"):
        raise Stop("git is not installed where the tools run", "install git, or pass --no-git")
    root.mkdir(parents=True, exist_ok=True)
    for n in names:
        text = (KIT_ROOT / "templates" / n).read_text(encoding="utf-8")
        text = text.replace("{{TITLE}}", a.title).replace("{{DATE}}", dt.date.today().isoformat()).replace("{{KIT_VERSION}}", KIT_VERSION)
        (root / n).write_text(text, encoding="utf-8", newline="\n")
    (root / ".gitignore").write_text(COURSE_GITIGNORE, encoding="utf-8", newline="\n")
    for d in ("lessons/media", "lesson-src", "plan", "tools"):
        (root / d).mkdir(parents=True, exist_ok=True)
        (root / d / ".gitkeep").touch()
    msg = f"created {root} from kit {KIT_VERSION}."
    if not a.no_git:
        sha = init_git(root, f"Phase 0: scaffold ({a.title}, kit {KIT_VERSION})")
        msg += f" git repository with first commit {sha}."
    print(msg + f" Next: discover.py --out {root / 'plan'}")


if __name__ == "__main__":
    main()
