# ADR 0009: Harden and ship the current shape before any rewrite

**Date:** 2026-12-04
**Status:** Proposed. This is a proxy answer. The owner has not decided.

## Context

An audit on 2026-12-04 recommended rewriting the core: one tool loop in place of the orchestrator graph and four specialists, one SQLite store, and Tom Bombadil moved to its own repo. The owner asked for a rewrite plan and has not yet chosen a scope. The next release must be in production and usable as portfolio evidence soon.

## Decision

The next release keeps the current shape: the orchestrator, the specialists and Tom Bombadil stay. Work goes into security defects, the deploy path, live evidence and the production runbook. A rewrite is decided after that release, using its live eval as the "before" number.

## Alternatives considered

- **Rewrite first.** Rejected for now. It delays the live URL and live numbers, and leaves nothing to compare the new core against.
- **Rewrite and split Tom Bombadil in the same release.** Rejected for now, for the same reason.

## Consequences

- Some fixes in this release touch code that a rewrite would delete.
- ADR 0006 (Anthropic and LangGraph are canonical) stays in force.
- The `anthropic<1` and `numpy<2` bounds stay for this release.
- If the owner chooses the rewrite, this record is superseded and the tickets that depend on it are closed or rewritten.
