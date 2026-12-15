# Lessons learned

Every problem met while running courses with this method, how it was fixed, and what prevents it now. "Enforced"
means a tool fails when the rule is broken; "Rule" means it is an instruction in `TUTOR.md` that the tutor must
follow. Add new entries at the end of the right section with the date and the course they came from.

Entries dated 2026-11 come from the Microsoft Agent Framework for .NET course. Entries marked "kit 2.0.0" come from a
review of a later course run with another model, in which every check passed and the lessons were still poor.

## Q — Quotes and citations

| # | Problem | Fix | Prevention now |
|---|---|---|---|
| Q1 | A bare "line N" resolved to whichever file was mentioned last, so a reference silently pointed at the wrong file. | Name the file again whenever a sentence mentions more than one. | Enforced in part: the verifier lists every inline reference with the source line it resolved to. Rule: read that list every time (TUTOR §8.3 step 6). |
| Q2 | "lines 10–20 of `path`" and "of the same file" resolved to the previously cited file, not the named one. | Always write the path first: `` `path`, lines 10–20 ``. | Enforced: `lesson_quotes.py` rejects those forms. |
| Q3 | The paragraph before a quoted block mentioned another line of the same file, and the block was checked against the wrong range. | Put extra line mentions after the quote. | Rule: the quoted range is the last citation in its paragraph. The verifier uses the last one. |
| Q4 | Ambiguous base names (`Program.cs`, a file that exists in two packages) left references unresolved. | Use full citation paths. | Enforced: an ambiguous name is reported UNRESOLVED and fails. |
| Q5 | Paths with extensions other than `.cs`/`.md` weren't parsed, so a following "lines A–B" attached to an earlier file. | — | Fixed in the tool: project, config and other common extensions are parsed. |
| Q6 | A `@@QUOTE` inside a numbered list turned the following paragraph into an indented code block. | Use bold-numbered paragraphs instead of a list. | Rule (TUTOR §8.2). |
| Q7 | A quoted range ending on a blank line produced a block that differed from its source by one line. | End ranges on a non-blank line. | Enforced: `expand` refuses ranges that start or end on a blank line. |
| Q8 | A fenced block showing a program's output failed verification because it had no citation. | Report output in prose. | Fixed in the tool: a block whose paragraph says "Run output" is accepted and counted. |
| Q9 | "line N" written about a line of an illustrative program resolved to a source file. | Name the statement instead of its line number. | Rule (TUTOR §8.2). |
| Q10 | Code was retyped from memory and differed from the source. | Copy from tool output only. | Enforced: byte-for-byte verification. |
| Q11 | (kit 2.0.0) Checks proved only that quotes matched and references resolved; a reference could point at lines that had nothing to do with its sentence, and the rule to read the claim list was skipped. | Name the member a citation is about. | Enforced: the citing sentence must name an identifier in backticks that occurs in the cited lines (UNANCHORED, ANCHOR MISMATCH). A self-attested review file was rejected: the step it would gate is the one that was skipped. |
| Q12 | (kit 2.0.0) An open range ("lines 40–", "line 40 onwards") was read as a single line and passed. | Give both ends. | Enforced: `[OPEN RANGE]`. |

## D — Diagrams

