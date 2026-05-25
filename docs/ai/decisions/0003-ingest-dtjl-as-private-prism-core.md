# Decision 0003: Ingest DTJL as Private PRISM Core

Date: 2026-05-25

## Decision

`PRISM_DTJL is PRISM Core, private-first, demo-summary-only, and not AYA implementation.`

## Context

The Design Thinking for a Joyful Life / Catalyst Blueprint scaffold was imported from `design-thinking-for-a-joyful-life_CANONICAL_v0_1.zip` as a reactivated long-term PRISM/CANONICAL program.

The project may later produce curated student-safe or demo-safe artifacts, but this import pass is only canonical placement, routing, privacy gating, and QA.

## Consequences

- Full source scaffold lives under `programs/design-thinking-for-a-joyful-life/`.
- Base44 may show a polished high-level overview in demo mode.
- Demo mode must not receive source internals, evidence maps, diagnostic pattern internals, intervention library internals, owner notes, or connector/write controls.
- AYA/CTS implementation requires a later explicit curation/export decision.
