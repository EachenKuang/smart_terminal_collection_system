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
4. Validate the candidate file with the discovery Skill script. Approval runs this validation again and rejects mismatched `run_id` or dates.
5. Present the formal pool and observation pool. Stop and ask the user to approve, remove, merge, or add candidates.

Do not start 45-field collection before `candidate-approval.json` exists.

## Stage 2: approved collection and delivery

1. Record approval with `scripts/workflow.py approve`; use only approved IDs.
2. Invoke `$collect-terminal-basics`. Require `terminal-basic.json`, `field-observations.json`, and `validation.json`.
3. Resolve validation errors. Draft records may retain explicit `REQUIRED_UNDISCLOSED` warnings; confirmed records may not leave required fields blank.
4. Invoke `$export-terminal-basic-excel` with the current `validation.json`. It must produce the six-sheet workbook and `export-manifest.json`.
5. Report counts: formal candidates, approved candidates, exported records, validation errors/warnings, and unresolved observation-pool items.

## Stage 3: optional quarterly highlight voting

Only start this stage when the user explicitly asks for quarterly highlights or voting and Stage 2 artifacts already exist.

1. Initialize the voting directory with `scripts/workflow.py start-voting`. This refuses stale inputs, invalid validation, changed Excel files, or a non-exported workflow state.
2. Invoke `$quarterly-highlight-voting` using the approved Basic records, field evidence, Q1/Q2 calibration material, and any supplied industry or financial context.
3. Default to one round. Use three rounds only for stability testing; the third round must be blind to earlier role scores.
4. Validate every `voting-result.json`. For three rounds, build `consolidated-ranking.json` with 30%/30%/40% weights.
5. Run `scripts/workflow.py prepare-voting-approval`, then `await-voting-approval`, and stop. Do not hand-build or broadly rewrite the approval JSON.
6. Record each decision with `set-voting-decision`, including a non-empty reason. Close the form with `finalize-voting-approval --reviewer <name>`, then run `complete`. Do not convert the system recommendation into a final quarterly conclusion implicitly.

## Non-negotiable rules

- A formal candidate needs a China announcement date or first-sale date inside the requested window and China official evidence.
- Discovery sources may be broad; confirmation and deep collection prioritize official product pages, China official stores, and official launch materials.
- Keep missing or undisclosed values blank. Do not invent values or write placeholders such as `unknown` or `N/A`.
- One record represents one main product model. Merge color/storage variants unless they have independent hardware, model identity, or China launch events.
- Keep JSON and evidence artifacts as the source of truth; Excel is the delivery and review view.
- Do not edit approved or validated artifacts in place. Re-run approval, validation, and export after an input changes; hashes bind each downstream artifact to its inputs.
- Product parameters are only part of voting context. Keep industry reports, financial context, role opinions, and official product facts in separate fields.

Read [workflow-contracts.md](references/workflow-contracts.md) when creating or repairing run files.

When the next step is unclear, run `scripts/workflow.py status --run-dir <path> --human`. Treat `INVALID_*`, `RUN_ID_MISMATCH`, and `STALE_*` as hard stops; regenerate from the earliest affected phase. The status command is read-only and must not repair artifacts in place. For automation, add `--strict` so a blocked run exits with status 1.
