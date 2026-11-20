#!/usr/bin/env python3
"""Lint and render-check every Mermaid diagram in a lesson.

  check_diagrams.py <lesson.md> [--no-mmdc] [--svg-dir DIR]

Two passes:
  1. Lint (no tools needed): the rules below, each of which broke a diagram in an earlier course
     (LESSONS-LEARNED.md, section D).
  2. Syntax: every diagram is rendered with the Mermaid CLI (mmdc). A diagram that fails to render fails the check.
     mmdc is required; without it the tool stops and asks for it (pass --no-mmdc only to run the lint alone).
     --svg-dir keeps the rendered SVGs (useful for looking at a diagram before delivering it).

Lint errors:
  E1  HTML entity or <br> inside a diagram
  E2  ';' inside a sequenceDiagram message (it ends the statement)
  E3  sequenceDiagram participant named like a keyword (loop, alt, opt, par, rect, critical, break, create, end, ...)
  E4  angle-bracket generics in a label; write ‹T› in flowcharts and sequences, ~T~ in class diagrams
  E5  ‹T› used in a classDiagram (Mermaid rejects it there)
  E6  classDiagram declares both Foo and Foo~T~ (Mermaid treats them as one class); give one an id with a label
  E7  the diagram has no sentence before it, or no "The takeaway:" sentence after it
Lint warnings (reported, do not fail):
  W1  more than 12 nodes or more than 6 sequence participants: consider splitting
  W2  a flowchart node with 5 or more outgoing edges in a TD/TB layout: LR usually reads better
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from kit import Stop, find_tool, read_norm

KEYWORDS = {"loop", "alt", "opt", "par", "rect", "critical", "break", "create", "destroy", "end", "note", "activate",
            "deactivate", "autonumber", "box", "and", "else", "option", "participant", "actor", "link", "links", "title"}
ARROW = r"(?:-->>|->>|--x|-x|-->|->|--\)|-\))"


def diagrams(lines):
    i = 0
    while i < len(lines):
        if lines[i].strip() == "```mermaid":
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            yield i + 1, j + 1, lines[i + 1:j]
            i = j + 1
        else:
            i += 1


def lint(lines, first, last, body):
    errs, warns = [], []
    text = "\n".join(body)
    kind = next((l.strip().split()[0] for l in body if l.strip() and not l.strip().startswith("%%")), "")
    if re.search(r"&[a-zA-Z]+;|&#\d+;|<br\s*/?>", text):
        errs.append("E1 HTML entity or <br> in a label")
    if kind == "sequenceDiagram":
        parts = []
        for l in body:
            s = l.strip()
            m = re.match(r"(?:participant|actor)\s+(\S+)(?:\s+as\s+(.+))?$", s)
            if m:
                parts.append(m.group(1))
                if m.group(1).lower() in KEYWORDS:
                    errs.append(f"E3 participant '{m.group(1)}' is a Mermaid keyword; use an alias id")
            m = re.match(r"\S+\s*" + ARROW + r"\s*[+-]?\S+\s*:(.*)$", s)
            if m and ";" in m.group(1):
                errs.append(f"E2 ';' in message: {s[:70]}")
        if len(parts) > 6:
            warns.append(f"W1 {len(parts)} participants")
    if kind == "classDiagram":
        if "‹" in text or "›" in text:
            errs.append("E5 ‹T› in a classDiagram; use ~T~")
        names = re.findall(r"^\s*class\s+([A-Za-z_]\w*)(~[^~\n]+~)?", text, flags=re.M)
        plain = {n for n, g in names if not g}
        generic = {n for n, g in names if g}
        for n in sorted(plain & generic):
            errs.append(f"E6 both '{n}' and '{n}~T~' are declared; give one an id, e.g. class {n}Of[\"{n} of T\"]")
    else:
        for l in body:
            if re.search(r"\b[A-Z]\w*<[A-Z][\w, ]*>", l):
                errs.append(f"E4 angle-bracket generic: {l.strip()[:70]}")
                break
    if kind in ("flowchart", "graph"):
        first_line = next((l for l in body if l.strip()), "")
        direction = (first_line.split() + ["TD"])[1]
        nodes = set(re.findall(r"(?:^|[\s>|-])([A-Za-z_]\w*)\s*(?:\[|\(|\{)", text))
        if len(nodes) > 12:
            warns.append(f"W1 {len(nodes)} nodes")
        out = {}
        for m in re.finditer(r"^\s*([A-Za-z_]\w*)[^\n]*?(?:-->|-\.->|==>)", text, flags=re.M):
            out[m.group(1)] = out.get(m.group(1), 0) + 1
        wide = [n for n, c in out.items() if c >= 5]
        if wide and direction in ("TD", "TB"):
            warns.append(f"W2 node(s) {', '.join(wide)} fan out to 5+ children in a {direction} layout")
    k = first - 2
    while k >= 0 and not lines[k].strip():
        k -= 1
    before = lines[k] if k >= 0 else ""
    k = last
    while k < len(lines) and not lines[k].strip():
        k += 1
    after = lines[k] if k < len(lines) else ""
    if not before.strip() or before.startswith("#") or before.startswith("```"):
        errs.append("E7 no sentence before the diagram saying what to look at")
    if not after.startswith("The takeaway:"):
        errs.append("E7 no 'The takeaway:' sentence directly after the diagram")
    return errs, warns


def main():
    argv = sys.argv[1:]
    use_mmdc = "--no-mmdc" not in argv
    svg_dir = None
    if "--svg-dir" in argv:
        i = argv.index("--svg-dir")
        svg_dir = Path(argv[i + 1])
        svg_dir.mkdir(parents=True, exist_ok=True)
        del argv[i:i + 2]
    files = [a for a in argv if not a.startswith("--")]
    if len(files) != 1:
        sys.exit(__doc__)
    lines = read_norm(files[0]).split("\n")
    found = list(diagrams(lines))
    mmdc = find_tool("mmdc", ["mmdc.cmd"]) if use_mmdc else None
    if use_mmdc and found and not mmdc:
        raise Stop("the Mermaid CLI (mmdc) is not installed where the tools run",
                   "install Node.js, then run: npm install -g @mermaid-js/mermaid-cli")
    work = Path(tempfile.mkdtemp(prefix="mmd-"))
    failed = warned = 0
    for n, (first, last, body) in enumerate(found, 1):
        errs, warns = lint(lines, first, last, body)
        if mmdc:
            src = work / f"d{n:02d}.mmd"
            out = (svg_dir or work) / f"d{n:02d}.svg"
            src.write_text("\n".join(body) + "\n", encoding="utf-8")
            cmd = [mmdc, "-i", str(src), "-o", str(out)]
            cfg = Path(__file__).with_name("puppeteer.json")
            if cfg.exists():
                cmd += ["-p", str(cfg)]
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                if r.returncode != 0 or not out.exists():
                    msg = [l for l in (r.stderr + r.stdout).splitlines() if l.strip()]
                    errs.append("mmdc: " + " | ".join(msg[:4])[:300])
            except subprocess.TimeoutExpired:
                errs.append("mmdc: timed out after 120 s")
        print(f"diagram {n} (lesson line {first}): {'FAIL' if errs else 'ok'}")
        for e in errs:
            print("   " + e)
        for w in warns:
            print("   " + w)
        failed += bool(errs)
        warned += bool(warns)
    shutil.rmtree(work, ignore_errors=True)
    tail = "" if mmdc or not found else " (lint only, mmdc skipped)"
    print(f"\nDIAGRAMS: {len(found)} found, {failed} failed, {warned} with warnings{tail}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
