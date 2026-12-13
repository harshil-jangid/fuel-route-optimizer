# Documentation

The single source of truth for the fuel route optimizer: requirements, design, plan and decisions. Code follows these documents; when a decision changes, the document changes in the same pull request.

## Read in this order

| # | Document | What it answers |
| --- | --- | --- |
| 01 | [Requirements and assumptions](01-requirements.md) | What Spotter asked for, what the brief leaves open, and what this project assumes |
| 02 | [Fuel price data](02-data.md) | What the CSV holds, how it is cleaned, how stations without coordinates are placed |
| 03 | [Product requirements](03-prd.md) | Scope, functional and non-functional requirements, acceptance criteria |
| 04 | [High-level design](04-hld.md) | Architecture, request flow, components, caching, latency, failures |
| 05 | [Low-level design](05-lld.md) | Layout, types, protocols, strategies, data model, import, errors, settings |
| 06 | [Fuel strategies](06-algorithms.md) | How each strategy picks stops, why the default is optimal, edge cases |
| 07 | [API](07-api.md) | Endpoints, parameters, example, errors; contract in [openapi.yaml](openapi.yaml) |
| 08 | [Engineering](08-engineering.md) | Coding standards, test plan, Git workflow, CI |
| 09 | [Delivery plan](09-delivery-plan.md) | Phases and branches, status, Loom script, submission checklist |
| 10 | [Decision log](10-decisions.md) | Why each major choice was made and what was rejected |

## Status at a glance

- **Deadline**: 10 PM IST Monday, Dec 14, 2026 (cutoff about 2:25 AM IST Tuesday, Dec 15)
- **Current phase**: see the status column in [09-delivery-plan.md](09-delivery-plan.md)

## Sharing

`make docs-zip` writes `dist/fuel-route-optimizer-docs.zip` with this folder, for sharing outside GitHub. `dist/` is not committed.
