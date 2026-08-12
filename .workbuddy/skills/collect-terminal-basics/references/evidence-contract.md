# Evidence contract

`terminal-basic.json` contains `contract_version`, `run_id`, `generated_at`, and `records`.

`field-observations.json` contains an `observations` list. Each observation includes:

```json
{
  "product_id": "example_phone_cn",
  "field_key": "battery_mah",
  "value": 5000,
  "source_url": "https://official.example/spec",
  "source_type": "official_product_page",
  "retrieved_at": "2026-08-01T10:00:00+08:00",
  "status": "supports",
  "note": "Official China specification page"
}
```

Allowed source types: `official_product_page`, `official_store`, `official_launch`, `trusted_secondary`, `human_input`.

Allowed statuses: `supports`, `conflicts`, `superseded`, `unverified`.

The current record is a resolved view; observations are append-only evidence history.

Only a `supports` observation whose value matches the resolved field value satisfies the field-evidence check. `conflicts`, `superseded`, and `unverified` observations remain in history but do not satisfy the current-value evidence gate. Validation binds all input artifacts with SHA-256 hashes.

An empty resolved value or empty observation never establishes official evidence. For `confirmed` records, populated high-risk fields without matching `supports` evidence are blocking errors; for draft records they remain visible warnings.

Basic validation revalidates the approval contract instead of trusting the file: approved and rejected IDs must exactly partition the formal candidate pool, approval must be non-empty and named, `approved_at` must be an ISO timestamp, and `approval_id` must match the canonical approval fields.

For brands present in `assets/official-domains-cn.json`, an official observation must also match a registered host and source role. This blocks lookalike domains while preserving a human-verification path for brands not yet registered. Domain identity never replaces field-level claim matching.