| # | Problem | Fix | Prevention now |
|---|---|---|---|
| D1 | `;` inside a sequence message ended the statement and broke parsing. | Use a comma. | Enforced: lint E2. |
| D2 | A sequence participant named `Loop`, `Create` or `Opt` broke parsing on the next message. | Use an alias (`TL`, `CP`, `OPS`). | Enforced: lint E3 (all block keywords). |
| D3 | HTML entities and `<br/>` in labels rendered literally or broke the diagram. | Plain text, single quotes. | Enforced: lint E1. |
| D4 | Angle-bracket generics broke flowcharts; `‹T›` broke class diagrams. | `‹T›` in flowcharts and sequences, `~T~` in class diagrams. | Enforced: lint E4, E5. |
| D5 | In a class diagram `Foo` and `Foo~T~` merged into one class and an inheritance between them became a self-loop. | Give the generic one its own id with a label. | Enforced: lint E6. |
| D6 | A wide fan-out drawn top-down, and a long chain drawn left-to-right, rendered too small to read. | Fan-outs left-to-right, chains top-down; collapse a fixed chain into one node when only its fan-out matters. | Warned: lint W2. Rule (TUTOR §9.5). |
| D7 | Nodes without edges inside a subgraph were laid out side by side and widened the figure. | Chain them with invisible links (`A ~~~ B`). | Rule; look at the rendered SVG when layout is in doubt (`check_diagrams.py --svg-dir`). |
| D8 | Sequence diagrams with more than about six participants or long messages were unreadable. | Short aliases; split into two diagrams. | Warned: lint W1. |
| D9 | Long subgraph titles were clipped. | Keep titles to a few words. | Rule. |
| D10 | A diagram had no framing, so the reader didn't know what to look at. | One sentence before, "The takeaway:" after. | Enforced: lint E7. |
| D11 | A diagram that the linter accepted still failed to render. | — | Enforced: every diagram is rendered with the Mermaid CLI. |

## C — Code, compiling and running

| # | Problem | Fix | Prevention now |
|---|---|---|---|
| C1 | Source reading could not settle a behaviour (an ordering, what a query returns). | Run a small program with stub services. | Rule (TUTOR §6): the "and run" label, no network, output reported. `compile_check.py --run` runs and prints it. |
| C2 | Experimental-API diagnostics stopped illustrative code from compiling. | Suppress the ids in the compile-check project and name them in prose. | `course.json` → `compile_check.nowarn`; rule in TUTOR §6. |
| C3 | Behaviour differed between an ordinary build and a trimmed or AOT build (reflection fallback). | Run a scratch copy with the reflection switch off. | Rule: when a lesson's claim depends on reflection, test both; set the switch in the program or via `compile_check.properties`. |
| C4 | An SDK client had to be exercised without a network. | Give the client a fake transport or HTTP handler; join client and server with in-memory pipes. | Rule: runs never use the network. Record the technique for each SDK in the course's workflow notes. |
| C5 | A tool lambda's parameter name was rejected by a stub that expected another name. | Match the stub's contract. | — |
| C6 | "Illustrative — not compiled" was tempting for longer snippets. | Make it a complete program. | Enforced: more than 10 lines under that label fails. |
| C7 | (kit 2.1.0) Illustrative code in other languages (Python, TypeScript, Go, Java) could not be compile-checked. | — | `compile_check.profiles`: one per language or project kind, built by `stage.py` from the pinned sources; a block in a language with no profile fails. |

## S — Staging, network and files

