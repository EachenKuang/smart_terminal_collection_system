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
