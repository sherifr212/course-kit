#!/usr/bin/env python3
"""Commit the course folder's current state to its git repository (TUTOR.md §7, "The course's history").

  commit.py -m "<message>" [--course DIR]

Stages everything .gitignore allows (memory files, plan, catalog, lessons, docs mirrors, course.json, .checks) and
commits it. Prints the commit id, or "nothing to commit". Messages follow the course's convention:
  "Phase 0: <step>"            after each Phase 0 step (scaffold, discover, stage, inventory, plan, approval)
  "<ID> <title>: <what>"       lesson work outside record_lesson.py (which commits each recorded lesson itself)
  "Course: <what>"             any other change (a course decision, a Q&A appended to a lesson, a re-pin)
Works in a course folder that has no course.json yet (Phase 0 before discovery). Never rewrites history.
"""
import argparse
import sys
from pathlib import Path

from kit import Stop, find_tool, git_commit, git_repo


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-m", "--message", required=True)
    ap.add_argument("--course", default=".")
    a = ap.parse_args()
    root = Path(a.course).resolve()
    if not find_tool("git"):
        raise Stop("git is not installed where the tools run", "install git")
    if not git_repo(root):
        sys.exit(f"{root} is not a git repository of its own: run new_course.py --git-only --course \"{root}\" "
                 "to add one to an existing course")
    try:
        sha = git_commit(root, a.message)
    except RuntimeError as e:
        sys.exit(f"commit failed: {e}")
    print(f"committed {sha}: {a.message}" if sha else "nothing to commit")


if __name__ == "__main__":
    main()
