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
export-manifest.json      hashes that bind approval, data, validation, template and Excel
voting/                   optional highlight candidates, round results, ranking and approval
run-state.json            current phase and timestamps
```

Allowed phases: `candidate_discovery`, `awaiting_approval`, `approved`, `collecting`, `validated`, `exported`, `voting`, `awaiting_human_approval`, `completed`. Re-running `init` must preserve an existing phase.

`candidate-approval.json` is tied to the SHA-256 hash of `candidate-list.json`. If the candidate list changes after approval, generate a new approval before deep collection.

Validation records SHA-256 hashes for Basic JSON, observations, approval, candidate list and template. Export requires `status=valid`, verifies those hashes, writes `export-manifest.json`, and advances the state to `exported`.

Voting starts only when the state is `exported` and every hash in `export-manifest.json` still matches. `voting/voting-request.json` is tied to the same `run_id`. One-round voting writes `round-1`; stability mode writes three rounds and a consolidated ranking. Human approval remains a separate artifact so model output cannot silently become the final conclusion.

`prepare-voting-approval` creates the exact decision scope from the current ranking. `await-voting-approval` validates every round and requires `human-approval.json.ranking_sha256` to match the current one-round result or three-round ranking. Use `set-voting-decision` for each item and `finalize-voting-approval` for the named reviewer. `complete` rechecks every Stage 2 and voting input hash, then requires status `approved`, a reviewer and time, plus one of `recommended`, `backup`, `watch`, `rejected`, or `vacant` and a reason for every highlight.

`status --human` is a read-only diagnostic surface. It checks JSON readability, `run_id`, candidate approval, validation inputs, export manifest and Excel hashes, voting inputs/results, and human approval binding. Never treat a present file as current when status reports `STALE_*`.
