#!/usr/bin/env python3
"""Quote expansion and verification for lessons.

  lesson_quotes.py expand <src.md> <out.md> [--course DIR]
      Replaces every line of the form
          @@QUOTE <source-key>/<path> <first-line> <last-line> <lang>@@
      with a fenced code block copied byte-for-byte (BOM stripped, CRLF -> LF) from the pinned source.
      Refuses (and writes nothing) while the source has a @@TODO, a quote inside a list, or a quote whose paragraph
      does not end with `<that path>`, lines <first>–<last>.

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

Rules the verifier enforces because they caused wrong resolutions before (LESSONS-LEARNED.md, Q1–Q4, Q11–Q12):
  - write the path first, then the lines:  `key/path/File.cs`, lines 10–20.  The forms "lines 10–20 of `path`"
    and "lines 10–20 of the same file" are rejected, and so are open ranges ("lines 40–", "line 40 onwards", "40ff");
  - in the paragraph before a quoted block, the quoted range must be the LAST citation of that paragraph;
  - meaning, not only position: the sentence that cites a quoted block or a line reference must name, in backticks,
    a member, type or other identifier (`Build`, `ChatOptions.Tools`), and at least one identifier it names must
    occur in the cited lines. A citation whose sentence names nothing is UNANCHORED; one whose names are not in the
    cited lines is an ANCHOR MISMATCH (usually the wrong file or the wrong lines). Paths in backticks don't count.
"""
import re
import sys

from kit import Course, fenced_blocks, pop_course_arg, read_norm

EXT = (r"(?:cs|md|mdx|csproj|props|targets|slnx?|json|jsonc|xml|yaml|yml|toml|ini|txt|proto|ts|mts|cts|tsx|js|mjs|cjs|jsx|"
       r"vue|svelte|html|css|scss|py|go|mod|java|kt|gradle|properties|rs|razor|cshtml|fs|vb|sql|sh|ps1|bicep|env|lock)")
NAMED = r"(?:Dockerfile|Containerfile|Makefile|Procfile)"
CODE_SPAN = re.compile(r"`([^`\n]+)`")
# Words that occur in almost any code, so naming only them anchors nothing.
STOPWORDS = {"null", "true", "false", "var", "new", "return", "this", "base", "void", "string", "int", "bool", "object",
             "public", "private", "protected", "internal", "static", "async", "await", "class", "interface", "get",
             "set", "value", "if", "else", "for", "foreach", "in", "is", "as", "using", "namespace", "default", "ref",
             "out", "sealed", "virtual", "override", "abstract", "readonly", "const", "task", "valuetask",
             # other languages the samples of a polyglot course use
             "def", "self", "none", "nil", "err", "func", "function", "let", "import", "from", "export", "package",
             "fn", "pub", "struct", "type", "lambda", "pass", "raise", "with", "yield", "go", "defer", "map", "any"}
OPEN_RANGE = re.compile(r"\blines?\s+\d+\s*[–-](?!\s*\d)|\blines?\s+\d+\s*(?:ff\b|f\.|onwards?\b|and (?:below|after|following)\b|to the end\b)"
                        r"|\bfrom line\s+\d+(?!\s*(?:to|[–-])\s*\d)")
LIST_ITEM = re.compile(r"^\s*(?:\d+[.)]|[-*+])\s")


def is_path(span):
    return "/" in span or "\\" in span or bool(re.search(r"\." + EXT + r"$|^" + NAMED + r"$", span))


def anchors(sentence):
    """Identifiers a sentence names in backticks (paths excluded), in order."""
    out = []
    for span in CODE_SPAN.findall(sentence):
        if is_path(span):
            continue
        for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", span):
            if len(tok) > 1 and tok.lower() not in STOPWORDS and tok not in out:
                out.append(tok)
    return out


def anchored(names, lines):
    text = "\n".join(lines)
    return [n for n in names if re.search(r"(?<![A-Za-z0-9_])" + re.escape(n) + r"(?![A-Za-z0-9_])", text)]


def sentence_at(text, pos):
    """The sentence of text that contains position pos. Full stops inside code spans never end a sentence."""
    masked = CODE_SPAN.sub(lambda m: "`" + "x" * (len(m.group(0)) - 2) + "`", text)
    start = 0
    for m in re.finditer(r"(?<=[.!?])\s+", masked):
        if m.start() >= pos:
            return text[start:m.start()]
        start = m.end()
    return text[start:]


def anchor_problem(sentence, lines):
    """None when the sentence names an identifier that occurs in lines; otherwise the reason."""
    names = anchors(sentence)
    if not names:
        return "UNANCHORED: the citing sentence names no identifier in backticks; name the member or type it shows"
    if not anchored(names, lines):
        return f"ANCHOR MISMATCH: the sentence names {', '.join('`' + n + '`' for n in names[:6])}, none of which occurs in the cited lines"
    return None


def cite_regex(course):
    return re.compile(r"`((?:prev/)?(?:" + course.prefix_regex() + r")/[^`]+)`,?\s+lines?\s+(\d+)(?:\s*[–-]\s*(\d+))?")


