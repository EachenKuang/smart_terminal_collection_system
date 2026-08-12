#!/usr/bin/env python3
"""Validate a quarterly highlight voting result and its deterministic calculations."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


RULE_WEIGHTS = {
    "official_credibility": 20,
    "technical_innovation": 20,
    "same_price_differentiation": 20,
    "user_perception": 15,
    "source_heat": 10,
    "industry_value": 10,
    "reportability": 5,
}
ROLE_KEYS = [
    "consumer",
    "industry_management",
    "terminal_company",
    "supply_chain_technology",
    "report_editor",
]
STATUSES = {"recommended", "backup", "watch", "rejected", "human_review", "vacant"}
TIER_RANK = {"rejected": 0, "watch": 1, "backup": 2, "recommended": 3}


def tier_for_score(score: float) -> str:
    if score >= 80:
        return "recommended"
    if score >= 70:
        return "backup"
    if score >= 60:
        return "watch"
    return "rejected"


def valid_url(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def close(left: float, right: float, tolerance: float = 0.011) -> bool:
    return math.isclose(left, right, abs_tol=tolerance)


def validate_result(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not str(payload.get("run_id") or "").strip():
        errors.append("run_id is required")
    if payload.get("round_number") not in {1, 2, 3}:
        errors.append("round_number must be 1, 2, or 3")
    candidate_hash = payload.get("candidate_input_sha256")
    if not isinstance(candidate_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", candidate_hash):
        errors.append("candidate_input_sha256 must be a lowercase SHA-256 digest")
    results = payload.get("results")
    if not isinstance(results, list) or not results:
        return ["results must be a non-empty array"]

    ids: set[str] = set()
    for index, item in enumerate(results, start=1):
        prefix = f"results[{index}]"
        highlight_id = item.get("highlight_id")
        if not highlight_id:
            errors.append(f"{prefix}: highlight_id is required")
        elif highlight_id in ids:
            errors.append(f"{prefix}: duplicate highlight_id {highlight_id}")
        else:
            ids.add(highlight_id)
        models = item.get("models")
        if not isinstance(models, list) or not models or not all(str(model).strip() for model in models):
            errors.append(f"{prefix}: models must be a non-empty array")

        rule_scores = item.get("rule_scores") or {}
        calculated_rule = 0.0
        for key, weight in RULE_WEIGHTS.items():
            score = rule_scores.get(key)
            if not isinstance(score, (int, float)) or not 0 <= score <= 5:
                errors.append(f"{prefix}: {key} must be between 0 and 5")
                continue
            calculated_rule += score / 5 * weight
        stored_rule = rule_scores.get("weighted_score")
        if isinstance(stored_rule, (int, float)) and not close(calculated_rule, float(stored_rule)):
            errors.append(f"{prefix}: weighted_score expected {calculated_rule:.2f}, got {stored_rule}")

        role_votes = item.get("role_votes") or {}
        role_values: list[float] = []
        for role in ROLE_KEYS:
            vote = role_votes.get(role) or {}
            score = vote.get("score")
            if not isinstance(score, (int, float)) or not 0 <= score <= 100:
                errors.append(f"{prefix}: {role}.score must be between 0 and 100")
                continue
            role_values.append(float(score))
            if not str(vote.get("reason") or "").strip():
                errors.append(f"{prefix}: {role}.reason is required")
            if not str(vote.get("risk") or "").strip():
                errors.append(f"{prefix}: {role}.risk is required")

        if len(role_values) == len(ROLE_KEYS):
            average = sum(role_values) / len(role_values)
            spread = max(role_values) - min(role_values)
            if not close(average, float(role_votes.get("average_score", -1))):
                errors.append(f"{prefix}: average_score expected {average:.2f}")
            if not close(spread, float(role_votes.get("score_spread", -1))):
                errors.append(f"{prefix}: score_spread expected {spread:.2f}")
            composite = calculated_rule * 0.60 + average * 0.40
            if not close(composite, float(item.get("composite_score", -1))):
                errors.append(f"{prefix}: composite_score expected {composite:.2f}")
            expected_tier = tier_for_score(composite)
            if item.get("default_tier") != expected_tier:
                errors.append(f"{prefix}: default_tier expected {expected_tier}")
            if spread > 30 and item.get("final_status") != "human_review":
                errors.append(f"{prefix}: score spread over 30 requires human_review")

        status = item.get("final_status")
        if status not in STATUSES:
            errors.append(f"{prefix}: invalid final_status {status}")
        default_tier = item.get("default_tier")
        if status in TIER_RANK and default_tier in TIER_RANK and TIER_RANK[status] > TIER_RANK[default_tier]:
            errors.append(f"{prefix}: final_status cannot be higher than default_tier without a human decision")
        evidence = item.get("evidence") or []
        for source_index, source in enumerate(evidence, start=1):
            if not isinstance(source, dict):
                errors.append(f"{prefix}: evidence[{source_index}] must be an object")
                continue
            if not str(source.get("title") or "").strip():
                errors.append(f"{prefix}: evidence[{source_index}].title is required")
            if not valid_url(source.get("url")):
                errors.append(f"{prefix}: evidence[{source_index}].url must be HTTP(S)")
            claims = source.get("supported_claims")
            if not isinstance(claims, list) or not any(str(claim).strip() for claim in claims):
                errors.append(f"{prefix}: evidence[{source_index}].supported_claims must be non-empty")
        official_verified = any(
            source.get("source_type") == "official"
            and source.get("status") == "verified"
            and str(source.get("title") or "").strip()
            and valid_url(source.get("url"))
            and isinstance(source.get("supported_claims"), list)
            and any(str(claim).strip() for claim in source.get("supported_claims", []))
            for source in evidence
            if isinstance(source, dict)
        )
        if status == "recommended" and not official_verified:
            errors.append(f"{prefix}: recommended result requires verified official evidence")
        if not item.get("horizontal_difference") and not item.get("vertical_newness") and status in {"recommended", "backup"}:
            errors.append(f"{prefix}: missing both comparison dimensions limits final_status to watch or review")

        human = item.get("human_decision")
        required_human_fields = {"decision", "reason", "reviewer", "reviewed_at"}
        if not isinstance(human, dict) or not required_human_fields.issubset(human):
            errors.append(f"{prefix}: human_decision fields are incomplete")

    summary = payload.get("summary") or {}
    if summary.get("normalized_candidate_count") != len(results):
        errors.append("summary.normalized_candidate_count does not match results")
    recommended = sum(item.get("final_status") == "recommended" for item in results)
    human_review = sum(item.get("final_status") == "human_review" for item in results)
    if summary.get("recommended_count") != recommended:
        errors.append("summary.recommended_count does not match results")
    if summary.get("human_review_count") != human_review:
        errors.append("summary.human_review_count does not match results")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    args = parser.parse_args()
    errors = validate_result(load_json(args.result))
    if errors:
        print("VOTING_VALIDATION_FAILED")
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    print(f"VOTING_VALIDATION_OK result={args.result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
