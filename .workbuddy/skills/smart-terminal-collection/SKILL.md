---
name: smart-terminal-collection
description: Use when a user wants to collect smart-terminal products for a date range, from request setup and candidate confirmation through evidence-backed Basic data collection and standard Excel delivery. Orchestrates the required human approval gate and calls the focused discovery, collection, and export skills.
---

# Smart Terminal Collection

Run the workflow as two explicit stages. Never pass the candidate approval gate implicitly.

## Stage 1: request and candidate discovery

1. Confirm or infer `start_date`, `end_date`, market, and categories. Dates are inclusive; default market is `CN`; default categories are smartphone, tablet, watch, glasses, and earbuds.
2. Initialize a run with `scripts/workflow.py init`.
3. Invoke `$discover-terminal-candidates` and write `candidate-list.json` inside the run directory.
4. Validate the candidate file with the discovery Skill script.
5. Present the formal pool and observation pool. Stop and ask the user to approve, remove, merge, or add candidates.

Do not start 45-field collection before `candidate-approval.json` exists.

## Stage 2: approved collection and delivery

1. Record approval with `scripts/workflow.py approve`; use only approved IDs.
2. Invoke `$collect-terminal-basics`. Require `terminal-basic.json`, `field-observations.json`, and `validation.json`.
3. Resolve validation errors. Warnings may remain only when they are explicit and visible to the user.
4. Invoke `$export-terminal-basic-excel` and produce the six-sheet workbook.
5. Report counts: formal candidates, approved candidates, exported records, validation errors/warnings, and unresolved observation-pool items.

## Non-negotiable rules

- A formal candidate needs a China announcement date or first-sale date inside the requested window and China official evidence.
- Discovery sources may be broad; confirmation and deep collection prioritize official product pages, China official stores, and official launch materials.
- Keep missing or undisclosed values blank. Do not invent values or write placeholders such as `unknown` or `N/A`.
- One record represents one main product model. Merge color/storage variants unless they have independent hardware, model identity, or China launch events.
- Keep JSON and evidence artifacts as the source of truth; Excel is the delivery and review view.

Read [workflow-contracts.md](references/workflow-contracts.md) when creating or repairing run files.
