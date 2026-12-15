# Changelog

## 2.2.1 — 2026-12-16

- `stage.py`: a sparse source pinned by commit (no tag) sets its sparse paths before the fetch and fetches blobs
  lazily, so only those paths are downloaded and written. It used to fetch and check out the whole repository and
  narrow it afterwards: 475 MB of images for the aspire.dev docs, on a slow mounted disk (LESSONS-LEARNED S17).
  A re-pin fetch of a sparse source is lazy too.
- `selftest.py`: 64 steps.

## 2.2.0 — 2026-12-16

A course can teach a chosen subset of its samples, and every course is a git repository (first case: Aspire and
the official aspire-samples, where many samples overlap). Additive: 2.1 courses keep working; `--git-only` adds git.

- `coverage_units` → `skip`: `{"<folder>": "<reason>"}` leaves a candidate sample out on purpose. Every other
  candidate must still be taught. `coverage_check.py --summary` fails on a skip with no reason, a skip that names no
  sample at the pin (renamed or removed upstream), and an S item that names a skipped sample. New
  `coverage_check.py --units`: each candidate as teach (with its S item) or skip (with its reason).
  `scan_inventory.py`'s unit table has a Plan column. The selection logic lives once, in `kit.coverage_plan`.
- Git: `new_course.py` runs `git init` and commits the scaffold (`--no-git` to opt out, `--git-only` for an
  existing course); its `.gitignore` keeps out what `stage.py` rebuilds and now commits `.checks/`. New `commit.py`
  for Phase 0 steps and other changes. `record_lesson.py` commits each recorded lesson (`--no-commit` to skip).
  `preflight.py` reports the last commit and notes uncommitted work; the handover names the last commit.
  A fallback identity is used when git has none, so a commit never fails for want of a name.
- `TUTOR.md`: §7 "The course's history (git)" (when to commit, uncommitted work, going back without rewriting
  history), Phase 0 steps 1, 6 and 8, §8.3 step 8, §9.9 (choosing samples).
- `selftest.py`: 63 steps.

## 2.1.0 — 2026-11-28

For frameworks whose official samples are a separate, untagged repository with applications in many languages
(first case: Aspire 17 and its samples). Additive: courses on 2.0.0 keep working unchanged.

- Branch-tracked pins: `discover.py --branch-source key=url@branch` pins a repository with no release tags to the
  branch head's commit and records the branch; `preflight.py` notes (does not stop) when the branch moves on. Its
  report lists release-like branches to choose from.
- `generated` sources: the output of a tool run over a source at its pin (an SDK a CLI generates and never commits),
  produced by `stage.py` in a temporary copy of each unit, kept with a checksummed manifest, quotable like any file;
  `preflight.py` STOPs when it is stale, made with another tool version, or edited.
- Compile-check profiles: `compile_check.profiles` adds languages (any check and run command; Python, JavaScript,
  TypeScript, Go and Java in `templates/course.polyglot.example.json`) and .NET project kinds (another project SDK,
  e.g. an AppHost). The fence picks the profile. New `tools/lang/pycheck.py`. `sdk_from` takes the .NET SDK from a
  named `global.json`.
- `course.json` `tools`: commands with expected or minimum versions, checked by `preflight.py`.
- Samples are taught one by one: catalog kind `S`, template TUTOR.md §9.9 (what it demonstrates, architecture,
  composition root, every project, running it, variations), `coverage_units`, and `coverage_check.py --summary`
  fails while a sample folder has no assigned S item.
- `scan_inventory.py`: scans in TypeScript/JavaScript, Python, Go and Java (configuration from the environment,
  OpenTelemetry, fluent builder calls, HTTP endpoints), a per-unit table of languages and entry files, and full
  scanning of `samples` sources.
- `lesson_quotes.py`: citations of `.mts`, `.mjs`, `.tsx`, `.go`, `.java`, `.mdx`, `.vue`, `.svelte`, `Dockerfile`
  and other files of polyglot samples; more keywords ignored as anchors.
- `discover.py`: target frameworks are ordered by version (`net10.0` after `net8.0`; string order picked the wrong
  dependency group).
- `TUTOR.md`: §3 (three source kinds, roles, branch pins, the course's languages), §6 (profiles), §7 (Phase 0 for
  samples), §9.1 (`S`), §9.9 (sample walkthrough). `prompts/NEW-COURSE.md`: untagged repositories, samples, languages.
- `selftest.py`: 48 steps.

## 2.0.0 — 2026-11-27

The checks now test what a lesson says, not only where its citations point. From a review of a course run in which
every check passed and the lessons were poor (LESSONS-LEARNED Q11–Q12, S11–S12, P12–P16).

- Sources are checked out at their pins. `stage.py` puts every working tree at the current pin and refuses to
  discard local changes; `preflight.py` STOPs when a tree is off its pin or changed. A pin may be a full commit
  without a tag; a branch never is.
- `lesson_quotes.py verify`: the sentence that cites a quote or a line reference must name, in backticks, an
  identifier that occurs in the cited lines (UNANCHORED, ANCHOR MISMATCH); open ranges are rejected.
- `lesson_quotes.py expand` refuses, writing nothing, a source with a `@@TODO`, a quote in a list, or a quote whose
  paragraph does not end with the citation of exactly that range.
- New `new_lesson.py <ID>`: the lesson source skeleton from syllabus, catalog and pins; refuses to overwrite a draft
  without `--force`.
- `check_lesson.py`: Practice must have 2–4 exercises numbered 1..n with answers numbered the same; every template
  part of an owned item (§9.3 builders, §9.4 decorators, §9.6 patterns, §9.7 options) must appear as a heading or
  bold label.
- `coverage_check.py`: the syllabus `Catalog duties: OWN …; USE …` line must agree with the catalog, per lesson and
  in `--summary` (which also lists catalog lessons missing from the syllabus).
- `TUTOR.md`: the rules above; preflight runs once Phase 0 has staged the course; the current lesson's draft is the
  one `lesson-src/` file that may be opened; a "Working efficiently" rule to batch independent reads. The handover
  says the same.
- `selftest.py`: 38 steps (22 new); `--keep` leaves the fixture for inspection.

### Upgrading a course from 1.x

1. In `syllabus.md`, give every lesson entry the line `- Catalog duties: OWN <ids or none>; USE <ids or none>`, and
   put lessons under `## Module N · name` headings (used by `new_lesson.py`). Then run
   `coverage_check.py --summary` until it passes.
2. Run `stage.py` once. It checks the working trees out at the pins; if it reports local changes under `_sources/`,
   look at them, undo them (or delete the folder) and run it again.
3. Lessons still to be written follow the new rules. Delivered lessons are not re-checked, except when
   `COURSE_PINS=<old>` re-verifies them for an upgrade lesson; they may then report UNANCHORED citations, which
   say nothing about whether those lessons are correct at their pins.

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
