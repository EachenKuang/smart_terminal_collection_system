# Candidate contract

Each candidate uses:

- `candidate_id`: stable lowercase ID.
- `brand`, `product_name_cn`, `category`, `form_factor`.
- `announce_date_cn`, `first_sale_date_cn`: ISO date or null.
- `event_type`: `announce`, `first_sale`, `both`, or `unknown`.
- `inclusion_status`: `formal` or `observation`.
- `confidence`: `high`, `medium`, or `low`.
- `basic_priority`: `P0`, `P1`, or `P2`.
- `official_url`, optional `supplement_url`.
- `evidence_summary`, `notes`, and `last_verified_at`.

Formal inclusion rule:

```text
(announce_date_cn in window OR first_sale_date_cn in window)
AND official_url is China official evidence
```

If a date cannot be confirmed, keep it `null`; do not infer a precise day from a month-level statement.

For all brands present in the packaged China official-domain registry, `official_url` is checked against the brand host and allowed source roles. A registered host confirms source identity, but the referenced page must still state the relevant China event. Other brands remain eligible only with explicit human verification until the registry is extended.
