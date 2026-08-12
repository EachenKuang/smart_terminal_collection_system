---
name: collect-terminal-basics
description: Use after candidate approval to collect, reconcile, and validate evidence-backed 45-field Basic records for smartphones, tablets, watches, AI glasses, and earbuds. Applies category-specific R/O/C/N rules and preserves field-level source observations.
---

# Collect Terminal Basics

Require `candidate-approval.json`. Collect only approved candidate IDs; do not silently add newly discovered products.

## Collection procedure

1. Read the approved candidate and the standard field definitions in `assets/cn_terminal_basic_template.xlsx`.
2. Visit sources in this order: official product/spec page, China official store, official launch material, trusted secondary source. Validate registered brands against [official-domain-policy.md](references/official-domain-policy.md).
3. Fill every one of the 45 field keys. Use null or an empty string when a value is unavailable; never fabricate or use placeholder words. Treat `missing_fields` as a derived comma-separated list: include blank applicable fields, exclude itself and every `N` field.
4. For each material field value, append an observation with URL, source type, retrieval time, value, and status.
5. When sources conflict, preserve both observations, choose the highest-priority applicable source for the current value, and explain the decision in `source_note`.
6. Apply category R/O/C/N rules from the template. N fields stay blank and do not enter `missing_fields`.
7. Write `terminal-basic.json` and `field-observations.json`, then run `scripts/validate_basics.py` with the approval, candidate list, and standard `validation.json` output path.

For `confirmed` records, blank `R` fields are errors. For `draft` and `needs_review` records, keep genuinely undisclosed `R` values blank; validation emits visible `REQUIRED_UNDISCLOSED` warnings instead of encouraging fabrication. Populated `N` fields are errors.

## Output grain

One flat record per main product model. All 45 keys must exist even when the value is blank. See [evidence-contract.md](references/evidence-contract.md).
