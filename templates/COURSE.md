# {{TITLE}} — course facts

Created {{DATE}} with course kit {{KIT_VERSION}}. The kit's `TUTOR.md` holds the rules shared by all courses; this
file holds what is specific to this one. Where they disagree, this file wins.

## Learner profile

- Senior .NET engineer / architect. Comfortable with: C#, async/await, `IAsyncEnumerable`, dependency injection,
  middleware pipelines (ASP.NET Core), hosting, OpenTelemetry concepts.
- New to: (filled in Phase 0: the technology, and the layers it builds on that the learner has not used).
- Being senior means: skip what C# is. It does NOT mean skip the reasoning. Explain design decisions, runtime
  behaviour and trade-offs fully.

## Scope

- Technology: (name, and the one-sentence goal of the course)
- Language: C#
- In scope: (packages, features, providers or services the learner uses)
- Out of scope: (what is listed only by name, and why)
- Credentials and services: none are used. Runs use stubs and no network.

## Sources (keys as in course.json)

| Key | What | Role |
|---|---|---|
| (key) | (repository or docs mirror) | ground truth for … / intent and concepts |

How each docs mirror is refreshed (the exact command), and its last mirror date:

- (key): `python <kit>/tools/fetch_learn_docs.py --base … --out … --keep-zone … --resume`

## Course-specific rules

- (anything this course does differently from TUTOR.md; a step the learner has allowed to run elsewhere; a
  comparison technology the learner asked for)

## Catalog notes

- Scanned for: (what `scan_inventory.py` and the reading covered, at which pins)
- Categories used beyond the kit's defaults: (none)
