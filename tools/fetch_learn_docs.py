#!/usr/bin/env python3
"""Mirror one Microsoft Learn docset as Markdown for offline study, optionally filtered to one language.

  fetch_learn_docs.py --base https://learn.microsoft.com/en-us/<docset>/ --out <folder>
                      [--keep-zone programming-language-csharp] [--foreign-code python,go,...]
                      [--resume] [--limit N] [--no-follow] [--delay 0.3] [--max-failures 15]

How it works:
  * Page list: the docset's own table of contents (<base>toc.json), plus in-docset pages linked from content.
  * Content:   GET <page>?accept=text/markdown returns the page's source Markdown.
  * Languages: Learn marks language-specific parts with   ::: zone pivot="<name>"  ...  ::: zone-end.
               With --keep-zone, zones of that pivot are kept, other pivot zones are dropped, and text outside zones
               is kept. Pages that end up with no kept-language content go to _other-languages/.
               Without --keep-zone nothing is filtered.
  * Every raw page is kept under _raw/, so an interrupted run continues with --resume without fetching again,
    and a changed filter can be re-applied offline.

Output:
  <path>.md          one file per page, same structure as the site's URLs, with a small front matter
                     (title, source_url, updated_at, git_commit_id, language_filter)
  media and images   copied next to the pages that use them
  _other-languages/  pages with no content in the kept language
  index.md           the TOC, linking to local files
  manifest.json      per-page result;  mirror.json  run metadata (base, date, filter, counts, complete or not)
  REPORT.md          summary, failures and pages that need a human look
  INCOMPLETE         present while a run is unfinished or was aborted; removed only by a complete run

Exit codes: 0 complete with no page errors; 1 complete but some pages failed (see REPORT.md), or aborted after too
many failures (run again with --resume); 2 STOP: the site cannot be reached and the learner must allow the host.
Standard library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import posixpath
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kit import KIT_VERSION, Stop  # noqa: E402

SITE = "https://learn.microsoft.com"
FM_KEYS = ["title", "description", "canonicalUrl", "ms.date", "updated_at", "git_commit_id", "source_path"]
UA = "course-kit-docs-mirror/3 (personal offline study copy)"
MAX_IMAGE_BYTES = 25 * 1024 * 1024

ZONE_START = re.compile(r'^\s*:::\s*zone\s+pivot\s*=\s*"([^"]+)"\s*$')
ZONE_OTHER = re.compile(r'^\s*:::\s*zone\s+(?!pivot)\w+\s*=')
ZONE_END = re.compile(r"^\s*:::\s*zone-end\s*$")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w#+.-]*)")
MD_LINK = re.compile(r"(!?\[[^\]]*\]\()([^)\s]+)((?:\s+\"[^\"]*\")?\))")
HTML_SRC = re.compile(r'(<img\b[^>]*?\bsrc=")([^"]+)(")', re.I)
BAD_CHARS = re.compile(r'[<>:"|?*\x00-\x1f]')


class Aborted(Exception):
    pass


def norm(url: str) -> str:
    s = urlsplit(url)
    return urlunsplit((s.scheme, s.netloc, s.path, "", ""))


def safe_rel(rel: str) -> str:
    """A relative path that cannot leave the output folder and is valid on Windows."""
    parts = []
    for p in rel.replace("\\", "/").split("/"):
        if p in ("", ".", ".."):
            continue
        p = BAD_CHARS.sub("_", p).rstrip(". ")
        parts.append(p or "_")
    return "/".join(parts)


class Mirror:
    def __init__(self, args):
        self.base = args.base if args.base.endswith("/") else args.base + "/"
        if urlsplit(self.base).scheme != "https" or not urlsplit(self.base).netloc:
            sys.exit("--base must be an https URL of a docset root, e.g. https://learn.microsoft.com/en-us/agent-framework/")
        self.site = "{0.scheme}://{0.netloc}".format(urlsplit(self.base))
        self.out = Path(args.out)
        self.raw = self.out / "_raw"
        self.keep = set(args.keep_zone)
        self.foreign = {x.strip().lower() for x in args.foreign_code.split(",") if x.strip()}
        self.kept_langs = {z.rsplit("-", 1)[-1].lower() for z in self.keep} | ({"cs", "c#"} if any("csharp" in z for z in self.keep) else set())
        self.args = args
        self.failures_in_a_row = 0
        self.fetched = self.reused = 0
        self.image_errors = []

    # ------------------------------------------------------------------ network
    def get(self, url: str):
        """Returns (status, content_type, bytes, final_url). Retries transient errors; raises Stop when the host is unreachable."""
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/markdown, application/json, */*"})
        last = None
        for attempt in range(5):
            try:
                with urllib.request.urlopen(req, timeout=45) as r:
                    data = r.read()
                    time.sleep(self.args.delay)
                    self.failures_in_a_row = 0
                    return r.status, r.headers.get("Content-Type", ""), data, r.geturl()
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504):
                    ra = e.headers.get("Retry-After") if e.headers else None
                    wait = min(float(ra) if ra and ra.isdigit() else 2 ** attempt * 2, 120)
                    print(f"    HTTP {e.code}; retry in {wait:.0f}s")
                    time.sleep(wait)
                    last = f"HTTP {e.code}"
                    continue
                body = (e.read(400) or b"").lower()
                if e.code in (403, 407) and any(w in body for w in (b"proxy", b"allowlist", b"blocked", b"policy")):
                    raise Stop(f"the network policy refused {urlsplit(url).hostname}",
                               f"allow {urlsplit(url).hostname} for the shell that runs the tools, then run again with --resume")
                self.failures_in_a_row = 0
                return e.code, e.headers.get("Content-Type", "") if e.headers else "", b"", url
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                last = str(getattr(e, "reason", e))
                wait = 2 ** attempt * 2
                print(f"    {last}; retry in {wait}s")
                time.sleep(wait)
        self.failures_in_a_row += 1
        if self.fetched == 0 and self.failures_in_a_row >= 1:
            raise Stop(f"cannot reach {urlsplit(url).hostname} ({last})",
                       f"check the connection and allow {urlsplit(url).hostname} for the shell that runs the tools, then run again")
        if self.failures_in_a_row >= self.args.max_failures:
            raise Aborted(f"{self.failures_in_a_row} requests in a row failed ({last})")
        return 0, "", b"", url

    # ------------------------------------------------------------------ urls
    def in_docset(self, url: str) -> bool:
        return norm(url).startswith(self.base)

    @staticmethod
    def is_page(url: str) -> bool:
        return "." not in urlsplit(url).path.rsplit("/", 1)[-1]

    def md_path(self, page_url: str) -> str:
        rel = norm(page_url)[len(self.base):]
        if rel == "":
            rel = "_docset-root"          # index.md is the mirror's own table of contents
        elif rel.endswith("/"):
            rel += "index"
        return safe_rel(rel + ".md")

    # ------------------------------------------------------------------ markdown
    @staticmethod
    def split_front_matter(text: str):
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if text.startswith("---\n"):
            end = text.find("\n---\n", 4)
            if end != -1:
                fm = {}
                for line in text[4:end].split("\n"):
                    m = re.match(r"^'?([\w.:-]+?)'?:\s*(.*)$", line)
                    if m and m.group(1) in FM_KEYS:
                        fm[m.group(1)] = m.group(2).strip()
                return fm, text[end + 5:]
        return {}, text

    def filter_zones(self, body: str):
        out, zone, depth, problems = [], None, 0, []
        pivots, in_fence, other_depth = set(), None, 0
        for n, line in enumerate(body.split("\n"), 1):
            f = FENCE.match(line)
            if f and (in_fence is None or f.group(1)[0] == in_fence[0] and len(f.group(1)) >= len(in_fence)):
                in_fence = None if in_fence else f.group(1)
            if not in_fence:
                m = ZONE_START.match(line)
                if m:
                    depth += 1
                    if depth > 1:
                        problems.append(f"nested pivot zone at line {n}")
                    zone = [z.strip() for z in re.split(r"[,\s]+", m.group(1)) if z.strip()]
                    pivots.update(zone)
                    if self.keep:
                        continue
                elif ZONE_OTHER.match(line):
                    other_depth += 1          # e.g. zone target="docs": not a language, keep the lines
                elif ZONE_END.match(line):
                    if other_depth:
                        other_depth -= 1
                    else:
                        depth -= 1
                        if depth < 0:
                            problems.append(f"zone-end without start at line {n}")
                            depth = 0
                        zone = None
                        if self.keep:
                            continue
            if zone is None or not self.keep or self.keep & set(zone):
                out.append(line)
        if depth != 0:
            problems.append("unclosed pivot zone at end of page")
        text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"
        return text, {"pivots": sorted(pivots), "problems": problems}

    @staticmethod
    def code_langs(text: str) -> set:
        langs, in_fence = set(), None
        for line in text.split("\n"):
            f = FENCE.match(line)
            if f:
                if in_fence is None:
                    in_fence = f.group(1)
                    if f.group(2):
                        langs.add(f.group(2).lower())
                elif f.group(1)[0] == in_fence[0] and len(f.group(1)) >= len(in_fence):
                    in_fence = None
        return langs

    def rewrite_refs(self, text: str, page_url: str, dest_rel: str):
        dest_dir = posixpath.dirname(dest_rel) or "."
        images, pages = [], set()

        def target(raw: str, is_img: bool) -> str:
            if raw.startswith(("#", "mailto:", "data:")):
                return raw
            absu = urljoin(page_url, raw)
            frag = urlsplit(absu).fragment
            if self.in_docset(absu):
                if is_img or not self.is_page(absu):
                    local = safe_rel(norm(absu)[len(self.base):])
                    if is_img:
                        images.append((norm(absu), local))
                    return posixpath.relpath(local, dest_dir)
                pages.add(norm(absu))
                return posixpath.relpath(self.md_path(absu), dest_dir) + (f"#{frag}" if frag else "")
            if is_img and absu.startswith(self.site):
                local = safe_rel("_external" + urlsplit(absu).path)
                images.append((norm(absu), local))
                return posixpath.relpath(local, dest_dir)
            return absu

        out, in_fence = [], None
        for line in text.split("\n"):
            f = FENCE.match(line)
            if f:
                if in_fence is None:
                    in_fence = f.group(1)
                elif f.group(1)[0] == in_fence[0] and len(f.group(1)) >= len(in_fence):
                    in_fence = None
                out.append(line)
                continue
            if in_fence:
                out.append(line)
                continue
            line = MD_LINK.sub(lambda m: m.group(1) + target(m.group(2), m.group(1).startswith("!")) + m.group(3), line)
            line = HTML_SRC.sub(lambda m: m.group(1) + target(m.group(2), True) + m.group(3), line)
            out.append(line)
        return "\n".join(out), images, pages

    @staticmethod
    def clean_title(t: str) -> str:
        return re.sub(r"\s*\|\s*Microsoft Learn\s*$", "", t.strip().strip("'\""))

    def process(self, md_text: str, url: str) -> dict:
        fm, body = self.split_front_matter(md_text)
        filtered, st = self.filter_zones(body)
        langs = self.code_langs(filtered)
        zoned = bool(st["pivots"])
        status = "ok"
        if self.keep:
            if zoned and not (self.keep & set(st["pivots"])):
                status = "other-language"
            elif not zoned and (langs & self.foreign) and not (langs & self.kept_langs):
                status = "other-language"
        flags = list(st["problems"])
        if self.keep and status == "ok" and not zoned and langs & self.foreign:
            flags.append("no zones; contains code in other languages too: " + ", ".join(sorted(langs & self.foreign)))
        if ":::moniker" in body.replace(" ", ""):
            flags.append("has version monikers (::: moniker range); all versions were kept")
        dest = self.md_path(url) if status == "ok" else "_other-languages/" + self.md_path(url)
        filtered = re.sub(r"^#\s+(.*)$", lambda m: "# " + self.clean_title(m.group(1)), filtered, count=1, flags=re.M)
        text, images, pages = self.rewrite_refs(filtered, url, dest)
        title = self.clean_title(fm.get("title", "")) or url
        header = {
            "title": title, "description": fm.get("description", "").strip("'\""), "source_url": url,
            "ms_date": fm.get("ms.date"), "updated_at": fm.get("updated_at"), "git_commit_id": fm.get("git_commit_id"),
            "source_path": fm.get("source_path"),
            "language_filter": ("none" if not self.keep else ("kept zones: " + ", ".join(sorted(self.keep)) if zoned else "page has no language zones")
                                if status == "ok" else "no content in the kept language"),
        }
        fm_text = "---\n" + "".join(f"{k}: {json.dumps(v, ensure_ascii=False)}\n" for k, v in header.items() if v) + "---\n\n"
        return {"status": status, "title": title, "dest": dest, "content": fm_text + text, "images": images, "pages": pages,
                "flags": flags, "zoned": zoned, "updated_at": fm.get("updated_at"), "git_commit_id": fm.get("git_commit_id")}

    # ------------------------------------------------------------------ run
    def page_markdown(self, url: str):
        """(text, error). Uses _raw when resuming."""
        raw = self.raw / "pages" / self.md_path(url)
        meta = raw.with_suffix(".meta.json")
        if self.args.resume and raw.exists() and meta.exists():
            m = json.loads(meta.read_text(encoding="utf-8"))
            self.reused += 1
            return raw.read_text(encoding="utf-8"), None, m.get("final", url)
        status, ctype, data, final = self.get(url + "?accept=text/markdown")
        if status == 0:
            return None, "no response after retries", url
        if status != 200 or "markdown" not in ctype:
            return None, f"HTTP {status}, {ctype or 'no content type'}", final
        self.fetched += 1
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("utf-8", "replace")
        raw.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(raw, text)
        write_atomic(meta, json.dumps({"final": norm(final), "fetched": dt.datetime.now(dt.timezone.utc).isoformat()}))
        return text, None, final

    def walk_toc(self, items, depth=0, out=None):
        out = [] if out is None else out
        for it in items or []:
            href = it.get("href")
            out.append((depth, it.get("toc_title", ""), urljoin(self.base, href) if href else None))
            self.walk_toc(it.get("children"), depth + 1, out)
        return out

    def run(self) -> int:
        a = self.args
        self.out.mkdir(parents=True, exist_ok=True)
        marker = self.out / "INCOMPLETE"
        marker.write_text("A mirror run started and has not finished. Run fetch_learn_docs.py again with --resume.\n", encoding="utf-8")
        started = dt.datetime.now(dt.timezone.utc)
        print(f"TOC: {self.base}toc.json")
        toc_raw = self.raw / "toc.json"
        if a.resume and toc_raw.exists():
            toc_json = json.loads(toc_raw.read_text(encoding="utf-8"))
        else:
            status, ctype, data, _ = self.get(self.base + "toc.json")
            if status != 200:
                sys.exit(f"{self.base}toc.json returned HTTP {status}. --base must be the docset root (the folder that holds toc.json).")
            toc_json = json.loads(data.decode("utf-8-sig"))
            toc_raw.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(toc_raw, json.dumps(toc_json))
        toc = self.walk_toc(toc_json.get("items"))
        queue = []
        for _, _, u in toc:
            if u and self.in_docset(u) and self.is_page(u) and norm(u) not in queue:
                queue.append(norm(u))
        in_toc = set(queue)
        print(f"  {len(queue)} docset pages in the TOC")

        manifest, done, got_images, dests = {}, set(), set(), {}
        aborted = None
        i = 0
        try:
            while i < len(queue) and not (a.limit and len(done) >= a.limit):
                url = queue[i]
                i += 1
                if url in done:
                    continue
                done.add(url)
                print(f"[{len(done):>4}/{len(queue)}] {url[len(self.base):] or '(root)'}")
                text, err, final = self.page_markdown(url)
                if err:
                    manifest[url] = {"status": "error", "reason": err}
                    continue
                if norm(final) != url:
                    manifest[url] = {"status": "redirect", "to": norm(final)}
                    if self.in_docset(final) and norm(final) not in queue:
                        queue.append(norm(final))
                    continue
                p = self.process(text, url)
                clash = dests.get(p["dest"].lower())
                if clash and clash != url:
                    p["flags"].append(f"file name differs only by case from {clash}; one overwrites the other on Windows")
                dests[p["dest"].lower()] = url
                dest = self.out / p["dest"]
                dest.parent.mkdir(parents=True, exist_ok=True)
                write_atomic(dest, p["content"])
                manifest[url] = {k: p[k] for k in ("status", "title", "dest", "flags", "zoned", "updated_at", "git_commit_id")}
                manifest[url]["in_toc"] = url in in_toc
                manifest[url]["images"] = [l for _, l in p["images"]]
                for src, local in p["images"]:
                    if local in got_images:
                        continue
                    got_images.add(local)
                    target = self.out / local
                    if target.exists() and target.stat().st_size > 0:
                        continue
                    st, _, data, _ = self.get(src)
                    if st == 200 and 0 < len(data) <= MAX_IMAGE_BYTES:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        tmp = target.with_name(target.name + ".part")
                        tmp.write_bytes(data)
                        os.replace(tmp, target)
                    else:
                        self.image_errors.append(f"{src} (HTTP {st}, {len(data)} bytes) used by {p['dest']}")
                if p["status"] == "ok" and not a.no_follow:
                    for lp in sorted(p["pages"]):
                        if lp not in done and lp not in queue:
                            queue.append(lp)
        except Aborted as e:
            aborted = str(e)
            print("ABORTED:", aborted)
        except KeyboardInterrupt:
            aborted = "interrupted by the user"
            print("ABORTED:", aborted)
        complete = aborted is None and not a.limit
        self.write_outputs(toc, manifest, started, got_images, aborted, complete, len(queue) - len(done))
        errors = sum(1 for e in manifest.values() if e["status"] == "error")
        if complete:
            marker.unlink(missing_ok=True)
        print(f"\n{len(manifest)} pages processed ({self.fetched} fetched, {self.reused} reused), {errors} errors, "
              f"{len(self.image_errors)} image problems; {'complete' if complete else 'INCOMPLETE'}")
        return 0 if complete and not errors else 1

    def write_outputs(self, toc, manifest, started, got_images, aborted, complete, pending):
        def entry(u):
            return manifest.get(norm(u), {}) if u else {}
        idx = [f"# Offline mirror of {self.base}", "",
               f"Mirrored on {started:%Y-%m-%d %H:%M} UTC. Language filter: {', '.join(sorted(self.keep)) or 'none'}."
               + ("" if complete else " **This mirror is incomplete.**"), ""]
        for depth, title, u in toc:
            pad, e = "  " * depth, entry(u)
            if e.get("status") == "ok":
                idx.append(f"{pad}- [{title}]({e['dest']})")
            elif e.get("status") == "other-language":
                idx.append(f"{pad}- {title} *(other language: [{e['dest']}]({e['dest']}))*")
            elif u and not self.in_docset(u):
                idx.append(f"{pad}- [{title}]({u}) *(external)*")
            elif u:
                idx.append(f"{pad}- {title} *({e.get('status', 'not fetched')})*")
            else:
                idx.append(f"{pad}- **{title}**")
        extra = sorted(u for u, e in manifest.items() if e.get("status") == "ok" and not e.get("in_toc"))
        if extra:
            idx += ["", "## Linked from content but not in the TOC", ""] + [f"- [{manifest[u]['title']}]({manifest[u]['dest']})" for u in extra]
        write_atomic(self.out / "index.md", "\n".join(idx) + "\n")
        write_atomic(self.out / "manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        by = {}
        for u, e in manifest.items():
            by.setdefault(e["status"], []).append(u)
        newest = max((e.get("updated_at") or "" for e in manifest.values()), default="")
        write_atomic(self.out / "mirror.json", json.dumps({
            "base": self.base, "started_utc": started.isoformat(), "keep_zones": sorted(self.keep), "complete": complete,
            "aborted": aborted, "pages": {k: len(v) for k, v in by.items()}, "pending": pending,
            "newest_updated_at": newest, "kit_version": KIT_VERSION}, indent=2))
        rep = ["# Mirror report", "", f"Base: {self.base}  ", f"Run: {started:%Y-%m-%d %H:%M} UTC  ",
               f"Result: {'complete' if complete else 'INCOMPLETE'}" + (f" ({aborted}; {pending} pages not reached; run again with --resume)" if aborted else
                                                                        (" (trial run with --limit)" if self.args.limit else "")) + "  ",
               f"Newest page `updated_at`: {newest or 'unknown'}", "", "| Status | Pages |", "|---|---|"]
        rep += [f"| {k} | {len(v)} |" for k, v in sorted(by.items())]
        rep += ["", f"Images downloaded or already present: {len(got_images) - len(self.image_errors)}", ""]
        if by.get("error"):
            rep += ["## Pages that failed", ""] + [f"- {u}: {manifest[u]['reason']}" for u in by["error"]] + [""]
        if self.image_errors:
            rep += ["## Images that failed", ""] + [f"- {x}" for x in self.image_errors] + [""]
        if by.get("other-language"):
            rep += ["## Moved to `_other-languages/`", ""] + [f"- `{manifest[u]['dest']}`" for u in by["other-language"]] + [""]
        flagged = [e for e in manifest.values() if e.get("flags")]
        if flagged:
            rep += ["## Needs a look", ""] + [f"- `{e['dest']}`: {'; '.join(e['flags'])}" for e in flagged] + [""]
        if by.get("redirect"):
            rep += ["## Redirects", ""] + [f"- {u} -> {manifest[u]['to']}" for u in by["redirect"]] + [""]
        write_atomic(self.out / "REPORT.md", "\n".join(rep) + "\n")


def write_atomic(path: Path, text: str):
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, help="docset root, the folder that holds toc.json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--keep-zone", action="append", default=[], help='pivot to keep, e.g. programming-language-csharp (repeatable)')
    ap.add_argument("--foreign-code", default="python,py,go,golang,java,javascript,js,typescript,ts",
                    help="fence languages that mark a page as another language when it has no zones")
    ap.add_argument("--delay", type=float, default=0.3, help="seconds between requests")
    ap.add_argument("--limit", type=int, default=0, help="only process N pages (trial run; leaves the mirror INCOMPLETE)")
    ap.add_argument("--resume", action="store_true", help="reuse pages already saved under _raw/")
    ap.add_argument("--no-follow", action="store_true", help="don't add linked pages missing from the TOC")
    ap.add_argument("--max-failures", type=int, default=15, help="abort after this many failed requests in a row")
    sys.exit(Mirror(ap.parse_args()).run())


if __name__ == "__main__":
    main()
