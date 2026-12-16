#!/usr/bin/env python3
"""Stage a course workspace from course.json: clone the pinned sources, mirror the docs, generate the compile-check project.

  stage.py [--course DIR] [--install-sdk DIR] [--skip-docs] [--skip-build]

Idempotent: run it again whenever the workspace is new, was reset, or course.json changed.
  - Every "git" source is cloned shallow at the tag of the current pin set (sparse when the source names "sparse" paths)
    into <sources_root>/<dir>, and the tag's commit is compared with the pinned commit. Tags of earlier pin sets
    are fetched too, so prev/ citations and old lessons keep verifying.
  - Every docs entry of kind "learn" is mirrored with fetch_learn_docs.py when its folder has no manifest yet.
  - tools/compile-check/CompileCheck.csproj is generated from course.json "compile_check" (exact package versions).
    "sdk": "auto" and "target_framework": "auto" are resolved from the primary source's global.json and written back.
  - A trial build proves that restore works.
Prints a check table. Exit code 1 if any row is a PROBLEM; exit code 2 (STOP) when the learner must act.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from kit import Course, Stop, find_tool, pin_ref, pin_rev, pop_course_arg, run, working_tree

rows = []


def row(name, ok, detail):
    rows.append((name, ok, detail))


def git(*args, cwd=None, timeout=1800):
    return run(["git", *args], cwd=cwd, timeout=timeout)


def resolve(d, pin):
    return git("-C", str(d), "rev-parse", "-q", "--verify", pin_rev(pin)).stdout.strip()


def clone(course, key, src, pin):
    d = course.source_dir(key)
    if (d / ".git").exists() and resolve(d, pin):
        return
    tag, commit = pin.get("tag"), pin.get("commit", "")
    if not tag and not re.fullmatch(r"[0-9a-f]{40}", commit):
        row(f"source {key}", False, "a pin without a tag must give the full 40-character commit (a branch is not a pin)")
        return
    sparse = src.get("sparse") or []
    sparse = sparse if isinstance(sparse, list) else [sparse]
    if (d / ".git").exists():
        r = git("-C", str(d), "fetch", "-q", "--depth", "1", "origin", *(["tag", tag] if tag else [commit]))
    elif tag:
        d.parent.mkdir(parents=True, exist_ok=True)
        cmd = ["clone", "-q", "--depth", "1", "--branch", tag, "-c", "core.longpaths=true", "-c", "core.autocrlf=false"]
        if sparse:
            cmd += ["--filter=blob:none", "--sparse"]
        r = git(*cmd, src["url"], str(d))
        if r.returncode == 0 and sparse:
            r = git("-C", str(d), "sparse-checkout", "set", *sparse)
    else:
        # no tag: fetch the one commit (GitHub and most hosts serve a commit by its full id)
        d.mkdir(parents=True, exist_ok=True)
        r = git("-C", str(d), "init", "-q")
        for args in (("config", "core.longpaths", "true"), ("config", "core.autocrlf", "false"),
                     ("remote", "add", "origin", src["url"]), ("fetch", "-q", "--depth", "1", "origin", commit),
                     ("-c", "advice.detachedHead=false", "checkout", "-q", "--detach", "FETCH_HEAD"),
                     *([("sparse-checkout", "set", *sparse)] if sparse else [])):
            if r.returncode != 0:
                break
            r = git("-C", str(d), *args)
    if r.returncode != 0:
        err = r.stderr.strip()[:300]
        if re.search(r"Could not resolve host|unable to access|Connection|403|407|timed out", err):
            raise Stop(f"git cannot reach {src['url']}: {err}",
                       "allow git access to that host for the shell that runs the tools, then run stage.py again")
        row(f"source {key}", False, f"git failed: {err}")


def stage_sources(course):
    for key, src in course.sources.items():
        if src["kind"] != "git":
            base = (course.root / src.get("dir", key)) if src.get("in_course", True) else course.source_dir(key)
            n = sum(1 for _ in base.rglob("*") if _.is_file()) if base.exists() else 0
            row(f"files {key}", n > 0, f"{n} files in {base}" if n else f"empty or missing: {base}")
            continue
        for idx, pins in enumerate(course.pin_sets):
            pin = pins["sources"].get(key)
            if not pin:
                if idx == len(course.pin_sets) - 1:
                    row(f"source {key}", False, f"no pin in the current pin set {pins['name']}")
                continue
            clone(course, key, src, pin)
            d = course.source_dir(key)
            got = resolve(d, pin) if (d / ".git").exists() else ""
            want = pin.get("commit", "")
            ok = bool(got) and (not want or got.startswith(want) or want.startswith(got))
            label = f"source {key}" + ("" if idx == len(course.pin_sets) - 1 else f" (pins {pins['name']})")
            row(label, ok, f"{pin_ref(pin)} {got[:7]}" if ok else f"want {pin_ref(pin)} at {want}, got {got[:7] or 'nothing'}")
        checkout_pin(course, key)


def checkout_pin(course, key):
    """Put the working tree at the current pin, so files read or grepped from _sources/ are the taught release.
    Never discards local changes: those are reported for the learner to resolve."""
    pin, d = course.pins["sources"].get(key), course.source_dir(key)
    if not pin or not (d / ".git").exists():
        return
    want = resolve(d, pin)
    if not want:
        return
    head, changes = working_tree(d)
    if changes:
        row(f"working tree {key}", False, f"{len(changes)} local change(s) in {d}; stage.py does not discard them. "
            f"Look with: git -C \"{d}\" status. Undo them, or delete the folder, then run stage.py again")
        return
    if head != want:
        r = git("-C", str(d), "-c", "advice.detachedHead=false", "checkout", "-q", "--detach", want)
        if r.returncode != 0:
            row(f"working tree {key}", False, f"checkout of {pin_ref(pin)} failed: {r.stderr.strip()[:200]}")
            return
        head, _ = working_tree(d)
    row(f"working tree {key}", head == want, f"checked out at {pin_ref(pin)} {want[:7]}")


def stage_docs(course):
    for doc in course.cfg.get("docs", []):
        if doc.get("kind") != "learn" or not doc.get("dir"):
            continue
        target = course.root / doc["dir"]
        if (target / "manifest.json").exists():
            continue
        cmd = [sys.executable, str(Path(__file__).with_name("fetch_learn_docs.py")), "--base", doc["base_url"], "--out", str(target)]
        for z in doc.get("keep_zones", []):
            cmd += ["--keep-zone", z]
        print("mirroring", doc["base_url"], "->", target)
        r = subprocess.run(cmd)
        if r.returncode == 2:
            sys.exit(2)
        row(f"docs {doc['dir']}", r.returncode == 0, "mirrored" if r.returncode == 0 else "mirror reported problems; read REPORT.md")


def resolve_sdk(course):
    cc = course.cfg.get("compile_check")
    if not cc:
        return None
    changed = False
    if cc.get("sdk", "auto") == "auto":
        primary = next((k for k, s in course.sources.items() if s.get("role") == "primary" and s["kind"] == "git"), None)
        sdk = ""
        if primary:
            d, tag = course.source_dir(primary), course.ref_for(primary)
            files = git("-C", str(d), "ls-tree", "-r", "--name-only", tag).stdout.splitlines()
            for f in sorted((f for f in files if f.rsplit("/", 1)[-1] == "global.json"), key=lambda f: f.count("/")):
                try:
                    sdk = json.loads(git("-C", str(d), "show", f"{tag}:{f}").stdout.lstrip("﻿")).get("sdk", {}).get("version", "")
                except json.JSONDecodeError:
                    sdk = ""
                if sdk:
                    break
        if sdk:
            cc["sdk"] = sdk
            changed = True
    if cc.get("target_framework", "auto") == "auto" and re.match(r"\d+\.", cc.get("sdk", "")):
        cc["target_framework"] = f"net{cc['sdk'].split('.')[0]}.0"
        changed = True
    if changed:
        (course.root / "course.json").write_text(json.dumps(course.cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"resolved SDK {cc.get('sdk')} / {cc.get('target_framework')} and wrote them to course.json")
    return cc


def write_csproj(course, cc):
    refs = "\n".join(f'    <PackageReference Include="{p}" Version="{v}" />' for p, v in cc.get("packages", {}).items())
    nowarn = ";".join(["$(NoWarn)", *cc.get("nowarn", [])])
    extra = "\n".join(f"    <{k}>{v}</{k}>" for k, v in cc.get("properties", {}).items())
    text = f"""<!-- Generated by course-kit stage.py from course.json "compile_check". Do not edit; change course.json and run stage.py. -->
