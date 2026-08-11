# Workflow contracts

Each run directory contains:

```text
collection-request.json   immutable dates, market, categories, run_id
candidate-list.json       formal candidates and observation pool
candidate-approval.json   approved/rejected IDs and candidate file hash
terminal-basic.json       flat 45-field records
field-observations.json   field-level evidence and conflicts
validation.json           machine-readable errors and warnings
output/*.xlsx             final delivery workbook
run-state.json            current phase and timestamps
```

Allowed phases: `candidate_discovery`, `awaiting_approval`, `approved`, `collecting`, `validated`, `exported`.

`candidate-approval.json` is tied to the SHA-256 hash of `candidate-list.json`. If the candidate list changes after approval, generate a new approval before deep collection.
