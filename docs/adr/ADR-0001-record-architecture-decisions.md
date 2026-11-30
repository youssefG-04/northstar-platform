# ADR-0001: Record architecture decisions

- **Status:** Accepted (Gate 4 proposal)
- **Date:** 2026-11-29

## Context

The brief requires that every important architectural decision be documented. The legacy project left its decisions implicit; see the Gate 1 finding TD-23.

## Decision

We use lightweight ADRs in this folder, one file per decision, numbered `ADR-NNNN-title.md`.

Every ADR has these sections:

- Status (Proposed / Accepted / Superseded by ADR-x)
- Context
- Decision
- Alternatives considered
- Consequences
- Revisit triggers

Accepted ADRs are never edited in substance. A change is made by a new ADR that supersedes the old one. Pull requests that contradict an Accepted ADR must reference a new ADR.

## Consequences

Decisions are reviewable, and new engineers can learn why the system looks as it does. The cost is a small writing overhead.
