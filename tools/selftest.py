#!/usr/bin/env python3
"""Offline self-test of the kit. Run it after changing any tool:   python tools/selftest.py

Builds a throwaway course in a temporary folder around a tiny local git repository, then drives the tools the way a
lesson does: stage, expand, check, record (twice, to prove idempotence), handover; plus negative cases that must
fail. Needs only Python and git. Diagrams are linted but not rendered unless the Mermaid CLI is installed.
Prints PASS or FAIL per step; exit code 1 if any step fails.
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

LESSON = """# L00 — A builder that folds steps

> Module 1 · basics · **core**
> Pins: `demo` at `v1.0.0`.
> Code in this lesson is quoted verbatim from those sources.

**Builds on:** none

## Why a builder at all

The builder collects steps and folds them into one function, `demo/src/PipelineBuilder.cs`, lines 7–11:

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

## Practice

1. Predict the result of two steps.

<details><summary>Answers</summary>

1. They run in order.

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

        (course / "course.json").write_text(json.dumps({
            "kit_version": "1", "course": {"id": "selftest", "title": "Self-test course", "technology": "Demo", "language": "csharp"},
            "sources": {"demo": {"kind": "git", "url": repo.as_uri(), "role": "primary"}},
            "pin_sets": [{"name": "1.0.0", "sources": {"demo": {"tag": "v1.0.0", "commit": commit[:7]}}}],
            "hosts": []}, indent=2), encoding="utf-8")
        cat = course / "catalog.md"
        cat.write_text(cat.read_text(encoding="utf-8").replace("## Part B: Builders\n", "## Part B: Builders\n\n### B01 · PipelineBuilder — lesson L00\nAnchor: `demo/src/PipelineBuilder.cs`.\n"), encoding="utf-8")

        rc, out = tool("stage.py", "--course", course, "--skip-docs")
        step("stage clones the pinned source and verifies the commit", rc == 0 and "source demo" in out and "PROBLEM" not in out, out)
        rc, out = tool("preflight.py", "--course", course, "--no-network")
        ok = "source demo" in out and "STOP  " not in "\n".join(l for l in out.splitlines() if l.startswith("source"))
        step("preflight sees the source at its pin", ok, out)
        step("preflight reports, never crashes, whatever tools are missing", rc in (0, 2) and "Traceback" not in out, out)
        rc, out = tool("coverage_check.py", "--list", "L00", "--course", course)
        step("coverage_check lists the owned item", rc == 0 and "OWN  B01" in out, out)
        rc, out = tool("scan_inventory.py", "--course", course)
        step("scan_inventory finds the builder", rc == 0 and "PipelineBuilder" in out, out)

        src = course / "lesson-src" / "L00-builder.src.md"
        src.write_text(LESSON, encoding="utf-8", newline="\n")
        lesson = course / "lessons" / "L00-builder.md"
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
        before = [f.read_bytes() for f in (prog, course / "glossary.md", cat)]
        rc, out = tool("record_lesson.py", rec, "--course", course)
        step("record_lesson is idempotent", rc == 0 and before == [f.read_bytes() for f in (prog, course / "glossary.md", cat)], out)
        lesson.write_text(lesson.read_text(encoding="utf-8") + "\nedited\n", encoding="utf-8")
        rec2 = course / "lesson-src" / "L01.record.json"
        rec2.write_text(json.dumps({"lesson": "L01", "title": "Next thing", "next": ""}), encoding="utf-8")
        rc, out = tool("record_lesson.py", rec2, "--course", course)
        step("record_lesson refuses an unchecked lesson", rc != 0 and "check_lesson" in out, out)

        rc, out = tool("make_handover.py", "--kit-path", r"D:\kit", "--course-path", r"D:\course", "--course", course, "--note", "none")
        step("make_handover writes the prompt", rc == 0 and "next is **L01 Next thing**" in out and r"D:\kit" in out and (course / "HANDOVER.md").exists(), out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\nSELFTEST: {sum(results)} passed, {len(results) - sum(results)} failed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
