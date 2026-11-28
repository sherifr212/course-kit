# {{TITLE}} — coverage catalog

> Created {{DATE}}. Pins: (pin set name and each source's tag and commit).
> This file is the inventory of the builders, decorator families, design patterns and options objects that **this
> technology's source actually contains**. It is discovered from the source (TUTOR.md §9.1), never copied from
> another course. Every item is taught by the lesson whose material contains it.

## How to use this file

A lesson **covers** an item when it explains it in prose, shows it in code, draws the diagrams its kind needs
(TUTOR.md §9.5), and marks it with `<!-- cat: ID -->`. `coverage_check.py` checks the markers and the diagram count.

**Heading format (machine-read, do not change).** `### ID · Title — lesson L04, L12` or
`#### B01.G2 · Title — lesson L04`. The first lesson id is the owner. An item without "— lesson …" is unassigned and
`coverage_check.py --summary` reports it.

**Ids.** `A` design philosophy · `B` builders (`Bnn.Gm` usage groups) · `C` decorator families · `D` classic design
patterns · `E` ecosystem patterns · `F` dependency-package patterns · `O` options and parameter objects ·
`S` samples · `X` cross-cutting misuse. Number items in the order they are found; never reuse or renumber an id.

**Anchors.** Citation paths plus the type or member name. Line ranges are found by the owning lesson.
Items marked *(verify)* rest on a reading not yet confirmed in source.

**Completeness.** Scanned on (date) at (pins) with `scan_inventory.py` for: (list). Read by hand: (areas).
A lesson that finds something missing adds it with a dated note.

---

## Part A: Design philosophy

## Part B: Builders

## Part C: Decorator families

## Part D: Classic design patterns

## Part E: Ecosystem patterns

## Part F: Dependency-package patterns

## Part O: Options and parameter objects

## Part S: Samples (one item per coverage unit; anchors name the sample's folder)

## Part X: Cross-cutting misuse
