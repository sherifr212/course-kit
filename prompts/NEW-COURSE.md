# Prompt: start a new course

Copy everything below the line into a new conversation, fill the values at the top, and connect the two folders
when asked. Leave a value empty if you don't have it; the tutor will ask or research it.

---

Start a new course with my course kit.

- Technology or library: <name>
- Repositories: <one or more git URLs; the first is the technology's own>
- Repositories without release tags: <key=URL@branch for each samples or docs repository pinned to a branch's head
  commit, e.g. samples=https://github.com/org/samples@main; leave empty if none>
- Samples to teach one by one: <the samples repository key and which folders are samples, e.g. samples: samples/*;
  add "propose which to teach" when only some should be taught, or name them>
- Documentation: <site URL or docs repository; leave empty if it lives in the repositories above>
- Kit folder on my computer: <path, e.g. D:\repo\course-kit>
- Course folder to create: <path, e.g. D:\repo\<technology>-study>

Optional (defaults apply if empty):
- Packages to anchor on: <NuGet ids; default: found from the repository>
- Version: <default: latest stable release>
- Language: <default: C#; for polyglot material, the main language first, then every other language to teach>
- In scope / out of scope: <default: you propose, I confirm>

What I want you to do:

1. Ask me once for access to the kit folder and the course folder's parent if they are not connected. Read the
   kit's `TUTOR.md` in full and `LESSONS-LEARNED.md`. They are the rules; follow them exactly.
2. Run Phase 0 from `TUTOR.md` §7, with the kit's tools, where the tools run (my computer):
   `new_course.py` → `discover.py` → decide which dependencies to mirror → mirror the docs → `stage.py` →
   `scan_inventory.py` → choose with me which samples to teach (`coverage_check.py --units`) → build `catalog.md` →
   write `syllabus.md`, `COURSE.md`, `progress.md` → `coverage_check.py --summary` passes. The course folder is a
   git repository from the start; commit after each step.
3. If any tool prints STOP (a host that is not allowed, a missing tool, a folder that is not connected), report
   exactly what it printed and wait for me. Do not work around it.
4. Stop at the approval gate and give me the one-page plan: pins and how each was verified, dependencies mirrored
   and left out, docs mirrored, scope, learner profile, syllabus outline, every NEEDS CONFIRMATION line as a direct
   question, and the hosts and tools required. Write no lesson before I approve.
5. After I approve: record the approval, then wait. Each time I say "Continue", deliver exactly one lesson per
   `TUTOR.md` §8. When I say "handover", run `make_handover.py` and give me its output.