def expand(course, src, out):
    """Expand @@QUOTE markers. Refuses, before writing anything, a source that is not finished or not well formed:
    a @@TODO left from new_lesson.py, a quote inside a list (Q6), or a quote whose paragraph does not end with the
    citation of exactly that file and range (Q2, Q3)."""
    pat = re.compile(r"^@@QUOTE (\S+) (\d+) (\d+) (\w+)@@$")
    cite = cite_regex(course)
    lines = read_norm(src).split("\n")
    errs = [f"{src}:{n}: unfinished: {l.strip()[:100]}" for n, l in enumerate(lines, 1) if "@@TODO" in l]
    res, count = [], 0
    for lno, line in enumerate(lines, 1):
        m = pat.match(line)
        if not m:
            if line.lstrip().startswith("@@QUOTE"):
                errs.append(f"{src}:{lno}: malformed or indented @@QUOTE line (it must start the line): {line.strip()}")
            res.append(line)
            continue
        path, a, b, lang = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
        k = lno - 2
        while k >= 0 and not lines[k].strip():
            k -= 1
        para = []
        while k >= 0 and lines[k].strip() and not lines[k].startswith(("```", "@@QUOTE", "#")):
            para.insert(0, lines[k])
            k -= 1
        if para and LIST_ITEM.match(para[0]):
            errs.append(f"{src}:{lno}: @@QUOTE inside a list item; use bold-numbered paragraphs (LESSONS-LEARNED Q6)")
        found = cite.findall(" ".join(para))
        want = f"`{path}`, " + (f"line {a}" if a == b else f"lines {a}–{b}")
        if not found or (found[-1][0], int(found[-1][1]), int(found[-1][2] or found[-1][1])) != (path, a, b):
            got = f"`{found[-1][0]}`, lines {found[-1][1]}–{found[-1][2] or found[-1][1]}" if found else "no citation"
            errs.append(f"{src}:{lno}: the paragraph before this quote must end its citations with {want}; its last is {got}")
        try:
            src_lines = course.source_lines(path)
        except (FileNotFoundError, ValueError) as e:
            errs.append(f"{src}:{lno}: {e}")
            continue
        if not (1 <= a <= b <= len(src_lines)):
            errs.append(f"{src}:{lno}: range {a}-{b} is outside {path} ({len(src_lines)} lines)")
            continue
        body = src_lines[a - 1:b]
        if not body[-1].strip() or not body[0].strip():
            errs.append(f"{src}:{lno}: quoted range {a}-{b} of {path} starts or ends on a blank line; trim it")
            continue
        res += [f"```{lang}", *body, "```"]
        count += 1
    if errs:
        print("\n".join(errs))
        sys.exit(f"expand refused: {len(errs)} problem(s) in {src}; fix the source and expand again")
    open(out, "w", encoding="utf-8", newline="\n").write("\n".join(res))
    print(f"expanded {count} quotes -> {out}")


def verify(course, lesson):
    keys = course.prefix_regex()
    CITE = cite_regex(course)
    FULL = re.compile(r"`((?:prev/)?(?:" + keys + r")/[^`]+(?:\." + EXT + r"|/" + NAMED + r"))`")
    FILE_MENTION = re.compile(r"`((?:[\w./{}<>, -]+\." + EXT + r")|(?:[\w./-]*/)?" + NAMED + r")`")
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
            last = list(CITE.finditer(para))[-1]
            problem = anchor_problem(sentence_at(para, last.start()), body)
            if problem:
                bad += 1
                print(f"[{problem.split(':')[0]}] block at lesson line {lno} ({path}:{a}-{b}):{problem.split(':', 1)[1]}")
                continue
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
        m = OPEN_RANGE.search(text)
        if m:
            forbidden += 1
            print(f"[OPEN RANGE] L{n}: \"{m.group(0)}…\" — give both ends: `full/path`, lines A–B")
    by_base = {}
    for p in full_paths:
        by_base.setdefault(p.rsplit("/", 1)[-1], set()).add(p)

    def resolve(name):
        try:
            course.split(name)
            return {name}
        except ValueError:
            return by_base.get(name.rsplit("/", 1)[-1], set())

    # Each prose line's paragraph (joined) and its offset in it, so a reference is judged by its whole sentence even
    # when the paragraph is wrapped. A heading or a table row is its own context.
    para_of, group = {}, []

    def flush():
        joined = " ".join(t for _, t in group)
        pos = 0
        for n, t in group:
            para_of[n] = (joined, pos)
            pos += len(t) + 1
        group.clear()
    for kind, item in order:
        if kind == "block":
            flush()
            continue
        n, text = item
        if not text.strip() or text.startswith("#") or text.lstrip().startswith("|"):
            flush()
            if text.strip():
                para_of[n] = (text, 0)
            continue
        group.append((n, text))
    flush()

    prev = course.prev_pins["name"] if course.prev_pins else None
    print(f"PINS: {course.pins['name']}; prev/ -> {prev}")
    print(f"\nCODE BLOCKS: {ok} verified, {bad} failed, {illus} illustrative (skipped), {outputs} run output (skipped)\n")
    print("INLINE LINE CLAIMS (review each):")
    n_inline = unresolved = unanchored = 0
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
        for pos, what, val in sorted(events, key=lambda e: e[0]):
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
            ptext, off = para_of.get(lno, (text, 0))
            problem = anchor_problem(sentence_at(ptext, off + pos), src[a - 1:b])
            unanchored += bool(problem)
            print(f"  L{lno}: {current}:{a}-{b}" + (f" -> {problem}" if problem else f"  (names {', '.join(anchored(anchors(sentence_at(ptext, off + pos)), src[a - 1:b])[:3])})"))
            for x in range(a, min(b, a + 1) + 1):
                print(f"        {x}: {src[x - 1].strip()[:150]}")
    print(f"\nINLINE CLAIMS: {n_inline} listed, {unresolved} unresolved/out of range, {forbidden} forbidden forms, {unanchored} unanchored or mismatched")
    return bad == 0 and unresolved == 0 and forbidden == 0 and unanchored == 0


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