| # | Problem | Fix | Prevention now |
|---|---|---|---|
| S1 | Pins were chosen by reading tag names and one was a release behind; re-pinning cost an extra lesson and a large amendment. | Pin from package metadata. | `discover.py` reads the commit recorded in each package and matches the tag by commit; anything else is marked NEEDS CONFIRMATION. `preflight.py` checks for a newer release every turn. |
| S2 | A blocked host (package feed, SDK download, docs site) surfaced as an obscure failure deep in a step. | — | Enforced: `preflight.py` tests every host in `course.json` first; tools print STOP with the host to allow. Rule: never work around it. |
| S3 | A docs mirror run failed midway and left a half-updated mirror that looked complete. | — | `fetch_learn_docs.py` keeps an `INCOMPLETE` marker until a full run finishes, saves raw pages for `--resume`, writes atomically, and always writes a report. |
| S4 | The docset root page overwrote the mirror's own `index.md`. | — | Fixed: the root page is saved as `_docset-root.md`. |
| S5 | Files copied between machines sometimes arrived stale after an edit. | Compare checksums on both sides and copy again. | Rule (TUTOR §8.3 step 9). `record_lesson.py` also refuses a lesson whose checksum changed after its check. |
| S6 | A stale script was run twice and duplicated notes in the memory files. | Verify the script's checksum before running it. | `record_lesson.py` is idempotent and lives in the kit, so there is no per-lesson script to go stale. |
| S7 | A Python package index was blocked, so a pip dependency couldn't be installed. | — | The tools use the standard library only. |
| S8 | An interrupted turn left an unverified draft of the current lesson in the workspace. | Check for stale drafts before writing. | Rule: at the start of a turn, look in `lesson-src/` for a draft of the lesson "Next:" names and decide explicitly whether to continue or replace it. |
| S9 | Different conversations assumed different folder access and asked again for folders already refused. | — | The handover names the two folders needed; course-specific access decisions go in `COURSE.md`. |
| S11 | (kit 2.0.0) `stage.py` fetched a new pin's tag but left the working tree at the old one, and nothing checked the tree for edits. The tools were right (`git show`), but a model that opened or searched files under `_sources/` read another release. | — | Enforced: `stage.py` checks every tree out at its pin and refuses to discard local changes; `preflight.py` STOPs when a tree is off its pin or changed. |
| S12 | (kit 2.0.0) A repository with no tag for the release could not be pinned, and tracking a branch was proposed. | Pin the full commit. | `stage.py` accepts a pin with only a 40-character commit; a branch is never a pin (TUTOR §3.2). |
| S13 | (kit 2.1.0) A samples repository and a docs repository had no tags at all; the current version lived on a branch. | Pin the branch's head commit and record the branch. | `discover.py --branch-source` resolves the head; the commit is the pin, and `preflight.py` notes, without stopping, when the branch moves on. |
| S14 | (kit 2.1.0) The TypeScript and Go composition roots of the samples import an SDK the framework's CLI generates and gitignores, so the API they call was in no repository. | Generate it at stage time. | A `generated` source: `stage.py` runs the command in a temporary copy of each unit and keeps the output with a checksummed manifest; `preflight.py` STOPs when it is stale or edited. |
| S15 | (kit 2.1.0) The framework repository's `global.json` pins the SDK it builds itself with (a newer major than its users), so "auto" would compile snippets against the wrong SDK. | — | `compile_check.sdk_from` names the `global.json` to use (the samples'). |
| S16 | (kit 2.2.0) Course work (plans, catalog, lessons, memory files) had no history: a bad edit or a wrong turn could only be undone by hand. | — | Every course is a git repository: `new_course.py` creates it, `record_lesson.py` commits each lesson, `commit.py` the rest; going back is a new commit, never a rewrite (TUTOR §7). |
| S17 | (kit 2.2.1) A docs repository pinned by commit with sparse paths was cloned in full (475 MB, mostly images) and only then narrowed; on a slow mounted disk the clone could not finish. | Narrow before fetching. | `stage.py` sets the sparse paths first and fetches blobs lazily; the self-test checks that blobs outside the sparse paths were never downloaded. Choose sparse paths that leave out translations and image folders a course does not need. |
| S10 | (2026-11, kit 1.0.1) With `mmdc` missing but `npx` present, `preflight.py` asked npx to fetch the Mermaid CLI; it hung past its 30 s limit and preflight crashed with a traceback instead of printing STOP. Had it worked, it would have reported ok for a setup `check_diagrams.py` refuses. | Look up `mmdc` the same way `check_diagrams.py` does. | Enforced: the self-test fails if preflight prints a traceback. |

## P — Process and content

