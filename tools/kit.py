#!/usr/bin/env python3
"""Shared helpers for the course-kit tools. Standard library only; works on Windows, macOS and Linux.

Every tool takes  --course <folder>  (default: the nearest parent of the current folder that holds course.json).
course.json is the single place that names sources, pins and packages; no tool hard-codes them.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent
KIT_VERSION = (KIT_ROOT / "VERSION").read_text(encoding="utf-8").strip() if (KIT_ROOT / "VERSION").exists() else "0"


class Stop(SystemExit):
    """Raised for conditions the learner must fix. Prints a STOP block and exits with code 2."""

    def __init__(self, what, fix):
        print("\n==== STOP: the learner must act ====")
        print("Problem: " + what)
        print("Fix:     " + fix)
        print("Do not work around this. Report it and wait.\n")
        super().__init__(2)


def pop_course_arg(argv):
    """Remove '--course X' from argv and return the course folder as a Path."""
    if "--course" in argv:
        i = argv.index("--course")
        if i + 1 >= len(argv):
            sys.exit("--course needs a folder")
        path = Path(argv[i + 1])
        del argv[i:i + 2]
    else:
        path = Path.cwd()
        while not (path / "course.json").exists():
            if path.parent == path:
                sys.exit("course.json not found here or in any parent folder; pass --course <folder>")
            path = path.parent
    path = path.resolve()
    if not (path / "course.json").exists():
        sys.exit(f"no course.json in {path}")
    return path


class Course:
    def __init__(self, root):
        self.root = Path(root)
        self.cfg = json.loads((self.root / "course.json").read_text(encoding="utf-8-sig"))
        self.sources = self.cfg.get("sources", {})
        self.pin_sets = self.cfg.get("pin_sets", [])
        if not self.pin_sets:
            sys.exit("course.json has no pin_sets")
        want = os.environ.get("COURSE_PINS")
        names = [p["name"] for p in self.pin_sets]
        if want and want not in names:
            sys.exit(f"COURSE_PINS={want} is not one of {names}")
        self.pin_index = names.index(want) if want else len(names) - 1
        self.pins = self.pin_sets[self.pin_index]
        self.prev_pins = self.pin_sets[self.pin_index - 1] if self.pin_index > 0 else None
        self.sources_root = (self.root / self.cfg.get("sources_root", "_sources")).resolve()

    # ---- sources -------------------------------------------------------------------------------
    def source_dir(self, key):
        return self.sources_root / self.sources[key].get("dir", key)

    def split(self, cited):
        """'key/rel/path' or 'prev/key/rel/path' -> (key, rel, use_prev). Longest key wins."""
        prev = cited.startswith("prev/")
        path = cited[5:] if prev else cited
        for key in sorted(self.sources, key=len, reverse=True):
            if path.startswith(key + "/"):
                return key, path[len(key) + 1:], prev
        raise ValueError(f"unknown source prefix in {cited!r}; known: {sorted(self.sources)}")

    def ref_for(self, key, prev=False):
        """The git ref a source is read at: the pin's tag, or its full commit when the repository has no tag for it."""
        pins = self.prev_pins if prev else self.pins
        if pins is None:
            raise ValueError("there is no previous pin set")
        pin = pins["sources"].get(key)
        if pin is None:
            raise ValueError(f"source {key!r} has no pin in pin set {pins['name']}")
        return pin_ref(pin)

    tag_for = ref_for  # kit 1.x name

    def read_source(self, cited):
        """Bytes of a cited file at its pin."""
        key, rel, prev = self.split(cited)
        src = self.sources[key]
        if src["kind"] == "git":
            r = subprocess.run(["git", "-C", str(self.source_dir(key)), "show", f"{self.ref_for(key, prev)}:{rel}"],
                               capture_output=True)
            if r.returncode != 0:
                raise FileNotFoundError(f"{cited}: {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
            return r.stdout
        if prev:
            raise ValueError(f"prev/ needs a git source: {cited}")
        return (self.files_base(key) / rel).read_bytes()

    def files_base(self, key):
        """Folder of a 'files' or 'generated' source (in the course unless in_course is false)."""
        src = self.sources[key]
        return (self.root / src.get("dir", key)) if src.get("in_course", True) else self.source_dir(key)

    def pin_commit(self, key):
        """Full commit of a git source's current pin, resolved in its clone ('' when not staged)."""
        pin = self.pins["sources"].get(key)
        d = self.source_dir(key)
        if not pin or not (d / ".git").exists():
            return ""
        return run(["git", "-C", str(d), "rev-parse", "-q", "--verify", pin_rev(pin)]).stdout.strip()

    @property
    def languages(self):
        """Programming languages the course teaches: course.languages, else [course.language]."""
        c = self.cfg.get("course", {})
        return c.get("languages") or [c.get("language", "csharp")]

    _cache = {}

    def source_lines(self, cited):
        if cited not in self._cache:
            text = self.read_source(cited).decode("utf-8")
            if text.startswith("﻿"):
                text = text[1:]
            self._cache[cited] = text.replace("\r\n", "\n").split("\n")
        return self._cache[cited]

    def prefix_regex(self):
        """Regex alternation of source keys, longest first, for citation patterns."""
        import re
        return "|".join(re.escape(k) for k in sorted(self.sources, key=len, reverse=True))


def pin_ref(pin):
    """A pin names a tag (preferred) and its commit, or only a full 40-character commit. Never a branch."""
    return pin.get("tag") or pin.get("commit", "")


def pin_rev(pin):
    """rev-parse argument that resolves a pin to its commit."""
    return (f"refs/tags/{pin['tag']}" if pin.get("tag") else pin.get("commit", "")) + "^{commit}"


def working_tree(d):
    """(HEAD commit, list of local changes) of a source clone. Files a model reads or greps come from here, so it
    must sit at the pin and be clean; the tools themselves read with git show and are not affected."""
    head = run(["git", "-C", str(d), "rev-parse", "-q", "--verify", "HEAD^{commit}"]).stdout.strip()
    status = run(["git", "-C", str(d), "status", "--porcelain"]).stdout.splitlines()
    return head, [s for s in status if s.strip()]


def find_cmd(name):
    """Resolve a command name the way Windows and POSIX shells both would (npx -> npx.cmd on Windows)."""
    return find_tool(name, [name + ".cmd", name + ".exe", name + ".bat"])


def segment_match(path, pattern):
    """Glob match by path segment: '*' never crosses '/', '**' matches any number of segments."""
    import fnmatch

    def go(ps, qs):
        if not qs:
            return not ps
        if qs[0] == "**":
            return any(go(ps[i:], qs[1:]) for i in range(len(ps) + 1))
        return bool(ps) and fnmatch.fnmatchcase(ps[0], qs[0]) and go(ps[1:], qs[1:])
    return go(path.strip("/").split("/"), pattern.strip("/").split("/"))


def tree_paths(d, ref):
    """Every file path of a git tree at ref (works for sparse and shallow clones)."""
    return run(["git", "-C", str(d), "ls-tree", "-r", "--name-only", ref]).stdout.splitlines()


def tree_dirs(paths):
    dirs = set()
    for p in paths:
        parts = p.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            dirs.add("/".join(parts[:i]))
    return dirs


def sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tool_version(cmd):
    """First line a version command prints, or None when the command is missing or fails."""
    exe = find_cmd(cmd[0])
    if not exe:
        return None
    try:
        r = run([exe, *cmd[1:]], timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = (r.stdout or r.stderr).strip().splitlines()
    return out[0].strip() if r.returncode == 0 and out else None


def version_tuple(text):
    import re
    m = re.search(r"(\d+(?:\.\d+)*)", text or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def generated_problems(course, key):
    """Why a generated source is not usable as it stands ([] when it is): missing, made from another pin or tool
    version, or edited since it was generated. preflight.py reports these as STOP; stage.py regenerates."""
    import json
    src = course.sources[key]
    base = course.files_base(key)
    man = base / "manifest.json"
    if not man.exists():
        return [f"{base} has not been generated"]
    m = json.loads(man.read_text(encoding="utf-8"))
    probs = []
    want = course.pin_commit(src["from"])
    if m.get("commit") != want:
        probs.append(f"generated from {src['from']} at {str(m.get('commit'))[:7]}, but the pin is {want[:7] or 'not staged'}")
    if src.get("command") != m.get("command"):
        probs.append("the command in course.json changed since it was generated")
    if src.get("tool"):
        v = tool_version(src["tool"])
        if v != m.get("tool_version"):
            probs.append(f"generated with '{m.get('tool_version')}', the installed tool reports '{v}'")
    bad = [rel for unit in m.get("units", {}).values() for rel, h in unit.get("files", {}).items()
           if not (base / rel).exists() or sha256(base / rel) != h]
    if bad:
        probs.append(f"{len(bad)} generated file(s) changed or missing since generation, e.g. {bad[0]}")
    failed = [u for u, info in m.get("units", {}).items() if not info.get("ok")]
    if failed:
        probs.append(f"generation failed for {len(failed)} unit(s), e.g. {failed[0]}")
    return probs


def expand_cmd(cmd, d):
    """A profile command with {dir}, {python}, {venv_python} (d/.venv) and {kit} filled in and its program resolved."""
    venv = d / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    out = [c.replace("{dir}", str(d)).replace("{python}", sys.executable).replace("{venv_python}", str(venv))
            .replace("{kit}", str(KIT_ROOT)) for c in cmd]
    exe = find_cmd(out[0]) or out[0]
    return [exe, *out[1:]]


def find_tool(name, extra=()):
    """Path of an executable, or None."""
    for cand in (name, *extra):
        p = shutil.which(cand)
        if p:
            return p
    return None


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def fenced_blocks(lines):
    """Yield (first_line_number, lang, preceding_paragraph, body_lines) for each ``` block."""
    i = 0
    while i < len(lines):
        if lines[i].startswith("```"):
            lang = lines[i][3:].strip()
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            if j >= len(lines):
                raise ValueError(f"unclosed code fence opened at line {i + 1}")
            k = i - 1
            while k >= 0 and not lines[k].strip():
                k -= 1
            para = []
            while k >= 0 and lines[k].strip() and not lines[k].startswith("```"):
                para.insert(0, lines[k])
                k -= 1
            yield i + 1, lang, " ".join(para), lines[i + 1:j]
            i = j + 1
        else:
            i += 1


def write_preserving_eol(path, new_text):
    """Write text using the file's existing line endings. Returns True if the file changed."""
    path = Path(path)
    old = path.read_bytes() if path.exists() else b""
    crlf = b"\r\n" in old
    data = (new_text.replace("\r\n", "\n").replace("\n", "\r\n") if crlf else new_text.replace("\r\n", "\n")).encode("utf-8")
    if data == old:
        return False
    path.write_bytes(data)
    return True


def read_norm(path):
    return Path(path).read_bytes().decode("utf-8-sig").replace("\r\n", "\n")


# ---- network ---------------------------------------------------------------------------------------
class HttpError(Exception):
    def __init__(self, url, status, body=b""):
        super().__init__(f"HTTP {status} for {url}")
        self.url, self.status, self.body = url, status, body


def http_get(url, headers=None, retries=4, timeout=60, user_agent="course-kit/1 (offline study copy)"):
    """GET with retries and backoff. Returns (bytes, response headers dict).
    Retries on 429/5xx and connection errors (honouring Retry-After). Raises HttpError for other statuses.
    A host that cannot be reached at all raises Stop: allowing hosts is the learner's job, not something to work around."""
    import time
    import urllib.error
    import urllib.request
    from urllib.parse import urlsplit
    req = urllib.request.Request(url, headers={"User-Agent": user_agent, **(headers or {})})
    last = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(), {k.lower(): v for k, v in r.headers.items()}
        except urllib.error.HTTPError as e:
            body = e.read() if e.fp else b""
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                wait = e.headers.get("Retry-After") if e.headers else None
                time.sleep(min(float(wait) if wait and wait.isdigit() else 2 ** attempt, 60))
                last = e
                continue
            if e.code in (403, 407) and (b"proxy" in body.lower() or b"allowlist" in body.lower() or b"blocked" in body.lower()):
                raise Stop(f"the network policy refused {urlsplit(url).hostname}",
                           f"allow the host {urlsplit(url).hostname} for the shell that runs the tools, then retry")
            raise HttpError(url, e.code, body)
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = e
            if attempt < retries:
                time.sleep(2 ** attempt)
                continue
            raise Stop(f"cannot reach {urlsplit(url).hostname} ({e})",
                       f"check the connection and allow the host {urlsplit(url).hostname} for the shell that runs the tools, then retry")
    raise RuntimeError(f"unreachable: {last}")


def http_json(url, **kw):
    return json.loads(http_get(url, **kw)[0].decode("utf-8-sig"))


# ---- coverage units: which folders (samples) must be taught, and which are skipped with a reason -----------------
def coverage_plan(course):
    """One dict per course.json "coverage_units" entry:
        {"kind", "source", "teach": ['key/unit', ...], "skip": {'key/unit': reason}, "problems": [...]}

    Candidates are the folders of the source at its pin that match "dirs" and not "exclude" ("exclude" is for folders
    that are not units at all, such as a grouping folder). "skip" maps a candidate, written like "dirs" (relative to
    the source), to the reason it is not taught. Every other candidate must be taught. A skip entry that is not a
    candidate (a sample renamed or removed at a new pin) or has no reason is a problem, so a decision never goes stale
    silently, and a sample that appears at a new pin is untaught until someone decides.
    """
    plans = []
    for spec in course.cfg.get("coverage_units", []):
        key = spec["source"]
        dirs = tree_dirs(tree_paths(course.source_dir(key), course.pin_commit(key) or "HEAD"))
        cands = sorted(d for d in dirs if any(segment_match(d, g) for g in spec.get("dirs", []))
                       and not any(segment_match(d, x) for x in spec.get("exclude", [])))
        skip_cfg = {k.strip("/"): (v or "").strip() for k, v in spec.get("skip", {}).items()}
        problems = [f"coverage_units skip `{key}/{u}` is not a unit at the pin (renamed or removed?)" for u in skip_cfg if u not in cands]
        problems += [f"coverage_units skip `{key}/{u}` has no reason" for u, why in skip_cfg.items() if not why]
        plans.append({"kind": spec.get("kind", "S"), "source": key,
                      "teach": [f"{key}/{u}" for u in cands if u not in skip_cfg],
                      "skip": {f"{key}/{u}": skip_cfg[u] for u in cands if u in skip_cfg},
                      "problems": problems})
    return plans


# ---- git: every course folder is a git repository, so any state of the course can be restored -------------------
def git_repo(root):
    """True when root is the top of a git work tree (the course's own repository, not a parent's)."""
    r = run(["git", "-C", str(root), "rev-parse", "--show-toplevel"])
    return r.returncode == 0 and Path(r.stdout.strip()).resolve() == Path(root).resolve()


def git_args(root):
    """git -C root, with a fallback identity when none is configured, so a commit never fails for want of a name."""
    args = ["git", "-C", str(root)]
    if not run(args + ["config", "user.email"]).stdout.strip():
        args += ["-c", "user.name=course-kit", "-c", "user.email=course-kit@localhost"]
    return args


def git_commit(root, message):
    """Stage everything (honouring .gitignore) and commit. Returns the short commit id, or "" when nothing changed.
    Raises RuntimeError when the commit fails."""
    args = git_args(root)
    r = run(args + ["add", "-A"])
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[:300])
    if run(args + ["diff", "--cached", "--quiet"]).returncode == 0:
        return ""
    r = run(args + ["commit", "-q", "-m", message])
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[:300])
    return run(args + ["rev-parse", "--short", "HEAD"]).stdout.strip()


def git_state(root):
    """(last commit 'abc1234 subject', number of uncommitted paths), or None when root is not a course repository."""
    if not git_repo(root):
        return None
    last = run(["git", "-C", str(root), "log", "-1", "--format=%h %s"]).stdout.strip() or "(no commits)"
    dirty = [l for l in run(["git", "-C", str(root), "status", "--porcelain"]).stdout.splitlines() if l.strip()]
    return last, len(dirty)


COURSE_GITIGNORE = """# Rebuilt by stage.py from course.json; never committed
_sources/
tools/compile-check/
**/node_modules/
**/.venv/
**/bin/
**/obj/
__pycache__/
*.pyc
# Docs mirror scratch
**/_raw/
*.part
"""
