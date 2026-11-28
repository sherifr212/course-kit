#!/usr/bin/env python3
"""Research the pins for a new course from a technology's repositories and NuGet packages.

  discover.py --name "<technology>" --repo <git url> [--repo <git url> ...]
              [--package <NuGet id> ...] [--version <x.y.z>] [--prerelease] [--docs <url>]
              [--branch-source <key>=<git url>@<branch> ...] --out <folder>

What it does (nothing here is a guess unless the report marks it NEEDS CONFIRMATION):
  1. Lists every tag of each repository (git ls-remote).
  2. Finds the technology's packages: the ones you pass with --package, otherwise the packable projects found in a
     shallow clone of the first repository that exist on NuGet.
  3. Picks the version to teach: --version, else the latest stable release of the first package
     (latest prerelease with --prerelease, or when no stable release exists; the report says so).
  4. Reads each package's .nuspec at that version. The nuspec records the repository URL and the exact COMMIT the
     package was built from, so the pin is that commit, and the tag is whichever tag points at it.
  5. Lists the direct dependencies of those packages with the versions they require, and repeats step 4 for each,
     grouped by repository, so you can choose which dependency sources to mirror.
  6. Checks the documentation URL: for learn.microsoft.com it finds the docset's table of contents.
  7. For each --branch-source (a repository with no release tags, such as a samples or docs repository that keeps
     its current version on a branch): reads the branch's head commit, its date and subject, and adds it as a
     source pinned to that commit with the branch recorded. Which branch matches the version is a judgement, so
     the report marks it NEEDS CONFIRMATION and lists the repository's branches that look like release branches.

Writes <out>/discovery.json (everything found), <out>/DISCOVERY.md (the tables to review) and
<out>/course.draft.json (a starting course.json for the chosen pins). It changes nothing else.
"""
import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit

from kit import HttpError, Stop, http_get, http_json, run

FLAT = "https://api.nuget.org/v3-flatcontainer"
PLATFORM = re.compile(r"^(System\.|Microsoft\.Bcl\.|Microsoft\.NETCore\.|NETStandard\.|Microsoft\.CSharp$)")


def norm_repo(url):
    url = url.strip().rstrip("/")
    return url[:-4] if url.endswith(".git") else url


def ls_remote(url):
    r = run(["git", "ls-remote", "--tags", "--heads", url], timeout=180)
    if r.returncode != 0:
        raise Stop(f"git cannot list {url}: {r.stderr.strip()[:200]}",
                   "check the repository URL, and that git can reach the host from the shell that runs the tools")
    tags, heads = {}, {}
    for line in r.stdout.splitlines():
        sha, ref = line.split("\t")
        if ref.startswith("refs/tags/"):
            name = ref[10:]
            if name.endswith("^{}"):
                tags[name[:-3]] = sha          # peeled commit of an annotated tag wins
            else:
                tags.setdefault(name, sha)
        elif ref.startswith("refs/heads/"):
            heads[ref[11:]] = sha
    return tags, heads


def versions(pkg):
    try:
        return http_json(f"{FLAT}/{pkg.lower()}/index.json")["versions"]
    except HttpError as e:
        if e.status == 404:
            return None
        raise


def vkey(v):
    core, _, pre = v.partition("-")
    nums = tuple(int(x) if x.isdigit() else 0 for x in core.split("+")[0].split("."))
    return (nums, pre == "", pre)


