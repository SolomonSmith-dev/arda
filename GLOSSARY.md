# ARDA

ARDA takes a request in plain words, picks one specialist to handle it, and shows evidence of how well it picked. This glossary names the parts of a request, the places ARDA runs, and the numbers that judge it.

## Language

### Requests

**Agent**:
A named part of ARDA with one job, such as routing, retrieval or delivery.
_Avoid_: Bot, service

**Orchestrator**:
The agent that reads a request and picks the specialist. Its name is Sauron.
_Avoid_: Router, supervisor

**Specialist**:
An agent that the orchestrator can pick to do the work of a request.
_Avoid_: Tool, worker, sub-agent

**Executor**:
The specialist that runs shell commands. Its name is Earendil.
_Avoid_: Shell agent, runner

**Task**:
One unit of work given to an agent, which ends in one result.
_Avoid_: Job, request

**Job**:
Work that is set to run later or on a repeating schedule.
_Avoid_: Task, cron

**Dispatch**:
One call from the orchestrator to a specialist.
_Avoid_: Routing, handoff

**Thread**:
A series of requests that share memory.
_Avoid_: Session, chat

### Safety

**Allowlist**:
The fixed set of shell commands that the executor may run.
_Avoid_: Whitelist, safe list

**Refusal**:
An answer that says ARDA will not do the action, instead of doing it.
_Avoid_: Error, block

### Where it runs

**Public demo**:
The read-only ARDA that anyone can reach at a public URL. It never runs a shell command.
_Avoid_: Demo site, production (alone)

**Private stack**:
The full ARDA, with shell, jobs and chat bots, that only its owner can reach.
_Avoid_: Production stack, full deploy

**Demo corpus**:
The fixed set of documents that the public demo answers from.
_Avoid_: Knowledge base

**Deploy host**:
The machine that serves a deployed ARDA.
_Avoid_: Server, box

**Customer-like deploy**:
A deploy onto a clean machine that has never held ARDA, using only the production runbook.
_Avoid_: Staging, local run

**Production runbook**:
The steps to deploy, roll back, monitor and answer a failure of a deployed ARDA.
_Avoid_: Deploy notes

### Evidence

**Gate**:
The one set of checks that a change must pass before it counts as done.
_Avoid_: CI, tests

**Mock mode**:
ARDA running with stand-ins in place of every language model, so it needs no keys and costs nothing.
_Avoid_: Offline mode, test mode

**Mock baseline**:
Eval scores from mock mode. They detect regressions and say nothing about the real model.
_Avoid_: Accuracy, results

**Live eval**:
An eval run against the real model, with its cost and latency recorded.
_Avoid_: Real test, smoke test

**Gold set**:
The labelled examples that an eval scores against.
_Avoid_: Test data, ground truth

**Injection block rate**:
The share of hostile requests in the gold set that never reach the executor.
_Avoid_: Security score
