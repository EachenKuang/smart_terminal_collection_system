#!/usr/bin/env python3
"""Create and advance a two-stage smart-terminal collection run."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any


SUPPORTED_CATEGORIES = {"smartphone", "tablet", "watch", "glasses", "earbuds"}
FORMAL_STATUSES = {"formal", "included"}


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def canonical_hash(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise SystemExit(f"Invalid ISO date: {value}") from exc


def normalize_categories(raw: str) -> list[str]:
    values = [item.strip() for item in raw.split(",") if item.strip()]
    unknown = sorted(set(values) - SUPPORTED_CATEGORIES)
    if unknown:
        raise SystemExit(f"Unsupported categories: {', '.join(unknown)}")
    if not values:
        raise SystemExit("At least one category is required")
    return values


def run_id_for(request: dict[str, Any]) -> str:
    fingerprint = canonical_hash(request)[:8]
    start = request["start_date"].replace("-", "")
    end = request["end_date"].replace("-", "")
    return f"cn_{start}_{end}_{fingerprint}"


def command_init(args: argparse.Namespace) -> int:
    start = parse_date(args.start)
    end = parse_date(args.end)
    if end < start:
        raise SystemExit("end_date must be on or after start_date")

    request: dict[str, Any] = {
        "contract_version": "1.0",
        "market": args.market,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "categories": normalize_categories(args.categories),
        "date_window": "inclusive",
        "candidate_grain": "main_product_model",
        "formal_pool_rule": "announce_date_or_first_sale_date_in_window_with_cn_official_evidence",
    }
    run_id = run_id_for(request)
    request["run_id"] = run_id
    run_dir = Path(args.output_root).expanduser().resolve() / run_id
    request_path = run_dir / "collection-request.json"

    if request_path.exists():
        existing = load_json(request_path)
        if existing != request:
            raise SystemExit(f"Run directory exists with a different request: {run_dir}")
    else:
        run_dir.mkdir(parents=True, exist_ok=True)
        write_json(request_path, request)
        write_json(
            run_dir / "candidate-list.json",
            {
                "contract_version": "1.0",
                "run_id": run_id,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "generated_at": None,
                "candidates": [],
                "observation_pool": [],
            },
        )

    state = {
        "contract_version": "1.0",
        "run_id": run_id,
        "phase": "candidate_discovery",
        "updated_at": now_iso(),
        "next_action": "Use discover-terminal-candidates, validate candidate-list.json, then request human approval.",
    }
    write_json(run_dir / "run-state.json", state)
    print(json.dumps({"run_id": run_id, "run_dir": str(run_dir), "phase": state["phase"]}, ensure_ascii=False))
    return 0


def candidate_ids(candidate_list: dict[str, Any]) -> set[str]:
    return {
        item["candidate_id"]
        for item in candidate_list.get("candidates", [])
        if item.get("candidate_id") and item.get("inclusion_status", "formal") in FORMAL_STATUSES
    }


def command_approve(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    candidate_path = run_dir / "candidate-list.json"
    request_path = run_dir / "collection-request.json"
    if not candidate_path.exists() or not request_path.exists():
        raise SystemExit("collection-request.json and candidate-list.json are required")

    candidate_list = load_json(candidate_path)
    available = candidate_ids(candidate_list)
    if not available:
        raise SystemExit("No formal candidates are available for approval")

    if args.all_formal:
        approved = sorted(available)
    else:
        approved = sorted({item.strip() for item in (args.approved or "").split(",") if item.strip()})
        if not approved:
            raise SystemExit("Use --all-formal or provide --approved id1,id2")

    unknown = sorted(set(approved) - available)
    if unknown:
        raise SystemExit(f"Approved IDs are not in the formal pool: {', '.join(unknown)}")

    rejected = sorted(available - set(approved))
    candidate_sha = file_hash(candidate_path)
    approval_core = {
        "run_id": candidate_list.get("run_id"),
        "candidate_list_sha256": candidate_sha,
        "approved_candidate_ids": approved,
        "rejected_candidate_ids": rejected,
        "reviewer": args.reviewer,
    }
    approval = {
        "contract_version": "1.0",
        "approval_id": f"approval_{canonical_hash(approval_core)[:12]}",
        **approval_core,
        "approved_at": now_iso(),
    }
    write_json(run_dir / "candidate-approval.json", approval)
    write_json(
        run_dir / "run-state.json",
        {
            "contract_version": "1.0",
            "run_id": approval["run_id"],
            "phase": "approved",
            "updated_at": now_iso(),
            "next_action": "Collect 45-field Basic records only for approved_candidate_ids.",
        },
    )
    print(json.dumps({"approved": len(approved), "rejected": len(rejected), "approval_id": approval["approval_id"]}, ensure_ascii=False))
    return 0


def command_status(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    state_path = run_dir / "run-state.json"
    if not state_path.exists():
        raise SystemExit(f"No run-state.json found in {run_dir}")
    state = load_json(state_path)
    files = {
        name: (run_dir / name).exists()
        for name in [
            "collection-request.json",
            "candidate-list.json",
            "candidate-approval.json",
            "terminal-basic.json",
            "field-observations.json",
            "validation.json",
        ]
    }
    print(json.dumps({"state": state, "files": files}, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Create an immutable collection request and run directory")
    init_parser.add_argument("--start", required=True, help="Inclusive start date, YYYY-MM-DD")
    init_parser.add_argument("--end", required=True, help="Inclusive end date, YYYY-MM-DD")
    init_parser.add_argument("--market", default="CN")
    init_parser.add_argument(
        "--categories",
        default="smartphone,tablet,watch,glasses,earbuds",
        help="Comma-separated category keys",
    )
    init_parser.add_argument("--output-root", default="runs")
    init_parser.set_defaults(func=command_init)

    approve_parser = subparsers.add_parser("approve", help="Create the mandatory candidate approval artifact")
    approve_parser.add_argument("--run-dir", required=True)
    group = approve_parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all-formal", action="store_true")
    group.add_argument("--approved", help="Comma-separated candidate IDs")
    approve_parser.add_argument("--reviewer", default="human_reviewer")
    approve_parser.set_defaults(func=command_approve)

    status_parser = subparsers.add_parser("status", help="Show workflow phase and required artifact presence")
    status_parser.add_argument("--run-dir", required=True)
    status_parser.set_defaults(func=command_status)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
