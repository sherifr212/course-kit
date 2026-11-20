#!/usr/bin/env python3
"""Scan the pinned sources for the constructs the coverage catalog is built from (C# sources).

  scan_inventory.py [--course DIR] [--source KEY ...] [--path PREFIX] [--out FILE]

The catalog (catalog.md) is not a standard list of patterns. It is the inventory of what THIS technology's source
actually contains, so that every pattern is taught where it appears and none is missed. This scan produces the raw
material: every match with its file and line at the pinned tag, grouped by the kind of construct. The course author
(Claude) then reads the matches, names the patterns they form, and writes the catalog items.

It finds, with `git grep` at the pinned tag (so nothing depends on the working tree):
  builders            classes named *Builder, and extension methods whose `this` parameter is a builder
  registration        extension methods on IServiceCollection / IHostApplicationBuilder / IEndpointRouteBuilder
  decorators          Delegating* bases and their subclasses; classes that take and hold an inner instance of their own interface
  options objects     classes and records named *Options / *Settings / *Config, and public methods that take one
                      (per-call options objects and construction options), plus IOptions<T> use
  factories           static Create*/From*/Parse methods, abstract Create* (factory methods)
  template methods    public non-virtual members next to protected abstract/virtual *Core members
  strategies          public interfaces and abstract classes accepted by constructors or settable properties
  cloning             Clone() methods and copy constructors
  service querying    GetService( implementations
  ambient context     AsyncLocal<T> fields
  serialization       [JsonDerivedType], JsonSerializerContext subclasses
  experimental        [Experimental("ID")] ids
  disposal            IAsyncDisposable / IDisposable implementations
  events and streams  IAsyncEnumerable<T> returning public members, event declarations, Channel<T>
A scan is a net, not a verdict: it has false positives and misses patterns that have no naming convention.
Reading the source remains the author's job.
"""
import re
import sys
import subprocess
from pathlib import Path

from kit import Course, pop_course_arg

SCANS = [
    ("builders: classes", r"Builder", r"(class|record|struct|interface)\s+\w*Builder\b"),
    ("builders: extension methods", r"this .*Builder", r"static\s+[\w<>\[\]?, .]+\s+\w+(<[^>]+>)?\(\s*this\s+[\w.<>?, ]*Builder(<[^>]*>)?\s+\w+"),
    ("registration: DI and endpoints", r"this (IServiceCollection|IHostApplicationBuilder|IEndpointRouteBuilder|IHostBuilder|WebApplicationBuilder)", r"static\s+[\w<>\[\]?, .]+\s+\w+(<[^>]+>)?\(\s*this\s+(IServiceCollection|IHostApplicationBuilder|IEndpointRouteBuilder|IHostBuilder|WebApplicationBuilder)\s+\w+"),
    ("decorators: Delegating bases and subclasses", r"Delegating", r"class\s+\w+[^{;]*[:,]\s*Delegating\w+|class\s+Delegating\w+"),
    ("decorators: inner field of own abstraction", r"[Ii]nner", r"(protected|private|public)\s+[\w<>?]+\s+(Inner\w*|_inner\w*)\s*[{;=]"),
    ("options objects: types", r"(Options|Settings|Configuration|Config)", r"(class|record|struct)\s+\w*(Options|Settings|Configuration|Config)\b"),
    ("options objects: methods that take one", r"public .*(Options|Settings)", r"public\s+[^=;{]*\(\s*[^)]*\b\w*(Options|Settings)\??\s+\w+\s*(=\s*null)?[,)]"),
    ("options objects: IOptions pattern", r"(IOptions|Configure<|AddOptions<)", r"IOptions(Monitor|Snapshot)?<\w+>|\.Configure<\w+>\(|AddOptions<\w+>\("),
    ("factories: static Create/From", r"public static .*(Create|From|Parse)", r"public\s+static\s+[\w<>\[\]?, .]+\s+(Create\w*|From\w+|Parse)\s*(<[^>]+>)?\("),
    ("factories: factory methods", r"(abstract|virtual) .*Create", r"(protected|public)\s+(abstract|virtual)\s+[\w<>\[\]?, .]+\s+Create\w*\("),
    ("template methods: *Core members", r"protected .*Core", r"protected\s+(internal\s+)?(abstract|virtual)\s+[\w<>\[\]?, .]+\s+\w+Core(Async)?\("),
    ("strategies: abstract seams", r"public (abstract|interface)", r"public\s+abstract\s+(partial\s+)?class\s+\w+|public\s+interface\s+I\w+"),
    ("cloning", r"(Clone\(\)| other\))", r"\bClone\(\)|protected\s+\w+\(\s*\w+\s+other\s*\)"),
    ("service querying", r"GetService", r"object\?\s+GetService\(|GetService<\w+>\("),
    ("ambient context", r"AsyncLocal<", r"AsyncLocal<"),
    ("serialization: polymorphism and contexts", r"Json(DerivedType|Polymorphic|SerializerContext)", r"\[JsonDerivedType|\[JsonPolymorphic|:\s*JsonSerializerContext"),
    ("experimental ids", r"Experimental\(", r"\[Experimental\("),
    ("disposal", r"Disposable", r"class\s+\w+[^{;]*\bI(Async)?Disposable\b"),
    ("events and streams", r"(IAsyncEnumerable<|public event |Channel<)", r"public\s+[^=;{(]*IAsyncEnumerable<[^(]*\(|public\s+event\s+|Channel<\w+>"),
    ("null objects and singletons", r"(class (Null|NoOp|Noop|Empty)|static .*(Default|Instance|Empty))", r"class\s+(Null|NoOp|Noop|Empty)\w+|public\s+static\s+[\w<>?]+\s+(Default|Instance|Empty)\s*({|=>|=)"),
]


