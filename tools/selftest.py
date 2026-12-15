#!/usr/bin/env python3
"""Offline self-test of the kit. Run it after changing any tool:   python tools/selftest.py [--keep]

Builds a throwaway course in a temporary folder around a tiny local git repository, then drives the tools the way a
lesson does: stage, expand, check, record (twice, to prove idempotence), handover; plus negative cases that must
fail. Needs only Python and git. Diagrams are linted but not rendered unless the Mermaid CLI is installed.
Prints PASS or FAIL per step; exit code 1 if any step fails. --keep leaves the fixture course for inspection.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
results = []


def step(name, ok, detail=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"\n      {detail}" if detail and not ok else ""))


def tool(name, *args, cwd=None):
    r = subprocess.run([sys.executable, str(HERE / name), *map(str, args)], capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout + r.stderr


def git(*args, cwd):
    subprocess.run(["git", "-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", *args], cwd=cwd,
                   check=True, capture_output=True)


SOURCE = """namespace Demo;

public sealed class PipelineBuilder
{
    private readonly List<Func<string, string>> _steps = [];

    public PipelineBuilder Use(Func<string, string> step)
    {
        _steps.Add(step);
        return this;
    }

    public Func<string, string> Build() => input => _steps.Aggregate(input, (value, step) => step(value));
}
"""

GEN = """import pathlib
text = pathlib.Path("app.txt").read_text()
out = pathlib.Path(".gen")
out.mkdir(exist_ok=True)
(out / "sdk.txt").write_text("SDK for " + text)
"""

LESSON = """# L00 — A builder that folds steps

> Module 1 · basics · **core**
> Pins: `demo` at `v1.0.0`.
> Code in this lesson is quoted verbatim from those sources.

**Builds on:** none

## Why a builder at all

The builder collects steps with `Use` and folds them into one function, `demo/src/PipelineBuilder.cs`, lines 7–11:

@@QUOTE demo/src/PipelineBuilder.cs 7 11 csharp@@

`Build` applies them in registration order (`demo/src/PipelineBuilder.cs`, line 13). <!-- cat: B01 -->

Illustrative — not compiled.

```csharp
var run = new PipelineBuilder().Use(s => s.Trim()).Build();
```

The diagram shows the order in which registered steps run.

```mermaid
flowchart LR
  input["input"] --> s1["step 1"] --> s2["step 2"] --> out["result"]
```

The takeaway: the first step registered is the first to run.

**Identity card.** One entry point, the constructor.

**Usage-group map.** One group: `Use`.

**Permutation matrix.** Only the eager instance exists.

**Under the hood.** `Build` folds the list.

**Extending the builder.** Add an extension method that calls `Use`.

**Member coverage.** `Use` and `Build`, both shown above.

## Practice

**1.** Predict the result of two steps.

**2.** Find where the steps are stored.

<details><summary>Answers</summary>

**1.** They run in order.

**2.** In the list field.

</details>

---

### Verified against

