# Changelog

## 1.0.1 — 2026-11-27

- `make_handover.py`: the plan counts as approved when the `Status:` line of `syllabus.md` begins with "Approved".
  The 2026-11-23 change looked for a `## Status` heading the template doesn't have, so a handover between the
  approval and the first lesson said Phase 0 was unfinished (LESSONS-LEARNED P11). Also from 2026-11-23: the handover
  prints on Windows consoles that can't encode its characters.
- `preflight.py`: finds `mmdc` exactly as `check_diagrams.py` does and no longer runs it through `npx`, which could
  hang and crash preflight (LESSONS-LEARNED S10).
- `TUTOR.md` §7 step 8: the approval also sets the syllabus `Status:` line.
- `selftest.py`: covers both fixes (19 steps).
- `.gitignore` added; Python bytecode removed from the repository.

## 1.0.0 — 2026-11-12

First version, extracted from the Microsoft Agent Framework for .NET course (lessons L00–L23, U01, P01–P15).

- Tools read everything from `course.json`; no source, tag, package or path is hard-coded.
- Pins come from package metadata (the commit recorded in each `.nuspec`) and are matched to tags by commit.
- `fetch_learn_docs.py` rewritten: any Learn docset, optional language filter, standard library only, retries with
  Retry-After, resumable from `_raw/`, atomic writes, an `INCOMPLETE` marker, a failure report, safe file names.
- New: `preflight.py`, `discover.py`, `stage.py`, `scan_inventory.py`, `check_diagrams.py`, `check_lesson.py`,
  `record_lesson.py`, `make_handover.py`, `new_course.py`, `selftest.py`.
- `lesson_quotes.py` rejects the citation forms that used to resolve to the wrong file, and accepts "Run output".
- Rules changed from the source course: the deliverable is the lesson's `.md` (no HTML page, no publishing);
  comparisons with other frameworks removed; handover generated only on request; options objects added as a
  catalog category with their own template (TUTOR.md §9.7); tools stop for the learner instead of working around
  a blocked host or missing tool.
