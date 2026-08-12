---
name: discover-terminal-candidates
description: Use when discovering, deduplicating, classifying, or validating candidate smart-terminal products for a China date window before deep data collection. Produces a formal candidate pool and a separate observation pool with dated source evidence.
---

# Discover Terminal Candidates

Work from `collection-request.json` and output `candidate-list.json`. This Skill finds candidates; it does not collect all 45 Basic fields.

## Discovery procedure

1. Build search combinations from each category, likely brand, month/date window, China launch, announcement, first sale, and official store terms.
2. Use WorkBuddy search/browser capability to gather broad leads from official sites, RSS, media, industry lists, and human-provided clues.
3. Return to China official pages to confirm product identity and event dates. For registered brands, use the curated host rules in [official-domain-policy.md](references/official-domain-policy.md).
4. Deduplicate at the main-product-model grain. Merge colors and memory/storage variants.
5. Put a product in `candidates` only when `announce_date_cn` or `first_sale_date_cn` is inside the inclusive window and `official_url` provides China official evidence.
6. Put preorder-only, rumor, overseas-only, date-uncertain, and no-official-evidence items in `observation_pool`.
7. Validate with `scripts/validate_candidates.py` and present both pools for human approval.

## Required candidate fields

Use the schema in [candidate-contract.md](references/candidate-contract.md) and the JSON asset in `assets/candidate-list.template.json`.

Evidence summaries must state which date triggered inclusion. Do not promote a product based only on a media article or a bare brand homepage.