| # | Problem | Fix | Prevention now |
|---|---|---|---|
| P1 | Requirements appeared after many lessons (patterns coverage, builder guides, diagram levels) and earlier lessons lacked them. | A pattern track was added mid-course. | The requirements are in `TUTOR.md` §9 from the first lesson, and Phase 0 builds the catalog before the syllabus. |
| P2 | Patterns risked being taught from a standard list. | — | Rule (TUTOR §9.1): the catalog is discovered from this technology's source and a pattern is taught where it appears. |
| P3 | Options objects (per-call and construction options) were used throughout but never taught as a pattern. | — | Catalog category `O` and template §9.7; `scan_inventory.py` finds the types and the methods that take them. |
| P4 | A lesson reopened earlier lessons to compare or avoid repetition. | — | Rule (TUTOR §4, prior-knowledge rule): never; the syllabus objectives are the record. |
| P5 | A bridge paragraph named the wrong next lesson. | Check the syllabus first. | Rule (TUTOR §4.9); `record_lesson.py` takes the next id and title explicitly. |
| P6 | Documentation and code comments disagreed with behaviour (a list documented in the reverse order, a remark narrower than the code). | Confirm by reading the code and, where needed, by a run; teach it as a pitfall. | Rule (TUTOR §3.1, §4.7); recorded under "Defects found in official material". |
| P7 | A catalog item's name didn't match what the code does (an "aggregator" that returns the first match). | Correct it in the lesson and the catalog. | Rule (TUTOR §9.1, "Correcting it"). |
| P8 | Starting a fresh conversation needed a hand-written prompt each time. | — | `make_handover.py`, on request. |
| P9 | Chat replies repeated the lesson. | — | Rule: a short note only (coverage, new defects, what is next). |
| P10 | Several lessons were produced in one turn and checks were skipped. | — | Enforced: `record_lesson.py` records only the lesson "Next:" names, and only with a passing check file. |
| P12 | (kit 2.0.0) Lessons skipped parts of the item templates (identity card, permutation matrix, member coverage table…), and practice answers did not match their exercises. | — | Enforced: `check_lesson.py` requires each template part of an owned item as a heading or bold label, and Practice numbered 1..n (2–4) with answers numbered the same. |
| P13 | (kit 2.0.0) Lessons were written from a blank page, and headers, pins, markers and sections drifted from the format. | Start from a skeleton. | `new_lesson.py` writes the source with everything the tools know filled in; `expand` refuses a source with a `@@TODO` left, a quote in a list, or a quote whose citation names another range. Rule (TUTOR §8.3 step 4): fill it with targeted edits. |
| P14 | (kit 2.0.0) The syllabus's catalog duties and the catalog headings disagreed, so a lesson was planned with one set of items and checked against another. | — | Enforced: `coverage_check.py` checks the syllabus `Catalog duties: OWN …; USE …` line per lesson and in `--summary`. |
| P15 | (kit 2.0.0) The rules contradicted each other: the handover forbade opening `lesson-src/` while S8 asks for the current draft to be checked; preflight was required "every turn", including Phase 0 before `course.json` exists. | — | Rule: only the current lesson's own draft may be opened (TUTOR §4, handover); preflight runs once Phase 0 has staged the course. |
| P16 | (kit 2.0.0) Independent reads were made one tool call at a time, which made long sessions slow. | Batch them. | Rule (TUTOR §7, "Working efficiently"; handover). |
| P17 | (kit 2.1.0) Official samples in many languages had to be taught without exception, but the catalog only tracked patterns. | One S item per sample. | Enforced: `coverage_units` in `course.json`, and `coverage_check.py --summary` fails while a sample folder has no assigned S item; template §9.9 and `check_lesson.py` require its parts. |
| P18 | (kit 2.2.0) A samples repository held many overlapping samples, and only some were worth a walkthrough, but the kit demanded every sample folder; excluding them with `exclude` would have hidden the decision. | Skip a sample with its reason. | Enforced: `coverage_units` → `skip` needs a reason per sample, is reported by `--units`, and fails when stale or contradicted by an S item. |
| P11 | (2026-11, kit 1.0.1) A handover written after the plan was approved but before the first lesson told the new conversation to redo Phase 0: `make_handover.py` looked for a `## Status` heading the syllabus doesn't have, and the draft line "not yet approved" contains the word "approved". | The status must begin with "Approved". | Enforced: `make_handover.py` reads the `Status:` line; the self-test covers draft and approved. Rule: TUTOR §7 step 8 sets the line. |