def nuspec(pkg, ver):
    raw, _ = http_get(f"{FLAT}/{pkg.lower()}/{ver.lower()}/{pkg.lower()}.nuspec")
    root = ET.fromstring(raw.decode("utf-8-sig"))
    ns = {"n": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
    p = (lambda t: f"n:{t}") if ns else (lambda t: t)
    meta = root.find(p("metadata"), ns)
    repo = meta.find(p("repository"), ns)
    deps = {}
    groups = meta.findall(f"{p('dependencies')}/{p('group')}", ns)
    flat = meta.findall(f"{p('dependencies')}/{p('dependency')}", ns)
    chosen = sorted(groups, key=lambda g: tfm_key(g.get("targetFramework", "")))[-1:] if groups else []
    for d in (chosen[0].findall(p("dependency"), ns) if chosen else flat):
        deps[d.get("id")] = d.get("version", "")
    return {
        "repo": norm_repo(repo.get("url", "")) if repo is not None else "",
        "commit": repo.get("commit", "") if repo is not None else "",
        "deps": deps,
        "framework": chosen[0].get("targetFramework", "") if chosen else "",
        "project_url": (meta.findtext(p("projectUrl"), default="", namespaces=ns) or ""),
    }


def tfm_key(tfm):
    """Order target frameworks newest last: net10.0 after net8.0 (string order gets this wrong), netX after
    netcoreapp after netstandard after .NET Framework."""
    t = tfm.lower().lstrip(".")
    nums = tuple(int(x) for x in re.findall(r"\d+", t))
    if t.startswith("netstandard"):
        return (1, nums)
    if t.startswith("netcoreapp"):
        return (2, nums)
    if t.startswith("netframework") or re.match(r"net\d{2,3}$", t) or re.match(r"net4", t):
        return (0, nums)
    if t.startswith("net"):
        return (3, nums)
    return (-1, nums)


RELEASE_LIKE = re.compile(r"^(release|releases|stable)(/|$)|^(release|releases)[-/]?v?\d|^v?\d+\.\d+(\.\d+)?$")


def branch_head(url, branch):
    """(commit, 'date subject') of a branch head, fetched shallow into a temporary repository."""
    _, heads = ls_remote(url)
    commit = heads.get(branch, "")
    if not commit:
        return "", "", sorted(h for h in heads if RELEASE_LIKE.search(h))
    with tempfile.TemporaryDirectory(prefix="branch-") as d:
        run(["git", "init", "-q", d])
        run(["git", "-C", d, "fetch", "-q", "--depth", "1", url, commit], timeout=600)
        line = run(["git", "-C", d, "log", "-1", "--format=%cs %s", commit]).stdout.strip()
    return commit, line, sorted(h for h in heads if RELEASE_LIKE.search(h))


def min_version(rng):
    """Lowest version a NuGet range allows: '1.2.3' -> 1.2.3, '[1.2.3, 2.0.0)' -> 1.2.3."""
    m = re.match(r"^[\[(]?\s*([0-9][^,\])\s]*)", rng or "")
    return m.group(1) if m else ""


def tag_for(tags, commit, version):
    exact = sorted(t for t, sha in tags.items() if commit and sha.startswith(commit[:12]) or (commit and commit.startswith(sha[:12])))
    if exact:
        best = [t for t in exact if version in t] or exact
        return best[0], "commit match", exact
    cands = sorted(t for t in tags if re.search(r"(^|[^0-9])" + re.escape(version) + r"$", t))
    if len(cands) == 1:
        return cands[0], "NEEDS CONFIRMATION: tag chosen by name, the nuspec commit matches no tag", cands
    return "", "NEEDS CONFIRMATION: no tag points at the nuspec commit" + (f"; candidates by name: {', '.join(cands)}" if cands else ""), cands


def packable_projects(repo_url):
    with tempfile.TemporaryDirectory(prefix="probe-") as d:
        r = run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout", repo_url, d], timeout=600)
        if r.returncode != 0:
            raise Stop(f"git cannot clone {repo_url}: {r.stderr.strip()[:200]}", "allow git access to the host, then retry")
        files = run(["git", "-C", d, "ls-tree", "-r", "--name-only", "HEAD"]).stdout.splitlines()
    names = []
    for f in files:
        if f.endswith(".csproj") and not re.search(r"(^|/)(tests?|samples?|benchmarks?|eng|tools?|demos?|examples?)(/|$)|Tests?\.csproj$|\.Tests?\.", f, re.I):
            names.append(Path(f).stem)
    return sorted(set(names)), files


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True)
    ap.add_argument("--repo", action="append", required=True)
    ap.add_argument("--package", action="append", default=[])
    ap.add_argument("--version")
    ap.add_argument("--prerelease", action="store_true")
    ap.add_argument("--docs", action="append", default=[])
    ap.add_argument("--branch-source", action="append", default=[], metavar="KEY=URL@BRANCH")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    repos = [norm_repo(r) for r in a.repo]
    notes, hosts = [], {"api.nuget.org"}
    remote = {}
    for r in repos:
        hosts.add(urlsplit(r).hostname)
        tags, heads = ls_remote(r)
        remote[r] = {"tags": tags, "heads": heads}
        print(f"{r}: {len(tags)} tags")

    pkgs = list(a.package)
    if not pkgs:
        names, _ = packable_projects(repos[0])
        print(f"probing {len(names)} project names on NuGet ...")
        pkgs = [n for n in names if versions(n) is not None]
        notes.append(f"Packages were found by matching project names in {repos[0]} against NuGet; check the list for strays.")
    if not pkgs:
        sys.exit("no packages found; pass --package <NuGet id>")

    anchor = pkgs[0]
    all_v = versions(anchor)
    if all_v is None:
        sys.exit(f"package {anchor} is not on NuGet")
    stable = [v for v in all_v if "-" not in v]
    if a.version:
        version = a.version
    elif stable and not a.prerelease:
        version = max(stable, key=vkey)
    else:
        version = max(all_v, key=vkey)
        if not stable:
            notes.append(f"{anchor} has no stable release; the latest prerelease {version} was chosen. NEEDS CONFIRMATION.")
    newer_pre = [v for v in all_v if vkey(v) > vkey(version)]
    base = version.split("-")[0]

    packages, by_repo = {}, {}
    for p in pkgs:
        vs = versions(p) or []
        same = [v for v in vs if v.split("-")[0] == base]
        pick = version if version in vs else (max(same, key=vkey) if same else (max(vs, key=vkey) if vs else ""))
        if not pick:
            continue
        spec = nuspec(p, pick)
        flag = "" if pick == version else ("same release, different suffix" if same else "NEEDS CONFIRMATION: no version for this release")
        packages[p] = {"version": pick, "note": flag, **spec}
    primary_commit = packages[anchor]["commit"]
    primary_repo = packages[anchor]["repo"] or repos[0]
    if primary_repo not in remote:
        hosts.add(urlsplit(primary_repo).hostname)
        t, h = ls_remote(primary_repo)
        remote[primary_repo] = {"tags": t, "heads": h}
        notes.append(f"The nuspec of {anchor} names {primary_repo}, which is not one of the repositories you gave. NEEDS CONFIRMATION.")
    tag, how, cands = tag_for(remote[primary_repo]["tags"], primary_commit, base)
    sources = {"primary": {"repo": primary_repo, "tag": tag, "commit": primary_commit, "how": how, "packages": sorted(packages)}}
    for p, info in packages.items():
        if info["commit"] and info["commit"] != primary_commit and info["repo"] == primary_repo:
            notes.append(f"{p} {info['version']} was built from commit {info['commit'][:7]}, not the release commit {primary_commit[:7]}.")

    own = set(packages)
    deps = {}
    for p, info in packages.items():
        for d, rng in info["deps"].items():
            if d in own:
                continue
            deps.setdefault(d, {"range": rng, "used_by": []})["used_by"].append(p)
    for d, info in sorted(deps.items()):
        ver = min_version(info["range"])
        info["version"] = ver
        info["platform"] = bool(PLATFORM.match(d))
        if not ver:
            info["how"] = "NEEDS CONFIRMATION: could not read a version from the range"
            continue
        try:
            spec = nuspec(d, ver)
        except HttpError:
            info["how"] = f"NEEDS CONFIRMATION: {d} {ver} has no nuspec on NuGet"
            continue
        info.update(repo=spec["repo"], commit=spec["commit"])
        if not spec["repo"]:
            info["how"] = "no repository recorded in the nuspec"
            continue
        if spec["repo"] not in remote:
            try:
                t, h = ls_remote(spec["repo"])
                remote[spec["repo"]] = {"tags": t, "heads": h}
                hosts.add(urlsplit(spec["repo"]).hostname)
            except SystemExit:
                info["how"] = "NEEDS CONFIRMATION: repository could not be listed"
                continue
        info["tag"], info["how"], _ = tag_for(remote[spec["repo"]]["tags"], spec["commit"], ver.split("-")[0])
        by_repo.setdefault(spec["repo"], []).append(d)

    docs = []
    for url in a.docs:
        host = urlsplit(url).hostname
        hosts.add(host)
        entry = {"url": url, "kind": "site"}
        if host == "learn.microsoft.com":
            base_url = url if url.endswith("/") else url + "/"
            try:
                toc = http_json(base_url + "toc.json")
                entry.update(kind="learn", base_url=base_url, toc_items=len(json.dumps(toc).split('"href"')) - 1)
            except HttpError as e:
                entry["note"] = f"NEEDS CONFIRMATION: {base_url}toc.json returned HTTP {e.status}; give the docset root (the folder that holds toc.json)"
        elif host in ("github.com",):
            entry["kind"] = "git"
        docs.append(entry)

    branch_sources = {}
    for spec in a.branch_source:
        m = re.match(r"^([\w./-]+)=(.+)@([^@]+)$", spec)
        if not m:
            sys.exit(f"--branch-source {spec!r}: write KEY=URL@BRANCH, e.g. samples=https://github.com/org/samples@main")
        key, url, branch = m.group(1), norm_repo(m.group(2)), m.group(3)
        hosts.add(urlsplit(url).hostname)
        commit, line, release_like = branch_head(url, branch)
        if not commit:
            notes.append(f"{key}: {url} has no branch {branch!r}. NEEDS CONFIRMATION; release-like branches: {', '.join(release_like) or 'none'}")
            continue
        tags, _ = ls_remote(url)
        branch_sources[key] = {"url": url, "branch": branch, "commit": commit, "head": line, "tags": len(tags),
                               "release_like": release_like}
        notes.append(f"{key}: pinned to {branch} head {commit[:7]} ({line}). NEEDS CONFIRMATION: is {branch} the branch that "
                     f"matches {version}? The repository has {len(tags)} tag(s); release-like branches: {', '.join(release_like[-8:]) or 'none'}")

    found = {"name": a.name, "date": dt.date.today().isoformat(), "anchor_package": anchor, "version": version,
             "newer_versions": sorted(newer_pre, key=vkey), "packages": packages, "sources": sources,
             "dependencies": deps, "dependency_repos": by_repo, "docs": docs, "branch_sources": branch_sources,
             "hosts": sorted(h for h in hosts if h),
             "notes": notes}
    (out / "discovery.json").write_text(json.dumps(found, indent=2), encoding="utf-8")

    # ---- report ----
    md = [f"# Discovery: {a.name}", "", f"Run {found['date']}. Anchor package `{anchor}`, version to teach **{version}**.", ""]
    if newer_pre:
        md += [f"Newer versions exist and were not chosen: {', '.join(found['newer_versions'][-5:])}.", ""]
    md += ["## Primary source", "", "| Repository | Tag | Commit | How the tag was found |", "|---|---|---|---|",
           f"| {primary_repo} | `{tag or '?'}` | `{primary_commit[:7] or '?'}` | {how} |", "",
           "## Packages of the technology", "", "| Package | Version | Built from | Note |", "|---|---|---|---|"]
    for p, i in sorted(packages.items()):
        md.append(f"| {p} | {i['version']} | `{i['commit'][:7]}` | {i['note']} |")
    md += ["", "## Direct dependencies (choose which sources to mirror)", "",
           "Mirror a dependency when its types appear in the technology's public API or the course must explain its behaviour. "
           "Rows marked platform are .NET runtime libraries and are normally not mirrored.", "",
           "| Dependency | Version required | Repository | Tag | Commit | Status | Used by |", "|---|---|---|---|---|---|---|"]
    for d, i in sorted(deps.items(), key=lambda kv: (kv[1].get("platform", False), kv[1].get("repo", ""), kv[0])):
        md.append(f"| {d}{' (platform)' if i.get('platform') else ''} | {i.get('version', '')} | {i.get('repo', '')} | "
                  f"`{i.get('tag', '')}` | `{i.get('commit', '')[:7]}` | {i.get('how', '')} | {len(i['used_by'])} package(s) |")
    if branch_sources:
        md += ["", "## Branch-tracked sources (no release tags)", "",
               "Pinned to the branch head's commit; the commit is what lessons teach, the branch is where it came from.", "",
               "| Key | Repository | Branch | Commit | Head | Tags in repo |", "|---|---|---|---|---|---|"]
        for k, b in branch_sources.items():
            md.append(f"| {k} | {b['url']} | `{b['branch']}` | `{b['commit'][:7]}` | {b['head']} | {b['tags']} |")
    md += ["", "## Documentation", ""]
    for d in docs:
        md.append(f"- {d['url']} — kind `{d['kind']}`" + (f", {d.get('toc_items')} TOC links" if d.get("toc_items") else "") + (f" — {d['note']}" if d.get("note") else ""))
    if not docs:
        md.append("- none given. NEEDS CONFIRMATION: where is the official documentation?")
    md += ["", "## Hosts the tools must reach", "", ", ".join(f"`{h}`" for h in found["hosts"]), "", "## Notes", ""]
    md += [f"- {n}" for n in notes] or ["- none"]
    need = sum(1 for line in md if "NEEDS CONFIRMATION" in line)
    md += ["", f"**{need} line(s) need confirmation.**", ""]
    (out / "DISCOVERY.md").write_text("\n".join(md), encoding="utf-8")

    # ---- draft course.json ----
    key = re.sub(r"[^a-z0-9]+", "-", primary_repo.rsplit("/", 1)[-1].lower()).strip("-")
    draft = {
        "kit_version": "1", "course": {"id": key, "title": f"{a.name}", "technology": a.name, "language": "csharp"},
        "catalog": "catalog.md", "sources_root": "_sources",
        "freshness": {"kind": "nuget", "package": anchor, "pinned": version},
        "sources": {key: {"kind": "git", "url": primary_repo, "role": "primary"},
                    **{k: {"kind": "git", "url": b["url"], "role": "samples" if "sample" in k else "docs" if "doc" in k else "dependency"}
                       for k, b in branch_sources.items()}},
        "pin_sets": [{"name": version, "date": found["date"], "sources": {key: {"tag": tag, "commit": primary_commit[:7]},
                      **{k: {"commit": b["commit"], "branch": b["branch"]} for k, b in branch_sources.items()}}}],
        "docs": docs,
        "compile_check": {"sdk": "auto", "target_framework": "auto", "project_sdk": "Microsoft.NET.Sdk",
                          "packages": {p: i["version"] for p, i in sorted(packages.items())}, "nowarn": ["CS1998", "CS8321"]},
        "hosts": found["hosts"],
        "_todo": ["add the dependency sources you approve (copy tag and commit from DISCOVERY.md) under sources and pin_sets",
                  "add a 'files' source for each docs mirror (see templates/course.example.json)",
                  "set scope.in / scope.out and the learner profile in COURSE.md", "remove this _todo list"],
    }
    (out / "course.draft.json").write_text(json.dumps(draft, indent=2), encoding="utf-8")
    print(f"\nversion {version}; primary tag {tag or '?'} ({how}); {len(packages)} packages; {len(deps)} dependencies; {need} line(s) need confirmation")
    print(f"wrote {out / 'DISCOVERY.md'}, discovery.json, course.draft.json")


if __name__ == "__main__":
    main()
