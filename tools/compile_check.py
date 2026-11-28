#!/usr/bin/env python3
"""Compile-check (and optionally run) the illustrative snippets of a lesson, in every language the course teaches.

  compile_check.py <lesson.md> [--run] [--keep] [--course DIR]

Every fenced block whose preceding paragraph contains "Illustrative — compile-checked" is checked on its own with a
compile-check PROFILE chosen by the block's fence:
  ```csharp                the profile whose fence_langs contain the language (C#: the default "csharp" profile)
  ```ts ts-apphost         a second word that names a profile selects it explicitly
Profiles (course.json "compile_check"):
  - the default C# profile is compile_check itself: tools/compile-check/CompileCheck.csproj (stage.py), dotnet build;
  - "profiles": {name: {...}} adds more. kind "dotnet" is another .NET project (its own project_sdk and packages,
    e.g. an Aspire AppHost); kind "command" (the default) is any language: stage.py builds its folder
    tools/compile-check/<name>/ once (base files from a source at its pin, overlay, files, setup commands), and each
    block is written to the profile's "snippet" path in that folder and checked with its "check" command.
    Placeholders: {file} the snippet, {dir} the folder, {python}, {venv_python} ({dir}/.venv), {kit}; in "snippet",
    {java_path} becomes <package path>/<public type>.java.
A block must be a complete program or module for its profile.

  --run   also runs each block whose paragraph says "and run" (the profile's "run" command, or dotnet run), with a
          120 s limit, and prints its output so the lesson can report it. Runs must not need the network or
          credentials (use stubs).

Blocks marked "Illustrative — not compiled" are skipped and counted (allowed only for fragments of 10 lines or fewer;
longer ones fail). A compile-checked block whose language has no profile fails. Exit code 1 if any block fails.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from kit import Course, Stop, expand_cmd, fenced_blocks, find_tool, pop_course_arg, read_norm

MARK_CHECK = "Illustrative — compile-checked"
MARK_SKIP = "Illustrative — not compiled"


def profiles(course):
    cc = course.cfg.get("compile_check") or {}
    base = course.root / "tools" / "compile-check"
    out = {}
    if cc.get("packages") is not None or cc.get("sdk"):
        out["csharp"] = {"kind": "dotnet", "fence_langs": cc.get("fence_langs", ["csharp", "cs"]), "dir": base}
    for name, p in cc.get("profiles", {}).items():
        out[name] = {**p, "dir": base / name}
    return out


def pick(profs, info):
    words = info.split()
    lang = words[0] if words else ""
    for w in words[1:]:
        if w in profs:
            return w
    return next((n for n, p in profs.items() if lang in p.get("fence_langs", [])), None)


def snippet_path(prof, body):
    rel = prof.get("snippet", "snippet.txt")
    if "{java_path}" in rel:
        text = "\n".join(body)
        pkg = re.search(r"^\s*package\s+([\w.]+)\s*;", text, flags=re.M)
        cls = re.search(r"public\s+(?:(?:final|abstract|sealed)\s+)*(?:class|record|interface|enum)\s+(\w+)", text)
        rel = rel.replace("{java_path}", ("/".join(pkg.group(1).split(".")) + "/" if pkg else "") + (cls.group(1) if cls else "Snippet") + ".java")
    return prof["dir"] / rel


def check_dotnet(prof, body, dotnet, env, work, lno, do_run):
    d = work / f"b{lno}"
    d.mkdir()
    shutil.copy(prof["dir"] / "CompileCheck.csproj", d / "CompileCheck.csproj")
    (d / "Program.cs").write_text("\n".join(body) + "\n", encoding="utf-8")
    r = subprocess.run([dotnet, "build", "-nologo", "-v", "q", "-clp:NoSummary"], cwd=d, env=env, capture_output=True, text=True)
    out = r.stdout + r.stderr
    if r.returncode != 0 and ("NU1301" in out or "Unable to load the service index" in out):
        raise Stop("NuGet restore could not reach the package source", "allow api.nuget.org for the shell that runs the tools, then retry")
    errs = sorted({l.strip() for l in r.stdout.splitlines() if ": error " in l})
    errs = [e[e.find("Program.cs"):] if "Program.cs" in e else e for e in errs[:15] or r.stdout.splitlines()[-15:]]
    ran = None
    if r.returncode == 0 and do_run:
        ran = subprocess.run([dotnet, "run", "--no-build"], cwd=d, env=env, capture_output=True, text=True, timeout=120)
    return r.returncode == 0, errs, ran


def check_command(prof, body, env, do_run):
    d = prof["dir"]
    if not (d / ".profile.json").exists():
        raise Stop(f"compile-check profile folder {d} has not been built", "run stage.py (it builds every profile)")
    f = snippet_path(prof, body)
    old = f.read_bytes() if f.exists() else None
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(body) + "\n", encoding="utf-8", newline="\n")
    try:
        cmd = [c.replace("{file}", str(f)) for c in prof["check"]]
        r = subprocess.run(expand_cmd(cmd, d), cwd=d, env=env, capture_output=True, text=True, timeout=prof.get("timeout", 600))
        lines = [l for l in (r.stdout + r.stderr).splitlines() if l.strip()]
        ran = None
        if r.returncode == 0 and do_run:
            if not prof.get("run"):
                return False, ["the profile has no 'run' command, so a block labelled 'and run' cannot be run"], None
            ran = subprocess.run(expand_cmd([c.replace("{file}", str(f)) for c in prof["run"]], d), cwd=d, env=env,
                                 capture_output=True, text=True, timeout=120)
        return r.returncode == 0, lines[-15:], ran
    finally:
        if old is None:
            f.unlink(missing_ok=True)
        else:
            f.write_bytes(old)


def main():
    argv = sys.argv[1:]
    course = Course(pop_course_arg(argv))
    keep, do_run = "--keep" in argv, "--run" in argv
    files = [a for a in argv if not a.startswith("--")]
    if len(files) != 1:
        sys.exit(__doc__)
    cc = course.cfg.get("compile_check") or {}
    profs = profiles(course)
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    dotnet = None
    work = Path(tempfile.mkdtemp(prefix="cc-"))
    passed = failed = skipped = ran_n = 0
    for lno, info, para, body in fenced_blocks(read_norm(files[0]).split("\n")):
        if info.split()[:1] == ["mermaid"] or (MARK_SKIP not in para and MARK_CHECK not in para):
            continue
        if MARK_SKIP in para:
            if len(body) > 10:
                failed += 1
                print(f"FAIL block at lesson line {lno}: 'not compiled' is allowed for 10 lines or fewer, this has {len(body)}")
            else:
                skipped += 1
            continue
        name = pick(profs, info)
        if not name:
            failed += 1
            print(f"FAIL block at lesson line {lno}: no compile-check profile for ```{info}; add one to course.json "
                  f"compile_check.profiles (TUTOR.md §6), or name one after the language: ```{info.split()[0] if info else 'lang'} <profile>")
            continue
        prof = profs[name]
        want_run = do_run and "and run" in para
        try:
            if prof.get("kind", "command") == "dotnet":
                if not (prof["dir"] / "CompileCheck.csproj").exists():
                    sys.exit(f"{prof['dir'] / 'CompileCheck.csproj'} is missing; run stage.py first")
                dotnet = dotnet or find_tool("dotnet", cc.get("dotnet_candidates", ["/tmp/dotnet/dotnet"]))
                if not dotnet:
                    raise Stop("the .NET SDK is not installed where the tools run",
                               f"install .NET SDK {cc.get('sdk', '')} (https://dot.net), then retry")
                ok, errs, ran = check_dotnet(prof, body, dotnet, env, work, lno, want_run)
            else:
                ok, errs, ran = check_command(prof, body, env, want_run)
        except subprocess.TimeoutExpired:
            ok, errs, ran = False, ["timed out"], None
        if not ok:
            failed += 1
            print(f"FAIL block at lesson line {lno} (profile {name})")
            for e in errs:
                print("   " + e)
            continue
        passed += 1
        print(f"PASS block at lesson line {lno} (profile {name})")
        if ran is not None:
            ran_n += 1
            print(f"---- output of block at lesson line {lno} (exit {ran.returncode}) ----")
            print((ran.stdout + ran.stderr).rstrip())
            print("---- end ----")
    print(f"\nCOMPILE CHECK: {passed} passed, {failed} failed, {skipped} marked not-compiled, {ran_n} run")
    if keep:
        print("kept:", work)
    else:
        shutil.rmtree(work, ignore_errors=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
