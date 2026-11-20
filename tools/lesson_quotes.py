#!/usr/bin/env python3
"""Quote expansion and verification for lessons.

  lesson_quotes.py expand <src.md> <out.md> [--course DIR]
      Replaces every line of the form
          @@QUOTE <source-key>/<path> <first-line> <last-line> <lang>@@
      with a fenced code block copied byte-for-byte (BOM stripped, CRLF -> LF) from the pinned source.

  lesson_quotes.py verify <lesson.md> [--course DIR]
      Independently re-checks the finished lesson. For every fenced block (except mermaid):
        - the paragraph just above it must cite  `<source-key>/<path>`, lines A–B  (or  line A),
          and the block must equal those source lines;
        - blocks whose paragraph says "Illustrative" are skipped and counted (compile_check.py owns them);
        - blocks whose paragraph says "Run output" are skipped and counted (output of a run the lesson reports).
      Then lists every inline "`file`, line(s) N" claim in prose with the cited source text, for review.
      Exit code 1 if a block fails, a claim is unresolved, or a forbidden citation form is used.

Citation paths are  <source-key>/<path inside that source>, where the keys are the "sources" of course.json.
prev/<source-key>/... reads the same file at the previous pin set (for upgrade lessons).
COURSE_PINS=<pin set name> verifies against an older pin set.

Rules the verifier enforces because they caused wrong resolutions before (LESSONS-LEARNED.md, Q1–Q4):
  - write the path first, then the lines:  `key/path/File.cs`, lines 10–20.  The forms "lines 10–20 of `path`"
    and "lines 10–20 of the same file" are rejected;
  - in the paragraph before a quoted block, the quoted range must be the LAST citation of that paragraph.
"""
import re
import sys

from kit import Course, fenced_blocks, pop_course_arg, read_norm

EXT = r"(?:cs|md|csproj|props|targets|json|xml|yaml|yml|txt|proto|ts|js|py|razor|cshtml|fs|vb|sql|sh|ps1)"


def expand(course, src, out):
    pat = re.compile(r"^@@QUOTE (\S+) (\d+) (\d+) (\w+)@@$")
    res, n = [], 0
    for lno, line in enumerate(read_norm(src).split("\n"), 1):
        m = pat.match(line)
        if m:
            path, a, b, lang = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
            lines = course.source_lines(path)
            if not (1 <= a <= b <= len(lines)):
                sys.exit(f"{src}:{lno}: range {a}-{b} is outside {path} ({len(lines)} lines)")
            body = lines[a - 1:b]
            if not body[-1].strip() or not body[0].strip():
                sys.exit(f"{src}:{lno}: quoted range {a}-{b} of {path} starts or ends on a blank line; trim it")
            res += [f"```{lang}", *body, "```"]
            n += 1
        elif line.startswith("@@QUOTE"):
            sys.exit(f"{src}:{lno}: malformed @@QUOTE line: {line}")
        else:
            res.append(line)
    open(out, "w", encoding="utf-8", newline="\n").write("\n".join(res))
    print(f"expanded {n} quotes -> {out}")


