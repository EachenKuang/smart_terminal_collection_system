#!/usr/bin/env python3
"""Consolidate three compatible voting rounds into a weighted ranking JSON."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Any

from validate_voting import validate_result


DEFAULT_WEIGHTS = [0.3, 0.3, 0.4]


def load(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rounds", nargs=3, type=Path)
    parser.add_argument("--weights", default="0.3,0.3,0.4")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    weights = [float(value) for value in args.weights.split(",")]
    if len(weights) != 3 or abs(sum(weights) - 1.0) > 1e-9 or any(value < 0 for value in weights):
        raise SystemExit("weights must contain three non-negative values summing to 1")

    rounds = [load(path) for path in args.rounds]
    for path, payload in zip(args.rounds, rounds):
        validation_errors = validate_result(payload)
        if validation_errors:
            raise SystemExit(f"Invalid voting round {path}: {validation_errors[0]}")
    for key in ["quarter", "cutoff_date"]:
        values = [payload.get(key) for payload in rounds]
        if len(set(values)) != 1:
            raise SystemExit(f"Round {key} values are inconsistent: {values}")
    if [payload.get("round_number") for payload in rounds] != [1, 2, 3]:
        raise SystemExit("Round numbers must be 1, 2, and 3 in order")
    for key in ["run_id", "candidate_input_sha256"]:
        values = [payload.get(key) for payload in rounds]
        if len(set(values)) != 1:
            raise SystemExit(f"Round {key} values are inconsistent: {values}")
    maps = [{item["highlight_id"]: item for item in payload["results"]} for payload in rounds]
    ids = set(maps[0])
    if any(set(mapping) != ids for mapping in maps[1:]):
        raise SystemExit("Round candidate IDs are inconsistent")

    combined: list[dict[str, Any]] = []
    for highlight_id in sorted(ids):
        items = [mapping[highlight_id] for mapping in maps]
        names = [item.get("highlight_name") for item in items]
        models = [item.get("models", []) for item in items]
        if len(set(names)) != 1 or any(value != models[0] for value in models[1:]):
            raise SystemExit(f"Round candidate identity changed for {highlight_id}")
        scores = [float(item["composite_score"]) for item in items]
        statuses = [item["final_status"] for item in items]
        official_verified = all(
            any(source.get("source_type") == "official" and source.get("status") == "verified" for source in item.get("evidence", []))
            for item in items
        )
        status_consistent = len(set(statuses)) == 1
        final_status = statuses[0] if official_verified and status_consistent else "human_review"
        combined.append(
            {
                "highlight_id": highlight_id,
                "highlight_name": items[2].get("highlight_name"),
                "models": items[2].get("models", []),
                "round_scores": scores,
                "weighted_score": round(sum(score * weight for score, weight in zip(scores, weights)), 3),
                "mean_score": round(statistics.mean(scores), 3),
                "score_spread": round(max(scores) - min(scores), 3),
                "round_statuses": statuses,
                "status_consistent": status_consistent,
                "official_verified_all_rounds": official_verified,
                "final_status": final_status,
                "human_decision": {"decision": None, "reason": None, "reviewer": None, "reviewed_at": None},
            }
        )

    combined.sort(key=lambda item: (-item["weighted_score"], item["highlight_id"]))
    for rank, item in enumerate(combined, start=1):
        item["rank"] = rank
    output = {
        "contract_version": "1.0",
        "run_id": rounds[0].get("run_id"),
        "candidate_input_sha256": rounds[0].get("candidate_input_sha256"),
        "quarter": rounds[0].get("quarter"),
        "cutoff_date": rounds[0].get("cutoff_date"),
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "round_weights": weights,
        "round_files": [str(path) for path in args.rounds],
        "round_sha256": [file_hash(path) for path in args.rounds],
        "round_method_versions": [payload.get("method_version") for payload in rounds],
        "results": combined,
    }
    write(args.output, output)
    print(f"VOTING_CONSOLIDATION_OK count={len(combined)} output={args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
