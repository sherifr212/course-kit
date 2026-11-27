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
        base = (self.root / src.get("dir", key)) if src.get("in_course", True) else self.source_dir(key)
        return (base / rel).read_bytes()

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