def verify(course, lesson):
    keys = course.prefix_regex()
    CITE = re.compile(r"`((?:prev/)?(?:" + keys + r")/[^`]+)`,?\s+lines?\s+(\d+)(?:\s*[–-]\s*(\d+))?")
    FULL = re.compile(r"`((?:prev/)?(?:" + keys + r")/[^`]+\." + EXT + r")`")
    FILE_MENTION = re.compile(r"`([\w./{}<>, -]+\." + EXT + r")`")
    BARE = re.compile(r"\blines?\s+(\d+)(?:\s*[–-]\s*(\d+))?")
    FORBIDDEN = re.compile(r"\blines?\s+\d+(?:\s*[–-]\s*\d+)?\s+(?:of|in)\s+(?:`|the same file|that file|this file)")

    lines = read_norm(lesson).split("\n")
    blocks = list(fenced_blocks(lines))
    in_block = set()
    for lno, _, _, body in blocks:
        in_block.update(range(lno, lno + len(body) + 2))
    order = []  # prose lines and block markers, in document order
    starts = {b[0]: b for b in blocks}
    for n, text in enumerate(lines, 1):
        if n in starts:
            order.append(("block", starts[n]))
        elif n not in in_block:
            order.append(("prose", (n, text)))

    ok = bad = illus = outputs = 0
    full_paths = set()
    for lno, lang, para, body in blocks:
        if lang == "mermaid":
            continue
        if "Illustrative" in para:
            illus += 1
            continue
        if "Run output" in para:
            outputs += 1
            continue
        cites = CITE.findall(para)
        if not cites:
            print(f"[NO CITATION] block at lesson line {lno}: ...{para[-120:]}")
            bad += 1
            continue
        path, a, b = cites[-1]
        a = int(a)
        b = int(b) if b else a
        full_paths.add(path)
        try:
            src = course.source_lines(path)[a - 1:b]
        except (FileNotFoundError, ValueError) as e:
            print(f"[UNREADABLE] block at lesson line {lno}: {e}")
            bad += 1
            continue
        if src == body:
            ok += 1
            continue
        bad += 1
        print(f"[MISMATCH] block at lesson line {lno} vs {path}:{a}-{b}")
        for x, (s, q) in enumerate(zip(src + [""] * 999, body)):
            if s != q:
                print(f"   first diff at block line {x + 1}:\n   src: {s!r}\n   les: {q!r}")
                break
        if len(src) != len(body):
            print(f"   length src={len(src)} lesson={len(body)}")

    forbidden = 0
    for kind, item in order:
        if kind != "prose":
            continue
        n, text = item
        for m in FULL.finditer(text):
            full_paths.add(m.group(1))
        m = FORBIDDEN.search(text)
        if m:
            forbidden += 1
            print(f"[FORBIDDEN FORM] L{n}: \"{m.group(0)}…\" — write `full/path`, lines A–B (path first)")
    by_base = {}
    for p in full_paths:
        by_base.setdefault(p.rsplit("/", 1)[-1], set()).add(p)

    def resolve(name):
        try:
            course.split(name)
            return {name}
        except ValueError:
            return by_base.get(name.rsplit("/", 1)[-1], set())

    prev = course.prev_pins["name"] if course.prev_pins else None
    print(f"PINS: {course.pins['name']}; prev/ -> {prev}")
    print(f"\nCODE BLOCKS: {ok} verified, {bad} failed, {illus} illustrative (skipped), {outputs} run output (skipped)\n")
    print("INLINE LINE CLAIMS (review each):")
    n_inline = unresolved = 0
    current = None
    for kind, item in order:
        if kind == "block":
            _, lang, para, _ = item
            c = CITE.findall(para)
            if c and lang != "mermaid" and "Illustrative" not in para and "Run output" not in para:
                current = c[-1][0]
            continue
        lno, text = item
        events = [(m.start(), "file", m.group(1)) for m in FILE_MENTION.finditer(text)]
        events += [(m.start(), "ref", (int(m.group(1)), int(m.group(2) or m.group(1)))) for m in BARE.finditer(text)]
        for _, what, val in sorted(events, key=lambda e: e[0]):
            if what == "file":
                cands = resolve(val)
                current = next(iter(cands)) if len(cands) == 1 else None
                continue
            a, b = val
            n_inline += 1
            if current is None:
                unresolved += 1
                print(f"  L{lno}: line(s) {a}-{b} -> UNRESOLVED (no single current file; cite the full path first)")
                continue
            try:
                src = course.source_lines(current)
            except (FileNotFoundError, ValueError) as e:
                unresolved += 1
                print(f"  L{lno}: {current}:{a}-{b} -> UNREADABLE ({e})")
                continue
            if b > len(src) or a > b or a < 1:
                unresolved += 1
                print(f"  L{lno}: {current}:{a}-{b} -> OUT OF RANGE ({len(src)} lines)")
                continue
            print(f"  L{lno}: {current}:{a}-{b}")
            for x in range(a, min(b, a + 1) + 1):
                print(f"        {x}: {src[x - 1].strip()[:150]}")
    print(f"\nINLINE CLAIMS: {n_inline} listed, {unresolved} unresolved/out of range, {forbidden} forbidden forms")
    return bad == 0 and unresolved == 0 and forbidden == 0


if __name__ == "__main__":
    argv = sys.argv[1:]
    if not argv or argv[0] not in ("expand", "verify"):
        sys.exit(__doc__)
    course = Course(pop_course_arg(argv))
    if argv[0] == "expand" and len(argv) == 3:
        expand(course, argv[1], argv[2])
    elif argv[0] == "verify" and len(argv) == 2:
        sys.exit(0 if verify(course, argv[1]) else 1)
    else:
        sys.exit(__doc__)