<Project Sdk="{cc.get('project_sdk', 'Microsoft.NET.Sdk')}">
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <TargetFramework>{cc['target_framework']}</TargetFramework>
    <Nullable>enable</Nullable>
    <ImplicitUsings>enable</ImplicitUsings>
    <TreatWarningsAsErrors>false</TreatWarningsAsErrors>
    <NoWarn>{nowarn}</NoWarn>
{extra}
  </PropertyGroup>
  <ItemGroup>
{refs}
  </ItemGroup>
</Project>
"""
    d = course.root / "tools" / "compile-check"
    d.mkdir(parents=True, exist_ok=True)
    (d / "CompileCheck.csproj").write_text(text, encoding="utf-8", newline="\n")
    return d


def stage_compile(course, argv):
    cc = resolve_sdk(course)
    if not cc:
        row("compile-check", True, "not configured (no compile_check in course.json)")
        return
    if cc.get("sdk") in (None, "auto") or cc.get("target_framework") in (None, "auto"):
        row("compile-check", False, 'set compile_check.sdk and target_framework in course.json (no global.json found)')
        return
    d = write_csproj(course, cc)
    install_dir = argv[argv.index("--install-sdk") + 1] if "--install-sdk" in argv else None
    cands = cc.get("dotnet_candidates", ["/tmp/dotnet/dotnet"]) + ([str(Path(install_dir) / "dotnet")] if install_dir else [])
    dotnet = find_tool("dotnet", cands)
    have = run([dotnet, "--list-sdks"]).stdout if dotnet else ""
    major = cc["sdk"].split(".")[0] + "."
    if not any(line.startswith(major) for line in have.splitlines()):
        if not install_dir:
            raise Stop(f".NET SDK {cc['sdk']} (or another {major}x SDK) is not installed where the tools run",
                       f"install it from https://dot.net, or run stage.py again with --install-sdk <folder> to download it there")
        script = "dotnet-install.ps1" if os.name == "nt" else "dotnet-install.sh"
        from kit import http_get
        Path(install_dir).mkdir(parents=True, exist_ok=True)
        sp = Path(install_dir) / script
        sp.write_bytes(http_get(f"https://builds.dotnet.microsoft.com/dotnet/scripts/v1/{script}")[0])
        cmd = (["powershell", "-ExecutionPolicy", "Bypass", "-File", str(sp), "-Version", cc["sdk"], "-InstallDir", install_dir]
               if os.name == "nt" else ["bash", str(sp), "--version", cc["sdk"], "--install-dir", install_dir])
        r = run(cmd, timeout=1800)
        dotnet = str(Path(install_dir) / ("dotnet.exe" if os.name == "nt" else "dotnet"))
        if r.returncode != 0 or not Path(dotnet).exists():
            raise Stop(f"the .NET SDK install failed: {(r.stdout + r.stderr)[-300:]}",
                       "allow builds.dotnet.microsoft.com, or install the SDK yourself")
        dc = cc.setdefault("dotnet_candidates", ["/tmp/dotnet/dotnet"])
        if dotnet not in dc:
            dc.append(dotnet)
            (course.root / "course.json").write_text(json.dumps(course.cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    row("dotnet", True, f"{dotnet} (SDK {cc['sdk']} wanted)")
    if "--skip-build" in argv:
        return
    import shutil
    import tempfile
    t = Path(tempfile.mkdtemp(prefix="trial-"))
    shutil.copy(d / "CompileCheck.csproj", t / "CompileCheck.csproj")
    (t / "Program.cs").write_text('System.Console.WriteLine("ok");\n', encoding="utf-8")
    r = run([dotnet, "build", "-nologo", "-v", "q", "-clp:NoSummary"], cwd=t, timeout=1800,
            env=dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1"))
    out = r.stdout + r.stderr
    shutil.rmtree(t, ignore_errors=True)
    if r.returncode != 0 and ("NU1301" in out or "Unable to load the service index" in out):
        raise Stop("NuGet restore could not reach the package source", "allow api.nuget.org for the shell that runs the tools")
    errs = sorted({l.split(": error ", 1)[1][:160] for l in out.splitlines() if ": error " in l})
    row("compile-check trial build", r.returncode == 0, f"{len(cc.get('packages', {}))} packages restore and build" if r.returncode == 0 else " | ".join(errs[:3]))


def main():
    argv = sys.argv[1:]
    course = Course(pop_course_arg(argv))
    if not find_tool("git"):
        raise Stop("git is not installed where the tools run", "install git, then run stage.py again")
    stage_sources(course)
    if "--skip-docs" not in argv:
        stage_docs(course)
    stage_compile(course, argv)
    for f in ("COURSE.md", "syllabus.md", "progress.md", "glossary.md", course.cfg.get("catalog", "catalog.md")):
        row(f"file {f}", (course.root / f).exists(), "present" if (course.root / f).exists() else "missing")
    print("\n---- workspace check ----")
    for name, ok, detail in rows:
        print(f"{name:<38} {'ok' if ok else 'PROBLEM'}  {detail}")
    bad = sum(1 for _, ok, _ in rows if not ok)
    print(f"\n{len(rows) - bad} ok, {bad} problem(s)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
