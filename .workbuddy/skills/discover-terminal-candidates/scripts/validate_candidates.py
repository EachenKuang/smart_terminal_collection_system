#!/usr/bin/env python3
"""Validate candidate-list.json against the requested inclusive date window."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from official_domains import load_registry, official_url_match


ALLOWED_CATEGORIES = {"smartphone", "tablet", "watch", "glasses", "earbuds"}
ALLOWED_EVENT_TYPES = {"announce", "first_sale", "both", "unknown"}
ALLOWED_CONFIDENCE = {"high", "medium", "low"}
ALLOWED_PRIORITY = {"P0", "P1", "P2"}
REQUIRED_FIELDS = {
    "candidate_id",
    "brand",
    "product_name_cn",
    "category",
    "form_factor",
    "announce_date_cn",
    "first_sale_date_cn",
    "event_type",
    "inclusion_status",
    "confidence",
    "basic_priority",
    "official_url",
    "supplement_url",
    "evidence_summary",
    "notes",
    "last_verified_at",
}


def load(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def valid_url(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def parse_optional_date(value: Any, label: str, errors: list[str]) -> Optional[date]:
    if value in {None, ""}:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        errors.append(f"{label}: invalid ISO date {value!r}")
        return None


def in_window(value: Optional[date], start: date, end: date) -> bool:
    return value is not None and start <= value <= end


def validate_item(
    item: dict[str, Any],
    expected_status: str,
    start: date,
    end: date,
    official_domains: dict[str, Any],
    seen: set[str],
    errors: list[str],
    warnings: list[str],
) -> None:
    candidate_id = item.get("candidate_id", "<missing>")
    prefix = f"candidate {candidate_id}"
    missing_keys = sorted(REQUIRED_FIELDS - set(item))
    if missing_keys:
        errors.append(f"{prefix}: missing keys {', '.join(missing_keys)}")
    if candidate_id in seen:
        errors.append(f"{prefix}: duplicate candidate_id")
    seen.add(candidate_id)

    if item.get("category") not in ALLOWED_CATEGORIES:
        errors.append(f"{prefix}: unsupported category {item.get('category')!r}")
    if item.get("event_type") not in ALLOWED_EVENT_TYPES:
        errors.append(f"{prefix}: invalid event_type")
    if item.get("confidence") not in ALLOWED_CONFIDENCE:
        errors.append(f"{prefix}: invalid confidence")
    if item.get("basic_priority") not in ALLOWED_PRIORITY:
        errors.append(f"{prefix}: invalid basic_priority")
    if item.get("inclusion_status") != expected_status:
        errors.append(f"{prefix}: inclusion_status must be {expected_status!r}")

    announce = parse_optional_date(item.get("announce_date_cn"), f"{prefix}.announce_date_cn", errors)
    first_sale = parse_optional_date(item.get("first_sale_date_cn"), f"{prefix}.first_sale_date_cn", errors)
    triggered = in_window(announce, start, end) or in_window(first_sale, start, end)

    if expected_status == "formal":
        if not triggered:
            errors.append(f"{prefix}: neither China announcement nor first-sale date is inside the window")
        if not valid_url(item.get("official_url")):
            errors.append(f"{prefix}: formal candidate requires a valid official_url")
        else:
            domain_match = official_url_match(
                official_domains,
                item.get("brand"),
                item.get("official_url"),
                {"product", "store", "launch"},
            )
            if domain_match is False:
                errors.append(f"{prefix}: official_url is not registered for brand {item.get('brand')!r}")
            elif domain_match is None:
                warnings.append(f"{prefix}: brand is not in the official-domain registry; human verification required")
        if not str(item.get("evidence_summary") or "").strip():
            errors.append(f"{prefix}: evidence_summary must explain the inclusion trigger")
    else:
        if triggered and valid_url(item.get("official_url")):
            warnings.append(f"{prefix}: observation item appears to satisfy the formal rule; review classification")

    parse_optional_date(item.get("last_verified_at"), f"{prefix}.last_verified_at", errors)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate_list", type=Path)
    parser.add_argument("--request", type=Path, help="Optional collection-request.json; dates otherwise come from candidate list")
    parser.add_argument(
        "--official-domains",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "assets" / "official-domains-cn.json",
        help="Curated China official-domain registry",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON result")
    args = parser.parse_args()

    payload = load(args.candidate_list)
    request = load(args.request) if args.request else payload
    official_domains = load_registry(args.official_domains)
    errors: list[str] = []
    warnings: list[str] = []
    try:
        start = date.fromisoformat(request["start_date"])
        end = date.fromisoformat(request["end_date"])
    except (KeyError, ValueError) as exc:
        raise SystemExit(f"Invalid or missing request dates: {exc}") from exc
    if end < start:
        errors.append("end_date is before start_date")
    if args.request and payload.get("run_id") != request.get("run_id"):
        errors.append("candidate-list.json run_id does not match collection-request.json")
    for key in ["start_date", "end_date"]:
        if args.request and payload.get(key) != request.get(key):
            errors.append(f"candidate-list.json {key} does not match collection-request.json")

    seen: set[str] = set()
    for item in payload.get("candidates", []):
        validate_item(item, "formal", start, end, official_domains, seen, errors, warnings)
    for item in payload.get("observation_pool", []):
        validate_item(item, "observation", start, end, official_domains, seen, errors, warnings)

    if not payload.get("candidates"):
        warnings.append("formal candidate pool is empty")
    result = {
        "status": "valid" if not errors else "invalid",
        "formal_count": len(payload.get("candidates", [])),
        "observation_count": len(payload.get("observation_pool", [])),
        "official_domains_verified_at": official_domains.get("verified_at"),
        "errors": errors,
        "warnings": warnings,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"CANDIDATES_{result['status'].upper()} formal={result['formal_count']} observation={result['observation_count']} errors={len(errors)} warnings={len(warnings)}")
        for issue in errors:
            print(f"ERROR: {issue}")
        for issue in warnings:
            print(f"WARN: {issue}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
