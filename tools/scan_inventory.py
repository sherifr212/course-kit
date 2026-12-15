#!/usr/bin/env python3
"""Scan the pinned sources for the constructs the coverage catalog is built from (C#, plus the other languages of a
polyglot course).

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
and, in every language (TypeScript/JavaScript, Python, Go, Java, C#):
  polyglot: configuration from the environment   process.env, os.environ/getenv, os.Getenv, System.getenv, ...
  polyglot: OpenTelemetry                         OpenTelemetry imports and OTEL_* settings
  polyglot: fluent builder calls                  .addX( / .withX( / .AddX( / .WithX( chains outside C#
  polyglot: HTTP endpoints                        route registrations in Express, FastAPI/Flask, Go routers, Spring
For each course.json "coverage_units" entry on a scanned source it also lists every candidate unit (for example each
sample folder) with its plan (teach, or skip and why), its languages and its composition-root files: the list the
learner chooses from, and the raw material for one S item per taught unit (TUTOR.md §9.9).
A scan is a net, not a verdict: it has false positives and misses patterns that have no naming convention.
Reading the source remains the author's job. Sources with role "samples" are scanned in full (only node_modules,
bin, obj, dist and minified files are excluded); others exclude tests, samples and benchmarks.
"""
import re
import sys
import subprocess
from pathlib import Path

from kit import Course, coverage_plan, pop_course_arg, tree_paths

CS = ["*.cs"]
POLY = ["*.ts", "*.mts", "*.cts", "*.tsx", "*.js", "*.mjs", "*.cjs", "*.jsx", "*.vue", "*.svelte", "*.py", "*.go", "*.java", "*.kt"]
LANG = {".cs": "C#", ".ts": "TypeScript", ".mts": "TypeScript", ".cts": "TypeScript", ".tsx": "TypeScript", ".js": "JavaScript",
        ".mjs": "JavaScript", ".cjs": "JavaScript", ".jsx": "JavaScript", ".vue": "Vue", ".svelte": "Svelte", ".py": "Python",
        ".go": "Go", ".java": "Java", ".kt": "Kotlin", ".sql": "SQL", ".razor": "Razor", ".bicep": "Bicep"}
ROOTS = r"(^|/)(apphost\.\w+|AppHost\.cs|Program\.cs|main\.go|main\.py|app\.py|index\.[jt]s|server\.[jt]s|Application\.java|docker-compose\.ya?ml|Dockerfile|aspire\.config\.json)$"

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
    ("polyglot: configuration from the environment", r"(process\.env|os\.environ|os\.getenv|os\.Getenv|LookupEnv|System\.getenv|GetEnvironmentVariable|import\.meta\.env)",
     r"process\.env|os\.environ|os\.getenv|os\.Getenv|os\.LookupEnv|System\.getenv|GetEnvironmentVariable|import\.meta\.env", POLY + CS),
    ("polyglot: OpenTelemetry", r"([Oo]pen[Tt]elemetry|opentelemetry|OTEL_)", r"([Oo]pen[Tt]elemetry|opentelemetry|OTEL_)", POLY),
    ("polyglot: fluent builder calls", r"\.(add|with|wait|Add|With|Wait)[A-Z]", r"\.(add|with|wait|Add|With|Wait)[A-Z]\w*\(", POLY),
    ("polyglot: HTTP endpoints", r"(@app\.|app\.(get|post|put|delete)\(|router\.|@(Get|Post|Put|Delete|Request)Mapping|HandleFunc|\.(GET|POST)\()",
     r"@app\.(get|post|put|delete|route)\b|\b(app|router)\.(get|post|put|delete|patch|use)\(|@(Get|Post|Put|Delete|Request)Mapping|HandleFunc\(|\.(Get|Post|GET|POST)\(\s*\"", POLY),
]
SCANS = [s if len(s) == 4 else (*s, CS) for s in SCANS]
SAMPLES_EXCLUDE = r"/node_modules/|(^|/)(bin|obj|dist|build|\.venv|__pycache__)/|\.min\.js$|/wwwroot/lib/"


def units_section(course, key, d, ref):
    """Markdown listing every candidate coverage unit of this source with its plan (teach, or skip and why), its
    languages and its composition-root files."""
    paths = tree_paths(d, ref)
    md = []
    for plan in coverage_plan(course):
        if plan["source"] != key:
            continue
        units = sorted(plan["teach"] + list(plan["skip"]))
        md += [f"### Coverage units ({plan['kind']} items) — {len(units)} candidates, {len(plan['teach'])} to teach, "
               f"{len(plan['skip'])} skipped", "",
               "| Unit | Plan | Files | Languages | Composition root and entry files |", "|---|---|---|---|---|"]
        for unit in units:
            u = unit[len(key) + 1:]
            files = [p for p in paths if p.startswith(u + "/") and not re.search(SAMPLES_EXCLUDE, p)]
            langs = {}
            for p in files:
                ext = "." + p.rsplit(".", 1)[-1] if "." in p.rsplit("/", 1)[-1] else ""
                if ext in LANG:
                    langs[LANG[ext]] = langs.get(LANG[ext], 0) + 1
            roots = [p[len(u) + 1:] for p in files if re.search(ROOTS, p)]
            how = f"skip: {plan['skip'][unit]}" if unit in plan["skip"] else "teach"
            md.append(f"| `{unit}` | {how} | {len(files)} | {', '.join(f'{k} {v}' for k, v in sorted(langs.items(), key=lambda kv: -kv[1]))} | "
                      f"{', '.join('`' + r + '`' for r in roots[:8])}{' …' if len(roots) > 8 else ''} |")
        md += [f"- {x}" for x in plan["problems"]]
        md.append("")
    return md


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
    default_exclude = course.cfg.get("scan_exclude", r"(^|/)(tests?|samples?|benchmarks?|demos?|examples?)/|\.Tests?/|/obj/|/bin/")
    md = ["# Inventory scan", "", f"Pin set {course.pins['name']}. Raw matches for building catalog.md; see the tool's help for what each group means.", ""]
    total = 0
    for key in keys:
        d, tag = course.source_dir(key), course.ref_for(key)
        src = course.sources[key]
        exclude = re.compile(src.get("scan_exclude", SAMPLES_EXCLUDE if src.get("role") == "samples" else default_exclude), re.I)
        md += [f"## Source `{key}` at `{tag}`", ""]
        md += units_section(course, key, d, tag)
        for title, prefilter, pattern, globs in SCANS:
            # git grep narrows with a portable POSIX pattern; Python applies the exact pattern.
            specs = [(prefix.rstrip("/") + "/" + g) if prefix else g for g in globs]
            cmd = ["git", "-C", str(d), "grep", "-n", "-I", "-E", prefilter, tag, "--", *specs]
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
