# Course kit

A reusable way to have Claude teach a technology or library from its own pinned source code and documentation,
one verified lesson at a time. It was extracted from a completed course on Microsoft Agent Framework for .NET and
holds that course's method, tools and lessons learned with nothing specific to it.

## What you provide, what is researched

You give a technology name, its repositories and a documentation site. The kit's tools and the tutor research the
rest: the release to teach, the exact commit it was built from, the dependencies and their commits, the docs
mirror, the compile-check project, the inventory of patterns, and the syllabus. You approve one plan page before
any lesson is written.

## How to use it

| You want to | Do this |
|---|---|
| Start a course | Paste `prompts/NEW-COURSE.md` into a new conversation, with the five values filled in |
| Get the next lesson | Say "Continue" |
| Move to a fresh conversation | Say "handover", then paste what you get into the new conversation |
| Save the course's state now | `python tools/commit.py -m "Course: <what>" --course <folder>` (lessons commit themselves) |
| Go back to an earlier state | Ask; the course folder is a git repository (TUTOR.md §7, "The course's history") |
| Check the kit works on this machine | `python tools/selftest.py` |
| Change a rule for all courses | Edit `TUTOR.md`; add a line to `CHANGELOG.md` |
| Change a rule for one course | Edit that course's `COURSE.md` |

The kit folder can live anywhere; you name its path when you start a course and in each handover.

## What is in it

| Path | What |
|---|---|
| `TUTOR.md` | Standing rules: sources, pedagogy, code policy, Phase 0, the per-lesson pipeline, and the patterns, options-object and diagram requirements |
| `LESSONS-LEARNED.md` | Every problem met so far, its fix, and what now prevents it |
| `prompts/NEW-COURSE.md` | The prompt that starts a course |
| `templates/` | The files a new course starts from, an annotated `course.example.json`, and `course.polyglot.example.json` for a framework with polyglot samples |
| `tools/` | The scripts below. Python 3.9+, standard library only, Windows/macOS/Linux |
| `CHANGELOG.md`, `VERSION` | Kit history |

## Tools

All take `--course <folder>` (or are run from inside the course folder). Each prints its own help with `-h` or when
run without arguments.

| Tool | Purpose |
|---|---|
| `new_course.py` | Create a course folder from the templates, as a git repository with a first commit (`--git-only` adds git to an older course) |
| `commit.py` | Commit the course folder's state (after each Phase 0 step, or any change outside a lesson) |
| `discover.py` | Find packages, the version to teach, commit-verified tags, and dependencies; pin untagged samples and docs repositories to a branch's head commit; writes the plan drafts |
| `fetch_learn_docs.py` | Mirror a Microsoft Learn docset as Markdown, filtered to one language; resumable |
| `stage.py` | Clone the pinned sources and check their working trees out at the pins, produce generated sources (e.g. a CLI-generated SDK), mirror docs, build the compile-check project and every language profile, prove a build |
| `preflight.py` | Start-of-turn check: tools and their versions, hosts, sources and their working trees, generated sources, compile profiles, files, whether a newer release exists, and (as a note) whether a tracked branch moved |
| `scan_inventory.py` | Scan the sources (C# and the other languages of a polyglot course) for builders, decorators, options objects, environment configuration, telemetry, endpoints and other constructs, and list every sample with its languages, as raw material for the catalog |
| `new_lesson.py` | Write a lesson's source skeleton from the syllabus, catalog and pins, with `@@TODO` where the tutor writes |
| `lesson_quotes.py` | Expand `@@QUOTE` markers (refusing unfinished or malformed sources) and verify every quoted block and line reference against the pinned source, including that each citation's sentence names a member found in the cited lines |
| `compile_check.py` | Build (and optionally run) each illustrative snippet against the pinned packages, with a profile per language or project kind |
| `lang/pycheck.py` | The Python profiles' check: the snippet parses and every import resolves |
| `coverage_check.py` | Check a lesson against the catalog items assigned to it, the syllabus duties against the catalog, and that every sample is taught or skipped with a reason (`--units` lists them) |
| `check_diagrams.py` | Lint every Mermaid diagram and render it with the Mermaid CLI |
| `check_lesson.py` | Run all checks on a lesson (structure, Practice numbering, template parts of owned items, quotes, compile, coverage, diagrams) and record the result |
| `record_lesson.py` | Update progress, glossary and catalog after a checked lesson, and commit it |
| `make_handover.py` | Generate the prompt for a fresh conversation, on request |
| `selftest.py` | Offline test of the kit against a small generated fixture |

## What the machine needs

Python 3.9+, git, Node.js with the Mermaid CLI (`npm install -g @mermaid-js/mermaid-cli`), and the .NET SDK the
course pins (`stage.py --install-sdk <folder>` can download it). The hosts each course needs are listed in its
`course.json`; typically `github.com`, `api.nuget.org` and the documentation site. When a tool or host is missing,
the tools stop and say what to allow or install.

## Limits

- Pin discovery reads NuGet package metadata, so it covers libraries published on NuGet. For others, fill
  `course.json` by hand from the repository's tags.
- Quote verification needs the source. A closed-source library can still be taught from its docs mirror, but its
  behaviour claims can't be checked against code.
- The compile check covers any language through profiles (C# built in; Python, JavaScript, TypeScript, Go and Java
  shown in `course.polyglot.example.json`); each profile needs its toolchain where the tools run. The inventory scan
  reads C# in depth and the other languages for the conventions that cross language boundaries.
- Diagrams are Mermaid blocks inside the lesson's Markdown. They display as pictures only in a viewer that renders
  Mermaid (VS Code with a Mermaid extension, GitHub, Obsidian, and similar).
