# ADR 0008: The only public surface is the read-only demo

**Date:** 2026-12-04
**Status:** Proposed

## Context

ARDA can run shell commands. A prompt that reaches the executor can run a command. A hiring manager or a customer still needs a URL that works without cloning the repo. The mock baseline shows that routing alone does not stop injected requests.

## Decision

The public demo is the only ARDA that is reachable from the internet. It runs in demo mode: an allowlist of routes, shell refused at the router, inside the executor and in the worker, per-address and daily token budgets, and a fixed demo corpus. It is reached through an outbound tunnel, with no inbound port open. The private stack, with shell, jobs and chat bots, is never published.

## Alternatives considered

- **Publish the full API behind its API key.** Rejected. One leaked or weak key would expose a shell.
- **Publish nothing and show a video.** Rejected. A reader cannot test the claim.

## Consequences

- The public demo does not show multi-turn memory, jobs or chat bots. Those need other evidence in the README.
- A new route is closed in public until someone adds it to the demo allowlist on purpose.
- Health and metrics checks for the public demo must work through the same allowlist.

## Sources

Issue #114 ("read-only public demo URL"), `docs/deploy-demo.md`, `api/demo.py`.