def main():
    argv = sys.argv[1:]
    course = Course(pop_course_arg(argv))
    keys, prefix, out = [], "", None
    while argv:
        a = argv.pop(0)
        if a == "--source":
            keys.append(argv.pop(0))
        elif a == "--path":
            prefix = argv.pop(0)
        elif a == "--out":
            out = Path(argv.pop(0))
        else:
            sys.exit(__doc__)
    keys = keys or [k for k, s in course.sources.items() if s["kind"] == "git" and s.get("role") == "primary"]
    exclude = re.compile(course.cfg.get("scan_exclude", r"(^|/)(tests?|samples?|benchmarks?|demos?|examples?)/|\.Tests?/|/obj/|/bin/"), re.I)
    md = ["# Inventory scan", "", f"Pin set {course.pins['name']}. Raw matches for building catalog.md; see the tool's help for what each group means.", ""]
    total = 0
    for key in keys:
        d, tag = course.source_dir(key), course.tag_for(key)
        md += [f"## Source `{key}` at `{tag}`", ""]
        for title, prefilter, pattern in SCANS:
            # git grep narrows with a portable POSIX pattern; Python applies the exact pattern.
            cmd = ["git", "-C", str(d), "grep", "-n", "-I", "-E", prefilter, tag, "--", (prefix.rstrip("/") + "/*.cs") if prefix else "*.cs"]
            r = subprocess.run(cmd, capture_output=True)
            stdout = r.stdout.decode("utf-8", errors="replace")
            exact = re.compile(pattern)
            hits = []
            for line in stdout.splitlines():
                parts = line.split(":", 3)
                if len(parts) < 4 or exclude.search(parts[1]):
                    continue
                code = parts[3].strip()
                if code.startswith(("//", "///", "*")) or not exact.search(code):
                    continue
                hits.append((parts[1], int(parts[2]), code[:150]))
            total += len(hits)
            md += [f"### {title} — {len(hits)} matches", ""]
            if title == "experimental ids":
                ids = {}
                for f, n, code in hits:
                    for m in re.findall(r"Experimental\(([^)]+)\)", code):
                        ids.setdefault(m.strip(), []).append(f"{key}/{f}:{n}")
                md += [f"- `{i}` — {len(v)} uses, first at `{v[0]}`" for i, v in sorted(ids.items())] + [""]
                continue
            cap = 400
            md += [f"- `{key}/{f}`, line {n}: `{code.replace('`', chr(39))}`" for f, n, code in hits[:cap]]
            if len(hits) > cap:
                md.append(f"- … {len(hits) - cap} more (narrow with --path)")
            md.append("")
    text = "\n".join(md) + "\n"
    if out:
        out.write_text(text, encoding="utf-8", newline="\n")
        print(f"{total} matches -> {out}")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
