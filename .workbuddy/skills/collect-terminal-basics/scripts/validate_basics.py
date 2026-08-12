#!/usr/bin/env python3
"""Validate 45-field Basic records, approval scope, and field evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

from official_domains import load_registry, official_url_match


NS = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
OFFICIAL_SOURCE_TYPES = {"official_product_page", "official_store", "official_launch"}
OFFICIAL_SOURCE_ROLES = {
    "official_product_page": {"product"},
    "official_store": {"store"},
    "official_launch": {"launch"},
}
ALLOWED_SOURCE_TYPES = OFFICIAL_SOURCE_TYPES | {"trusted_secondary", "human_input"}
ALLOWED_OBSERVATION_STATUSES = {"supports", "conflicts", "superseded", "unverified"}
HIGH_RISK_EVIDENCE_FIELDS = {
    "announce_date",
    "launch_date",
    "starting_price_cny",
    "weight_g",
    "display_size_inch",
    "chipset",
    "battery_mah",
    "wired_charging_w",
    "wireless_charging_w",
    "main_camera_mp",
    "ai_features",
}
ENUMS = {
    "category": {"smartphone", "tablet", "watch", "glasses", "earbuds"},
    "form_factor": {"bar", "foldable", "flip", "watch", "glasses", "earbuds", "tablet"},
    "product_status": {"announced", "released", "discontinued"},
    "sales_status": {"pre_order", "on_sale", "sold_out", "discontinued"},
    "data_status": {"confirmed", "draft", "needs_review", "archived"},
}


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_hash(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def col_number(reference: str) -> int:
    letters = re.match(r"[A-Z]+", reference)
    if not letters:
        return 0
    value = 0
    for char in letters.group(0):
        value = value * 26 + ord(char) - 64
    return value


def worksheet_rows(archive: zipfile.ZipFile, name: str) -> list[dict[int, str]]:
    root = ET.fromstring(archive.read(name))
    result: list[dict[int, str]] = []
    for row in root.findall(".//x:row", NS):
        values: dict[int, str] = {}
        for cell in row.findall("x:c", NS):
            value = cell.find("x:v", NS)
            values[col_number(cell.attrib.get("r", ""))] = value.text if value is not None and value.text else ""
        result.append(values)
    return result


def read_contract(template: Path) -> tuple[list[dict[str, str]], dict[str, dict[str, str]]]:
    with zipfile.ZipFile(template) as archive:
        dictionary_rows = worksheet_rows(archive, "xl/worksheets/sheet3.xml")
        rule_rows = worksheet_rows(archive, "xl/worksheets/sheet6.xml")

    fields: list[dict[str, str]] = []
    for row in dictionary_rows:
        if row.get(1, "").isdigit() and row.get(2):
            fields.append(
                {
                    "key": row.get(2, ""),
                    "column": row.get(3, ""),
                    "type": row.get(5, "TEXT"),
                }
            )
    categories = ["smartphone", "tablet", "watch", "glasses", "earbuds"]
    rules: dict[str, dict[str, str]] = {category: {} for category in categories}
    for row in rule_rows:
        if not row.get(1, "").isdigit() or not row.get(2):
            continue
        key = row[2]
        for offset, category in enumerate(categories, start=5):
            raw = row.get(offset, "")
            rules[category][key] = raw[:1] if raw[:1] in {"R", "O", "C", "N"} else "O"
    if len(fields) != 45:
        raise SystemExit(f"Template contract must contain 45 fields, found {len(fields)}")
    return fields, rules


def enum_key(value: Any) -> str:
    return str(value or "").split("（", 1)[0].strip()


def is_blank(value: Any) -> bool:
    return value is None or value == ""


def valid_url(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def value_type_ok(value: Any, data_type: str) -> bool:
    if is_blank(value):
        return True
    if data_type == "INTEGER":
        return isinstance(value, int) and not isinstance(value, bool)
    if data_type == "REAL":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if data_type == "BOOLEAN":
        return value in {0, 1, False, True}
    if data_type == "DATE":
        try:
            date.fromisoformat(str(value))
            return True
        except ValueError:
            return False
    if data_type == "URL":
        return valid_url(value)
    return isinstance(value, str)


def validate_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def evidence_value_matches(record_value: Any, observation_value: Any) -> bool:
    if isinstance(record_value, bool) or isinstance(observation_value, bool):
        return record_value == observation_value
    if isinstance(record_value, (int, float)) and isinstance(observation_value, (int, float)):
        return abs(float(record_value) - float(observation_value)) < 1e-9
    return str(record_value).strip() == str(observation_value).strip()


def parse_missing_fields(value: Any) -> set[str]:
    if value is None or value == "":
        return set()
    if isinstance(value, list):
        return {str(item).strip() for item in value if str(item).strip()}
    return {item.strip() for item in str(value).split(",") if item.strip()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("basic", type=Path, help="terminal-basic.json")
    parser.add_argument("observations", type=Path, help="field-observations.json")
    parser.add_argument("--approval", type=Path, required=True, help="candidate-approval.json")
    parser.add_argument("--candidate-list", type=Path, required=True, help="candidate-list.json for approval-hash verification")
    parser.add_argument(
        "--template",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "assets" / "cn_terminal_basic_template.xlsx",
    )
    parser.add_argument(
        "--official-domains",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "assets" / "official-domains-cn.json",
        help="Curated China official-domain registry",
    )
    parser.add_argument("--output", type=Path, help="Write validation.json")
    args = parser.parse_args()

    run_dir = args.basic.resolve().parent
    state_path = run_dir / "run-state.json"
    if state_path.is_file() and (args.output is None or args.output.resolve() != run_dir / "validation.json"):
        raise SystemExit("Managed runs must write validation to <run-dir>/validation.json")

    basic = load_json(args.basic)
    observations_payload = load_json(args.observations)
    approval = load_json(args.approval)
    candidate_list = load_json(args.candidate_list)
    official_domains = load_registry(args.official_domains)
    fields, rules = read_contract(args.template)
    field_map = {field["key"]: field for field in fields}
    field_keys = set(field_map)
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    run_id = basic.get("run_id")
    if not run_id:
        errors.append({"code": "MISSING_RUN_ID", "message": "terminal-basic.json requires run_id"})
    run_artifacts = {
        "field-observations.json": observations_payload,
        "candidate-approval.json": approval,
    }
    run_artifacts["candidate-list.json"] = candidate_list
    for name, payload in run_artifacts.items():
        if payload.get("run_id") != run_id:
            errors.append({"code": "RUN_ID_MISMATCH", "message": f"{name} run_id does not match terminal-basic.json"})

    actual_hash = file_hash(args.candidate_list)
    if actual_hash != approval.get("candidate_list_sha256"):
        errors.append({"code": "STALE_APPROVAL", "message": "candidate-list.json changed after approval"})

    approved = set(approval.get("approved_candidate_ids", []))
    rejected = set(approval.get("rejected_candidate_ids", []))
    formal_ids = {
        item.get("candidate_id")
        for item in candidate_list.get("candidates", [])
        if item.get("candidate_id") and item.get("inclusion_status", "formal") in {"formal", "included"}
    }
    if not approved:
        errors.append({"code": "EMPTY_APPROVAL", "message": "candidate approval must include at least one formal candidate"})
    if approved & rejected or approved | rejected != formal_ids:
        errors.append(
            {
                "code": "INVALID_APPROVAL_SCOPE",
                "message": "approved and rejected IDs must exactly partition the candidate-list formal pool",
            }
        )
    reviewer = str(approval.get("reviewer") or "").strip()
    if not reviewer:
        errors.append({"code": "MISSING_REVIEWER", "message": "candidate approval requires a named reviewer"})
    if not validate_timestamp(approval.get("approved_at")):
        errors.append({"code": "INVALID_APPROVED_AT", "message": "candidate approval approved_at must be an ISO timestamp"})
    approval_core = {
        "run_id": approval.get("run_id"),
        "candidate_list_sha256": approval.get("candidate_list_sha256"),
        "approved_candidate_ids": sorted(approved),
        "rejected_candidate_ids": sorted(rejected),
        "reviewer": reviewer,
    }
    expected_approval_id = f"approval_{canonical_hash(approval_core)[:12]}"
    if approval.get("approval_id") != expected_approval_id:
        errors.append({"code": "INVALID_APPROVAL_ID", "message": "candidate approval ID does not match its signed fields"})
    records = basic.get("records", [])
    if not isinstance(records, list):
        raise SystemExit("terminal-basic.json records must be a list")
    records_by_id = {record.get("product_id"): record for record in records if record.get("product_id")}

    product_ids: set[str] = set()
    for index, record in enumerate(records, start=1):
        product_id = record.get("product_id") or f"row_{index}"
        if product_id in product_ids:
            errors.append({"code": "DUPLICATE_PRODUCT", "message": f"Duplicate product_id: {product_id}"})
        product_ids.add(product_id)
        if product_id not in approved:
            errors.append({"code": "NOT_APPROVED", "message": f"{product_id} is not in approved_candidate_ids"})

        missing_keys = sorted(field_keys - set(record))
        extra_keys = sorted(set(record) - field_keys)
        if missing_keys:
            errors.append({"code": "MISSING_KEYS", "message": f"{product_id}: missing field keys {', '.join(missing_keys)}"})
        if extra_keys:
            warnings.append({"code": "EXTRA_KEYS", "message": f"{product_id}: ignored extra keys {', '.join(extra_keys)}"})

        category = enum_key(record.get("category"))
        data_status = enum_key(record.get("data_status"))
        if category not in rules:
            errors.append({"code": "INVALID_CATEGORY", "message": f"{product_id}: invalid category {record.get('category')!r}"})
            category_rules: dict[str, str] = {}
        else:
            category_rules = rules[category]

        for key, field in field_map.items():
            value = record.get(key)
            if not value_type_ok(value, field["type"]):
                errors.append({"code": "INVALID_TYPE", "message": f"{product_id}.{key}: expected {field['type']}, got {value!r}"})
            rule = category_rules.get(key)
            if rule == "R" and is_blank(value):
                issue = {"code": "REQUIRED_BLANK", "message": f"{product_id}.{key}: required by {category} rule"}
                if data_status in {"draft", "needs_review"}:
                    issue["code"] = "REQUIRED_UNDISCLOSED"
                    warnings.append(issue)
                else:
                    errors.append(issue)
            if rule == "N" and not is_blank(value):
                errors.append({"code": "NOT_APPLICABLE_VALUE", "message": f"{product_id}.{key}: must be blank for {category}"})
            if key in ENUMS and not is_blank(value) and enum_key(value) not in ENUMS[key]:
                errors.append({"code": "INVALID_ENUM", "message": f"{product_id}.{key}: unsupported enum {value!r}"})

        derived_missing = {
            key
            for key in field_keys
            if key != "missing_fields" and category_rules.get(key) != "N" and is_blank(record.get(key))
        }
        declared_missing = parse_missing_fields(record.get("missing_fields"))
        if declared_missing != derived_missing:
            missing = sorted(derived_missing - declared_missing)
            stale = sorted(declared_missing - derived_missing)
            details = []
            if missing:
                details.append(f"missing declarations: {', '.join(missing)}")
            if stale:
                details.append(f"stale declarations: {', '.join(stale)}")
            errors.append({"code": "MISSING_FIELDS_MISMATCH", "message": f"{product_id}.missing_fields is derived; {'; '.join(details)}"})

        placeholder_fields = [
            key for key in field_keys
            if isinstance(record.get(key), str) and record[key].strip().lower() in {"unknown", "n/a", "na", "未知", "无资料"}
        ]
        if placeholder_fields:
            errors.append({"code": "PLACEHOLDER_VALUE", "message": f"{product_id}: use blanks instead of placeholders in {', '.join(sorted(placeholder_fields))}"})

    missing_approved = sorted(approved - product_ids)
    if missing_approved:
        errors.append({"code": "APPROVED_NOT_COLLECTED", "message": f"No Basic record for approved IDs: {', '.join(missing_approved)}"})

    observations = observations_payload.get("observations", [])
    evidence_pairs: set[tuple[str, str]] = set()
    official_products: set[str] = set()
    for index, item in enumerate(observations, start=1):
        product_id = item.get("product_id")
        field_key = item.get("field_key")
        source_type = item.get("source_type")
        prefix = f"observation[{index}]"
        if product_id not in product_ids:
            errors.append({"code": "ORPHAN_OBSERVATION", "message": f"{prefix}: unknown product_id {product_id!r}"})
        if field_key not in field_keys:
            errors.append({"code": "UNKNOWN_FIELD", "message": f"{prefix}: unknown field_key {field_key!r}"})
        if not valid_url(item.get("source_url")):
            errors.append({"code": "INVALID_SOURCE_URL", "message": f"{prefix}: invalid source_url"})
        if source_type not in ALLOWED_SOURCE_TYPES:
            errors.append({"code": "INVALID_SOURCE_TYPE", "message": f"{prefix}: invalid source_type {source_type!r}"})
        if item.get("status") not in ALLOWED_OBSERVATION_STATUSES:
            errors.append({"code": "INVALID_OBSERVATION_STATUS", "message": f"{prefix}: invalid status"})
        if not validate_timestamp(item.get("retrieved_at")):
            errors.append({"code": "INVALID_RETRIEVED_AT", "message": f"{prefix}: retrieved_at must be ISO timestamp"})
        record = records_by_id.get(product_id)
        domain_match = None
        if source_type in OFFICIAL_SOURCE_TYPES and record is not None:
            domain_match = official_url_match(
                official_domains,
                record.get("brand"),
                item.get("source_url"),
                OFFICIAL_SOURCE_ROLES[source_type],
            )
            if domain_match is False:
                errors.append(
                    {
                        "code": "UNREGISTERED_OFFICIAL_DOMAIN",
                        "message": f"{prefix}: source_url is not registered for brand {record.get('brand')!r} and source type {source_type}",
                    }
                )
        supports_current_value = (
            item.get("status") == "supports"
            and record is not None
            and field_key in field_keys
            and not is_blank(record.get(field_key))
            and not is_blank(item.get("value"))
            and evidence_value_matches(record.get(field_key), item.get("value"))
        )
        if supports_current_value and product_id and field_key:
            evidence_pairs.add((product_id, field_key))
        if supports_current_value and source_type in OFFICIAL_SOURCE_TYPES and product_id and domain_match is not False:
            official_products.add(product_id)

    for record in records:
        product_id = record.get("product_id")
        if product_id not in official_products:
            errors.append({"code": "NO_OFFICIAL_EVIDENCE", "message": f"{product_id}: no official evidence observation"})
        for key in HIGH_RISK_EVIDENCE_FIELDS:
            if not is_blank(record.get(key)) and (product_id, key) not in evidence_pairs:
                issue = {"code": "EVIDENCE_GAP", "message": f"{product_id}.{key}: populated without matching supports evidence"}
                if enum_key(record.get("data_status")) == "confirmed":
                    errors.append(issue)
                else:
                    warnings.append(issue)

    result = {
        "contract_version": "1.0",
        "run_id": run_id,
        "status": "valid" if not errors else "invalid",
        "record_count": len(records),
        "approved_count": len(approved),
        "observation_count": len(observations),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "input_sha256": {
            "terminal_basic": file_hash(args.basic),
            "field_observations": file_hash(args.observations),
            "candidate_approval": file_hash(args.approval),
            "candidate_list": file_hash(args.candidate_list),
            "template": file_hash(args.template),
            "official_domains": file_hash(args.official_domains),
        },
        "official_domains_verified_at": official_domains.get("verified_at"),
    }
    if args.output:
        write_json(args.output, result)
    if state_path.is_file():
        state = load_json(state_path)
        if state.get("run_id") != run_id:
            result["errors"].append({"code": "RUN_ID_MISMATCH", "message": "run-state.json run_id does not match terminal-basic.json"})
            result["error_count"] = len(result["errors"])
            result["status"] = "invalid"
            if args.output:
                write_json(args.output, result)
        elif state.get("phase") in {"approved", "collecting", "validated", "exported"}:
            state.update(
                {
                    "phase": "validated" if result["status"] == "valid" else "collecting",
                    "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "next_action": (
                        "Export the validated Basic records."
                        if result["status"] == "valid"
                        else "Resolve validation errors, then validate again."
                    ),
                }
            )
            write_json(state_path, state)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
