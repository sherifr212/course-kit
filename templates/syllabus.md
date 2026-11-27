# {{TITLE}} — syllabus

Status: draft, not yet approved. (Replace with "Approved <date>" after the Phase 0 approval gate.)

## Delivery order

(one line: the lesson ids in the order they are delivered, e.g. L00 → L01 → … ; upgrade lessons are inserted here)

## Pins

(pin set name, each source with tag and commit, docs mirror dates; the authoritative copy is course.json)

## Modules and lessons

Group lessons under `## Module N · name` headings. Each lesson entry has exactly these fields, because later
lessons and the tools read them instead of reading the lesson:

**L00 · Title** — core | deep | survey
- Objectives: what the learner can explain or do afterwards (this is the record of what they know).
- Prerequisites: lesson ids, or none.
- Primary sources: citation paths of the files the lesson is built on.
- Catalog duties: OWN B01, D02; USE E01 (machine-read: `none` for an empty side; must agree with the
  catalog.md headings, which `coverage_check.py` checks)
