# Memory

## Decisions

- 2026-12-15 — Maintain the existing private repository and loopback-only dashboard. Local sessions and group data belong under the operator's control.
- 2026-12-15 — Use only simulated records in documentation and release media. Owner verification of the live account remains separate.

## Stack

Python 3.12, Flask, SQLite, Playwright Chrome, vanilla JavaScript and pytest. A single process serves the dashboard and coordinates the worker on Windows. Optional Sheets support loads lazily.

## Paid later

No paid hosting is needed. The operator supplies any provider credentials and checks quotas before live diagnostics.
