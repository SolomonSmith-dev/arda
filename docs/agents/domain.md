# Domain Docs

How the engineering skills use this repo's domain documentation when they explore the code.

## Before exploring, read these

- `GLOSSARY.md` at the repo root: the domain terms.
- `docs/decisions/`: the architecture decision records. Read the ones that touch your area. A record marked `Superseded` no longer binds.

`CONTEXT.md` at the root is a task routing map, not a glossary.

If a file does not exist, proceed silently.

## File structure

Single context:

```
/
├── GLOSSARY.md
├── CONTEXT.md          task routing map
├── docs/decisions/     ADRs, numbered NNNN-short-slug.md
├── agents/
├── api/
└── core/
```

ADRs live in `docs/decisions/`, not `docs/adr/` (see ADR 0001). Keep the existing numbering.

## Use the glossary's vocabulary

When your output names a domain concept (an issue title, a refactor proposal, a test name), use the term as `GLOSSARY.md` defines it. Do not use the words it lists under `_Avoid_`.

If the concept you need is not there, either you are inventing language the project does not use, or there is a real gap. Note the gap for `/domain-modeling`.

## Flag ADR conflicts

If your output contradicts an ADR, say so. Do not silently override it:

> _Contradicts ADR 0006 (Anthropic and LangGraph are canonical), but worth reopening because..._