- `demo` at `v1.0.0`.
"""


def main():
    if not shutil.which("git"):
        sys.exit("git is required for the self-test")
    tmp = Path(tempfile.mkdtemp(prefix="kit-selftest-"))
    try:
        repo = tmp / "upstream"
        (repo / "src").mkdir(parents=True)
        (repo / "src" / "PipelineBuilder.cs").write_text(SOURCE, encoding="utf-8", newline="\n")
        git("init", "-q", cwd=repo)
        git("add", ".", cwd=repo)
        git("commit", "-q", "-m", "v1", cwd=repo)
        git("tag", "v1.0.0", cwd=repo)
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()

        course = tmp / "course"
        rc, out = tool("new_course.py", "--course", course, "--title", "Self-test course")
        step("new_course creates the skeleton", rc == 0 and (course / "progress.md").exists(), out)
        rc, out = tool("new_course.py", "--course", course, "--title", "x")
        step("new_course refuses to overwrite", rc != 0, out)
        log = subprocess.run(["git", "-C", str(course), "log", "--format=%s"], capture_output=True, text=True).stdout
        step("new_course makes the course a git repository with a first commit",
             (course / ".git").exists() and log.startswith("Phase 0: scaffold") and "_sources/" in (course / ".gitignore").read_text(encoding="utf-8"), out + log)
        plain = tmp / "plain"
        rc, out = tool("new_course.py", "--course", plain, "--title", "No git", "--no-git")
        step("new_course --no-git makes no repository", rc == 0 and not (plain / ".git").exists(), out)
        rc, out = tool("commit.py", "-m", "x", "--course", plain)
        step("commit.py refuses a folder that is not a course repository", rc != 0 and "--git-only" in out, out)
        rc, out = tool("new_course.py", "--course", plain, "--git-only")
        step("new_course --git-only puts an existing course under git", rc == 0 and (plain / ".git").exists() and "first commit" in out, out)

        (course / "course.json").write_text(json.dumps({
            "kit_version": "1", "course": {"id": "selftest", "title": "Self-test course", "technology": "Demo", "language": "csharp"},
            "sources": {"demo": {"kind": "git", "url": repo.as_uri(), "role": "primary"}},
            "pin_sets": [{"name": "1.0.0", "sources": {"demo": {"tag": "v1.0.0", "commit": commit[:7]}}}],
            "hosts": []}, indent=2), encoding="utf-8")
        syl = course / "syllabus.md"
        syl.write_text(syl.read_text(encoding="utf-8").split("## Modules and lessons")[0].replace(
            "(one line: the lesson ids in the order they are delivered, e.g. L00 → L01 → … ; upgrade lessons are inserted here)",
            "L00 → L01") + "## Module 1 · basics\n\n**L00 · A builder that folds steps** — core\n- Objectives: fold steps.\n"
            "- Prerequisites: none\n- Primary sources: `demo/src/PipelineBuilder.cs`\n- Catalog duties: OWN B01; USE none\n\n"
            "**L01 · Next thing** — core\n- Prerequisites: L00\n- Catalog duties: OWN none; USE none\n", encoding="utf-8")
        cat = course / "catalog.md"
        cat.write_text(cat.read_text(encoding="utf-8").replace("## Part B: Builders\n", "## Part B: Builders\n\n### B01 · PipelineBuilder — lesson L00\nAnchor: `demo/src/PipelineBuilder.cs`.\n"), encoding="utf-8")

        rc, out = tool("commit.py", "-m", "Phase 0: plan", "--course", course)
        step("commit.py commits the course's changes", rc == 0 and "committed" in out and "Phase 0: plan" in out, out)
        rc, out = tool("commit.py", "-m", "again", "--course", course)
        step("commit.py says when there is nothing to commit", rc == 0 and "nothing to commit" in out, out)
        rc, out = tool("stage.py", "--course", course, "--skip-docs")
        step("stage clones the pinned source and verifies the commit", rc == 0 and "source demo" in out and "PROBLEM" not in out, out)
        demo = course / "_sources" / "demo"
        head = subprocess.run(["git", "-C", str(demo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        step("stage leaves the working tree at the pinned commit", head == commit and "working tree demo" in out, out)
        rc, out = tool("preflight.py", "--course", course, "--no-network")
        ok = "source demo" in out and "STOP  " not in "\n".join(l for l in out.splitlines() if l.startswith("source"))
        step("preflight sees the source at its pin", ok, out)
        status = subprocess.run(["git", "-C", str(course), "status", "--porcelain"], capture_output=True, text=True).stdout
        step("the course's .gitignore keeps staged sources and builds out of git", "_sources" not in status and "compile-check" not in status, status)
        step("preflight reports the course's last commit", "course history" in out and "last commit" in out, out)
        step("preflight reports, never crashes, whatever tools are missing", rc in (0, 2) and "Traceback" not in out, out)
        rc, out = tool("coverage_check.py", "--list", "L00", "--course", course)
        step("coverage_check lists the owned item", rc == 0 and "OWN  B01" in out, out)
        rc, out = tool("scan_inventory.py", "--course", course)
        step("scan_inventory finds the builder", rc == 0 and "PipelineBuilder" in out, out)

        (demo / "src" / "PipelineBuilder.cs").write_text(SOURCE + "// edited\n", encoding="utf-8", newline="\n")
        rc, out = tool("preflight.py", "--course", course, "--no-network")
        step("preflight stops on local changes in a source's working tree", rc == 2 and "working tree demo" in out and "local change" in out, out)
        rc, out = tool("stage.py", "--course", course, "--skip-docs")
        kept = "// edited" in (demo / "src" / "PipelineBuilder.cs").read_text(encoding="utf-8")
        step("stage reports local changes and does not discard them", rc != 0 and "local change" in out and kept, out)
        subprocess.run(["git", "-C", str(demo), "checkout", "--", "."], check=True)

        rc, out = tool("new_lesson.py", "L00", "--course", course)
        skel = course / "lesson-src" / "L00-a-builder-that-folds-steps.src.md"
        sk = skel.read_text(encoding="utf-8") if skel.exists() else ""
        step("new_lesson writes a skeleton from syllabus, catalog and pins",
             rc == 0 and sk.startswith("# L00 — A builder that folds steps") and "`demo` at `v1.0.0`" in sk
             and "<!-- cat: B01 -->" in sk and "**Permutation matrix.**" in sk and "L01 Next thing" in sk, out)
        rc, out = tool("new_lesson.py", "L00", "--course", course)
        step("new_lesson refuses to overwrite a draft", rc != 0 and "already exists" in out, out)
        rc, out = tool("lesson_quotes.py", "expand", skel, course / "lessons" / "skel.md", "--course", course)
        step("expand refuses a source with @@TODO left", rc != 0 and "unfinished" in out and not (course / "lessons" / "skel.md").exists(), out)
        skel.unlink()

        src = course / "lesson-src" / "L00-builder.src.md"
        lesson = course / "lessons" / "L00-builder.md"
        src.write_text(LESSON.replace("lines 7–11:", "lines 7–10:"), encoding="utf-8", newline="\n")
        rc, out = tool("lesson_quotes.py", "expand", src, lesson, "--course", course)
        step("expand refuses a quote whose paragraph cites another range", rc != 0 and "must end its citations with" in out, out)
        src.write_text(LESSON, encoding="utf-8", newline="\n")
        rc, out = tool("lesson_quotes.py", "expand", src, lesson, "--course", course)
        step("expand copies the quoted lines", rc == 0 and "_steps.Add(step);" in lesson.read_text(encoding="utf-8"), out)
        mm = [] if shutil.which("mmdc") or shutil.which("mmdc.cmd") else ["--no-mmdc"]
        rc, out = tool("check_lesson.py", "L00", lesson, "--course", course, *mm)
        step("check_lesson passes a correct lesson" + (" (diagrams linted only: mmdc not installed)" if mm else ""), rc == 0 and "ALL CHECKS PASSED" in out, out)

        bad = course / "lessons" / "bad.md"
        bad.write_text(lesson.read_text(encoding="utf-8").replace("_steps.Add(step);", "_steps.Add( step );"), encoding="utf-8")
        rc, out = tool("lesson_quotes.py", "verify", bad, "--course", course)
        step("verify catches an edited quote", rc == 1 and "MISMATCH" in out, out)
        bad.write_text(lesson.read_text(encoding="utf-8").replace("(`demo/src/PipelineBuilder.cs`, line 13)", "(line 13 of `demo/src/PipelineBuilder.cs`)"), encoding="utf-8")
        rc, out = tool("lesson_quotes.py", "verify", bad, "--course", course)
        step("verify rejects 'line N of path'", rc == 1 and "FORBIDDEN FORM" in out, out)
        good = lesson.read_text(encoding="utf-8")
        negatives = [
            ("verify rejects a line reference whose sentence names a member not on that line",
             ("`Build` applies them", "`Use` applies them"), "lesson_quotes.py", "ANCHOR MISMATCH"),
            ("verify rejects a line reference whose sentence names no member",
             ("`Build` applies them", "It applies them"), "lesson_quotes.py", "UNANCHORED"),
            ("verify rejects a quote whose citing sentence names nothing in it",
             ("collects steps with `Use` and", "collects steps and"), "lesson_quotes.py", "UNANCHORED"),
            ("verify rejects an open range", ("line 13).", "lines 13– )."), "lesson_quotes.py", "OPEN RANGE"),
            ("check_lesson rejects answers that don't match the exercises", ("**2.** In the list field.", ""), "check_lesson.py", "answers are numbered"),
            ("check_lesson rejects a missing template part of an owned builder",
             ("**Permutation matrix.**", "Permutations:"), "check_lesson.py", "'Permutation matrix'"),
        ]
        for name, (old, new), which, expect in negatives:
            bad.write_text(good.replace(old, new), encoding="utf-8")
            args = ("verify", bad, "--course", course) if which == "lesson_quotes.py" else ("L00", bad, "--course", course, "--no-mmdc")
            rc, out = tool(which, *args)
            step(name, rc != 0 and expect in out, out)
        syl.write_text(syl.read_text(encoding="utf-8").replace("OWN B01; USE none", "OWN none; USE none"), encoding="utf-8")
        rc, out = tool("coverage_check.py", "L00", lesson, "--course", course)
        step("coverage_check rejects syllabus duties that disagree with the catalog", rc == 1 and "DUTIES" in out and "B01" in out, out)
        syl.write_text(syl.read_text(encoding="utf-8").replace("OWN none; USE none\n\n**L01", "OWN B01; USE none\n\n**L01"), encoding="utf-8")
        rc, out = tool("coverage_check.py", "--summary", "--course", course)
        step("coverage_check --summary agrees with the syllabus", rc == 0 and "0 disagreement" in out, out)
        bad.write_text(lesson.read_text(encoding="utf-8").replace("The takeaway:", "Note:").replace('s1["step 1"]', 's1["List<T>"]'), encoding="utf-8")
        rc, out = tool("check_diagrams.py", bad, "--no-mmdc")
        step("diagram lint catches a missing takeaway and angle-bracket generics", rc == 1 and "E7" in out and "E4" in out, out)
        bad.write_text(lesson.read_text(encoding="utf-8").replace("<!-- cat: B01 -->", ""), encoding="utf-8")
        rc, out = tool("coverage_check.py", "L00", bad, "--course", course)
        step("coverage_check catches a missing marker", rc == 1 and "MISSING marker: B01" in out, out)
        bad.unlink()

        handover = ("make_handover.py", "--kit-path", r"D:\kit", "--course-path", r"D:\course", "--course", course)
        rc, out = tool(*handover)
        step("make_handover treats a draft syllabus as Phase 0", rc == 0 and "Phase 0 is not finished" in out, out)
        syl = course / "syllabus.md"
        draft = syl.read_text(encoding="utf-8")
        syl.write_text(draft.replace(draft.split("\n")[2], "Status: Approved 2026-01-01"), encoding="utf-8")
        rc, out = tool(*handover)
        step("make_handover sees an approval before any lesson is delivered", rc == 0 and "Deliver the lesson named above" in out, out)

        rec = course / "lesson-src" / "L00.record.json"
        rec.write_text(json.dumps({"lesson": "L00", "title": "A builder that folds steps", "next": "L01 Next thing",
                                   "defects": ["L00 (docs): example defect."], "workflow_notes": ["example note."],
                                   "glossary": [{"term": "Fold", "definition": "Apply steps in order.", "source": "demo/src/PipelineBuilder.cs"}],
                                   "catalog_notes": [{"id": "B01", "note": "Build folds in registration order."}]}), encoding="utf-8")
        prog = course / "progress.md"
        prog.write_text(prog.read_text(encoding="utf-8").replace("- Next: L00 (title from syllabus.md)", "- Next: L00 A builder that folds steps"), encoding="utf-8")
        rc, out = tool("record_lesson.py", rec, "--course", course)
        text = prog.read_text(encoding="utf-8")
        step("record_lesson updates the memory files", rc == 0 and "- [x] L00 " in text and "- Next: L01 Next thing" in text and "example defect" in text, out)
        subj = subprocess.run(["git", "-C", str(course), "log", "-1", "--format=%s"], capture_output=True, text=True).stdout.strip()
        tracked = subprocess.run(["git", "-C", str(course), "ls-files"], capture_output=True, text=True).stdout
        step("record_lesson commits the recorded lesson with its memory files",
             subj == "L00 A builder that folds steps: lesson recorded" and "lessons/L00-builder.md" in tracked and ".checks/L00.json" in tracked, out + subj)
        before = [f.read_bytes() for f in (prog, course / "glossary.md", cat)]
        rc, out = tool("record_lesson.py", rec, "--course", course)
        step("record_lesson is idempotent", rc == 0 and before == [f.read_bytes() for f in (prog, course / "glossary.md", cat)] and "nothing to commit" in out, out)
        lesson.write_text(lesson.read_text(encoding="utf-8") + "\nedited\n", encoding="utf-8")
        rec2 = course / "lesson-src" / "L01.record.json"
        rec2.write_text(json.dumps({"lesson": "L01", "title": "Next thing", "next": ""}), encoding="utf-8")
        rc, out = tool("record_lesson.py", rec2, "--course", course)
        step("record_lesson refuses an unchecked lesson", rc != 0 and "check_lesson" in out, out)

        rc, out = tool("make_handover.py", "--kit-path", r"D:\kit", "--course-path", r"D:\course", "--course", course, "--note", "none")
        step("make_handover writes the prompt", rc == 0 and "next is **L01 Next thing**" in out and r"D:\kit" in out and (course / "HANDOVER.md").exists(), out)
        step("make_handover names the course's last commit", "git repository; last commit" in out, out)

        # re-pin to a commit that has no tag: stage moves the working tree, preflight accepts it
        (repo / "src" / "PipelineBuilder.cs").write_text(SOURCE + "// v1.1\n", encoding="utf-8", newline="\n")
        git("commit", "-q", "-am", "v1.1", cwd=repo)
        commit2 = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
        cfg = json.loads((course / "course.json").read_text(encoding="utf-8"))
        cfg["pin_sets"].append({"name": "1.1.0", "sources": {"demo": {"commit": commit2}}})
        (course / "course.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        rc, out = tool("stage.py", "--course", course, "--skip-docs")
        head = subprocess.run(["git", "-C", str(demo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        step("stage re-pins to a commit without a tag and moves the working tree", rc == 0 and head == commit2, out)
        rc, out = tool("preflight.py", "--course", course, "--no-network")
        step("preflight accepts the re-pinned working tree",
             all("STOP" not in l for l in out.splitlines() if l.startswith(("source demo", "working tree demo"))), out)
        rc, out = tool("check_lesson.py", "L00", lesson, "--course", course, "--no-mmdc")
        step("check_lesson asks for the commit of a pin without a tag", rc == 1 and f"commit {commit2[:7]}" in out and "Traceback" not in out, out)
        rc, out = tool("new_lesson.py", "L01", "--course", course)
        sk = next((course / "lesson-src").glob("L01-*.src.md")).read_text(encoding="utf-8") if rc == 0 else ""
        step("new_lesson names a pin without a tag by its commit", f"`demo` at commit `{commit2[:7]}`" in sk and "Builds on:** L00 A builder" in sk, out)

        # ---- polyglot and samples features (kit 2.1): branch pin, generated source, language profile, coverage units
        for name, text in (("apps/one/app.txt", "one\n"), ("apps/two/app.txt", "two\n"),
                           ("apps/one/gen.py", GEN), ("apps/two/gen.py", GEN), ("apps/one/helper.py", "VALUE = 1\n")):
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(text, encoding="utf-8", newline="\n")
        git("add", ".", cwd=repo)
        git("commit", "-q", "-m", "apps", cwd=repo)
        commit3 = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
        branch = subprocess.run(["git", "branch", "--show-current"], cwd=repo, capture_output=True, text=True).stdout.strip()
        cfg = json.loads((course / "course.json").read_text(encoding="utf-8"))
        cfg["pin_sets"].append({"name": "1.2.0", "sources": {"demo": {"commit": commit3, "branch": branch}}})
        cfg["sources"]["gen"] = {"kind": "generated", "dir": "generated/gen", "from": "demo", "units": ["apps/*/app.txt"],
                                 "command": [sys.executable, "gen.py"], "collect": [".gen"], "tool": [sys.executable, "--version"]}
        cfg["compile_check"] = {"profiles": {
            "py": {"fence_langs": ["python", "py"], "snippet": "snippet.py", "check": ["{python}", "{kit}/tools/lang/pycheck.py", "{file}"],
                   "run": ["{python}", "{file}"]},
            "pybase": {"base": "demo/apps/one", "snippet": "snippet.py", "check": ["{python}", "{kit}/tools/lang/pycheck.py", "{file}"]}}}
        cfg["coverage_units"] = [{"source": "demo", "dirs": ["apps/*"], "kind": "S"}]
        (course / "course.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        cfg["sources"]["thin"] = {"kind": "git", "url": repo.as_uri(), "role": "docs", "sparse": ["apps/two"]}
        cfg["pin_sets"][-1]["sources"]["thin"] = {"commit": commit3, "branch": branch}
        (course / "course.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        git("config", "uploadpack.allowFilter", "true", cwd=repo)
        rc, out = tool("stage.py", "--course", course, "--skip-docs")
        thin = course / "_sources" / "thin"
        missing = subprocess.run(["git", "-C", str(thin), "rev-list", "--objects", "--missing=print", "HEAD"],
                                 capture_output=True, text=True).stdout
        step("stage downloads and checks out only the sparse paths of a source pinned by commit",
             (thin / "apps" / "two" / "app.txt").exists() and not (thin / "src").exists() and not (thin / "apps" / "one").exists()
             and any(l.startswith("?") for l in missing.splitlines()), out + missing)
        gen_file = course / "generated" / "gen" / "apps" / "one" / ".gen" / "sdk.txt"
        step("stage generates a source from each unit in a temporary copy, leaving the clone clean",
             "generated gen                          ok" in out and gen_file.exists() and gen_file.read_text(encoding="utf-8").startswith("SDK for one")
             and not (demo / "apps" / "one" / ".gen").exists(), out)
        step("stage builds a compile profile with base files from a source at its pin",
             (course / "tools" / "compile-check" / "pybase" / "helper.py").exists() and "compile profile py" in out, out)
        def stops(text):  # STOP rows other than tools this machine may lack (the Mermaid CLI)
            return [l for l in text.splitlines() if "  STOP  " in l and not l.startswith("mmdc")]
        rc, out = tool("preflight.py", "--course", course)
        step("preflight accepts a branch pin at the branch head, and the generated source",
             not stops(out) and f"{branch} is still at the pin" in out and "generated gen" in out, out)
        gen_file.write_text("edited\n", encoding="utf-8")
        rc, out = tool("preflight.py", "--course", course, "--no-network")
        step("preflight stops when a generated file was edited", rc == 2 and "changed or missing since generation" in out, out)
        rc, out = tool("stage.py", "--course", course, "--skip-docs")
        step("stage regenerates an edited generated source", "generated gen                          ok" in out and gen_file.read_text(encoding="utf-8").startswith("SDK for one"), out)
        (repo / "apps" / "one" / "app.txt").write_text("one, later\n", encoding="utf-8")
        git("commit", "-q", "-am", "later", cwd=repo)
        rc, out = tool("preflight.py", "--course", course)
        step("preflight notes, without stopping, that the tracked branch moved on", not stops(out) and "has moved on" in out and "\nnote: branch demo" in out, out)

        poly = course / "lessons" / "poly.md"
        poly.write_text("Illustrative — compile-checked against the course pins, and run with no services.\n\n```python\n"
                        "import json\nprint(json.dumps({'ok': True}))\n```\n\n"
                        "Illustrative — compile-checked against the course pins, not run.\n\n```python\nimport not_a_module_anywhere\n```\n\n"
                        "Illustrative — compile-checked against the course pins, not run.\n\n```py pybase\nfrom helper import VALUE\nprint(VALUE)\n```\n\n"
                        "Illustrative — compile-checked against the course pins, not run.\n\n```go\npackage main\n```\n", encoding="utf-8")
        rc, out = tool("compile_check.py", poly, "--run", "--course", course)
        step("compile_check checks and runs Python with a profile, picks a named profile, and fails unknown imports and languages",
             rc == 1 and '{"ok": true}' in out and "does not resolve" in out and "(profile pybase)" in out
             and "no compile-check profile for ```go" in out and "COMPILE CHECK: 2 passed, 2 failed" in out, out)

        rc, out = tool("coverage_check.py", "--summary", "--course", course)
        step("coverage_check reports sample folders that no S item teaches", rc == 1 and "UNTAUGHT: `demo/apps/one`" in out and "2 untaught" in out, out)
        cfg = json.loads((course / "course.json").read_text(encoding="utf-8"))
        cfg["coverage_units"][0]["skip"] = {"apps/two": "same scenario as one", "apps/gone": "renamed upstream", "apps/one/x": ""}
        (course / "course.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        rc, out = tool("coverage_check.py", "--summary", "--course", course)
        step("coverage_check does not ask for a skipped sample, and reports a stale or unexplained skip",
             rc == 1 and "UNTAUGHT: `demo/apps/one`" in out and "`demo/apps/two` has no" not in out and "1 skipped with a reason" in out
             and "`demo/apps/gone` is not a unit at the pin" in out and "`demo/apps/one/x` is not a unit" in out, out)
        cfg["coverage_units"][0]["skip"] = {"apps/two": "same scenario as one", "apps/one": " "}
        (course / "course.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        rc, out = tool("coverage_check.py", "--summary", "--course", course)
        step("coverage_check rejects a skip without a reason", rc == 1 and "`demo/apps/one` has no reason" in out, out)
        cfg["coverage_units"][0]["skip"] = {"apps/two": "same scenario as one"}
        (course / "course.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        rc, out = tool("coverage_check.py", "--units", "--course", course)
        step("coverage_check --units lists each candidate as taught or skipped with its reason",
             rc == 0 and "teach   demo/apps/one  — no item yet" in out and "skip    demo/apps/two  — same scenario as one" in out, out)
        rc, out = tool("scan_inventory.py", "--source", "demo", "--course", course)
        step("scan_inventory shows each sample's plan", "| `demo/apps/two` | skip: same scenario as one |" in out and "| `demo/apps/one` | teach |" in out, out)
        cat.write_text(cat.read_text(encoding="utf-8").replace("## Part X", "## Part S: Samples\n\n### S01 · Two apps — lesson L01\n"
                       "Anchors: `demo/apps/one`, `demo/apps/two/app.txt`.\n\n## Part X"), encoding="utf-8")
        syl.write_text(syl.read_text(encoding="utf-8").replace("- Prerequisites: L00\n- Catalog duties: OWN none; USE none",
                       "- Prerequisites: L00\n- Catalog duties: OWN S01; USE none"), encoding="utf-8")
        rc, out = tool("coverage_check.py", "--summary", "--course", course)
        step("coverage_check rejects a skipped sample that an S item teaches", rc == 1 and "SKIPPED BUT TAUGHT: `demo/apps/two`" in out and "S01" in out, out)
        del cfg["coverage_units"][0]["skip"]
        (course / "course.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        rc, out = tool("coverage_check.py", "--summary", "--course", course)
        step("coverage_check accepts every unit once an assigned S item names it", rc == 0 and "0 untaught" in out, out)
        rc, out = tool("new_lesson.py", "L01", "--force", "--course", course)
        sk = next((course / "lesson-src").glob("L01-*.src.md")).read_text(encoding="utf-8") if rc == 0 else ""
        step("new_lesson lays out the sample walkthrough template for an S item",
             "**Composition root.**" in sk and "**Every project.**" in sk and "<!-- cat: S01 -->" in sk, out)
    finally:
        if "--keep" in sys.argv:
            print(f"kept the fixture in {tmp}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"\nSELFTEST: {sum(results)} passed, {len(results) - sum(results)} failed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
