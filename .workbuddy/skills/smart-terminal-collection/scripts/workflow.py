#!/usr/bin/env python3
"""Create and advance a two-stage smart-terminal collection run."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any


SUPPORTED_CATEGORIES = {"smartphone", "tablet", "watch", "glasses", "earbuds"}
FORMAL_STATUSES = {"formal", "included"}
ALLOWED_PHASES = {
    "candidate_discovery",
    "awaiting_approval",
    "approved",
    "collecting",
    "validated",
    "exported",
    "voting",
    "awaiting_human_approval",
    "completed",
}
HUMAN_FINAL_DECISIONS = {"recommended", "backup", "watch", "rejected", "vacant"}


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


def load_state(run_dir: Path) -> dict[str, Any]:
    state_path = run_dir / "run-state.json"
    if not state_path.is_file():
        raise SystemExit(f"No run-state.json found in {run_dir}")
    state = load_json(state_path)
    phase = state.get("phase")
    if phase not in ALLOWED_PHASES:
        raise SystemExit(f"Unsupported workflow phase: {phase!r}")
    return state


def require_phase(run_dir: Path, allowed: set[str], action: str) -> dict[str, Any]:
    state = load_state(run_dir)
    if state["phase"] not in allowed:
        choices = ", ".join(sorted(allowed))
        raise SystemExit(f"Cannot {action} from phase {state['phase']!r}; expected one of: {choices}")
    return state


def require_same_run_id(expected: str, artifacts: dict[str, dict[str, Any]]) -> None:
    mismatches = [name for name, payload in artifacts.items() if payload.get("run_id") != expected]
    if mismatches:
        detail = ", ".join(f"{name}={artifacts[name].get('run_id')!r}" for name in mismatches)
        raise SystemExit(f"run_id mismatch; expected {expected!r}: {detail}")


def voting_ranking_path(run_dir: Path, voting_request: dict[str, Any]) -> Path:
    rounds = voting_request.get("rounds")
    if rounds not in {1, 3}:
        raise SystemExit("voting-request.json rounds must be 1 or 3")
    return run_dir / ("voting/round-1/voting-result.json" if rounds == 1 else "voting/consolidated-ranking.json")


def validate_human_decision_scope(approval: dict[str, Any], ranking: dict[str, Any]) -> None:
    ranked = {item.get("highlight_id"): item.get("final_status") for item in ranking.get("results", [])}
    decisions = approval.get("decisions") or []
    decision_ids = [item.get("highlight_id") for item in decisions]
    if not ranked or len(decision_ids) != len(set(decision_ids)) or set(decision_ids) != set(ranked):
        raise SystemExit("human-approval.json decisions must match the current ranking exactly")
    mismatched = [
        item.get("highlight_id")
        for item in decisions
        if item.get("system_recommendation") != ranked.get(item.get("highlight_id"))
    ]
    if mismatched:
        raise SystemExit(f"System recommendations are stale for: {', '.join(mismatched)}")


def voting_result_paths(run_dir: Path, voting_request: dict[str, Any]) -> list[Path]:
    rounds = voting_request.get("rounds")
    if rounds not in {1, 3}:
        raise SystemExit("voting-request.json rounds must be 1 or 3")
    return [run_dir / f"voting/round-{number}/voting-result.json" for number in range(1, rounds + 1)]


def status_payload(run_dir: Path, state: dict[str, Any]) -> dict[str, Any]:
    phase = state["phase"]
    standard_files = [
        "collection-request.json",
        "candidate-list.json",
        "candidate-approval.json",
        "terminal-basic.json",
        "field-observations.json",
        "validation.json",
        "export-manifest.json",
        "voting/voting-request.json",
        "voting/candidate-input.json",
        "voting/consolidated-ranking.json",
        "voting/human-approval.json",
    ]
    voting_request_path = run_dir / "voting/voting-request.json"
    voting_request = None
    if voting_request_path.is_file():
        try:
            voting_request = load_json(voting_request_path)
            standard_files.extend(str(path.relative_to(run_dir)) for path in voting_result_paths(run_dir, voting_request))
        except (OSError, json.JSONDecodeError, SystemExit):
            voting_request = None
    files = {name: (run_dir / name).is_file() for name in dict.fromkeys(standard_files)}

    issues: list[dict[str, str]] = []

    def add_issue(code: str, path: str, message_cn: str) -> None:
        if not any(item["code"] == code and item["path"] == path for item in issues):
            issues.append({"code": code, "path": path, "message_cn": message_cn})

    payloads: dict[str, dict[str, Any]] = {}
    for name, present in files.items():
        if not present or not name.endswith(".json"):
            continue
        try:
            payload = load_json(run_dir / name)
        except (OSError, json.JSONDecodeError) as exc:
            add_issue("INVALID_JSON", name, f"JSON 文件无法读取：{name}（{exc}）")
            continue
        if not isinstance(payload, dict):
            add_issue("INVALID_JSON", name, f"JSON 顶层必须是对象：{name}")
            continue
        payloads[name] = payload
        artifact_run_id = payload.get("run_id")
        if artifact_run_id is not None and artifact_run_id != state.get("run_id"):
            add_issue("RUN_ID_MISMATCH", name, f"文件不属于本次运行：{name}")

    voting_request = payloads.get("voting/voting-request.json")
    if voting_request is not None:
        try:
            for path in voting_result_paths(run_dir, voting_request):
                name = str(path.relative_to(run_dir))
                files[name] = path.is_file()
                if path.is_file() and name not in payloads:
                    try:
                        payloads[name] = load_json(path)
                        if payloads[name].get("run_id") != state.get("run_id"):
                            add_issue("RUN_ID_MISMATCH", name, f"文件不属于本次运行：{name}")
                    except (OSError, json.JSONDecodeError) as exc:
                        add_issue("INVALID_JSON", name, f"JSON 文件无法读取：{name}（{exc}）")
        except SystemExit:
            add_issue("INVALID_VOTING_REQUEST", "voting/voting-request.json", "投票轮数必须为 1 或 3。")

    required_by_phase = {
        "candidate_discovery": ["collection-request.json", "candidate-list.json"],
        "awaiting_approval": ["collection-request.json", "candidate-list.json"],
        "approved": ["collection-request.json", "candidate-list.json", "candidate-approval.json"],
        "collecting": ["collection-request.json", "candidate-list.json", "candidate-approval.json"],
        "validated": [
            "collection-request.json",
            "candidate-list.json",
            "candidate-approval.json",
            "terminal-basic.json",
            "field-observations.json",
            "validation.json",
        ],
        "exported": [
            "collection-request.json",
            "candidate-list.json",
            "candidate-approval.json",
            "terminal-basic.json",
            "field-observations.json",
            "validation.json",
            "export-manifest.json",
        ],
        "voting": [
            "collection-request.json",
            "candidate-list.json",
            "candidate-approval.json",
            "terminal-basic.json",
            "field-observations.json",
            "validation.json",
            "export-manifest.json",
            "voting/voting-request.json",
            "voting/candidate-input.json",
        ],
        "awaiting_human_approval": [
            "collection-request.json",
            "candidate-list.json",
            "candidate-approval.json",
            "terminal-basic.json",
            "field-observations.json",
            "validation.json",
            "export-manifest.json",
            "voting/voting-request.json",
            "voting/candidate-input.json",
            "voting/human-approval.json",
        ],
        "completed": [
            "collection-request.json",
            "candidate-list.json",
            "candidate-approval.json",
            "terminal-basic.json",
            "field-observations.json",
            "validation.json",
            "export-manifest.json",
            "voting/voting-request.json",
            "voting/candidate-input.json",
            "voting/human-approval.json",
        ],
    }
    required = list(required_by_phase[phase])
    if phase in {"voting", "awaiting_human_approval", "completed"} and voting_request is not None:
        try:
            required.extend(str(path.relative_to(run_dir)) for path in voting_result_paths(run_dir, voting_request))
            required.append(str(voting_ranking_path(run_dir, voting_request).relative_to(run_dir)))
        except SystemExit:
            pass
    missing = [name for name in dict.fromkeys(required) if not files.get(name, (run_dir / name).is_file())]
    for name in missing:
        add_issue("MISSING_ARTIFACT", name, f"缺少当前阶段所需文件：{name}")

    candidate_list_path = run_dir / "candidate-list.json"
    approval = payloads.get("candidate-approval.json")
    if approval is not None and candidate_list_path.is_file():
        if approval.get("candidate_list_sha256") != file_hash(candidate_list_path):
            add_issue("STALE_APPROVAL", "candidate-approval.json", "候选清单已在审批后发生变化，审批文件失效。")

    validation = payloads.get("validation.json")
    validation_required_phases = {"validated", "exported", "voting", "awaiting_human_approval", "completed"}
    if validation is not None and phase in validation_required_phases:
        if validation.get("status") != "valid" or validation.get("error_count", len(validation.get("errors", []))) != 0:
            add_issue("INVALID_VALIDATION", "validation.json", "当前校验结果不是 valid 或仍包含错误。")
        validation_inputs = validation.get("input_sha256") or {}
        for key, name in {
            "terminal_basic": "terminal-basic.json",
            "field_observations": "field-observations.json",
            "candidate_approval": "candidate-approval.json",
            "candidate_list": "candidate-list.json",
        }.items():
            path = run_dir / name
            if path.is_file() and validation_inputs.get(key) != file_hash(path):
                add_issue("STALE_VALIDATION", "validation.json", f"校验结果未绑定当前 {name}，需要重新校验。")

    manifest = payloads.get("export-manifest.json")
    export_required_phases = {"exported", "voting", "awaiting_human_approval", "completed"}
    if manifest is not None and phase in export_required_phases:
        if manifest.get("status") != "exported":
            add_issue("INVALID_EXPORT", "export-manifest.json", "导出清单状态不是 exported。")
        manifest_artifacts = manifest.get("artifacts") or {}
        for key, name in {
            "terminal_basic": "terminal-basic.json",
            "field_observations": "field-observations.json",
            "candidate_approval": "candidate-approval.json",
            "candidate_list": "candidate-list.json",
            "validation": "validation.json",
        }.items():
            path = run_dir / name
            if path.is_file() and (manifest_artifacts.get(key) or {}).get("sha256") != file_hash(path):
                add_issue("STALE_EXPORT", "export-manifest.json", f"导出清单未绑定当前 {name}，需要重新导出。")
        excel_entry = manifest_artifacts.get("excel") or {}
        excel_value = excel_entry.get("path")
        if not excel_value:
            add_issue("MISSING_EXCEL", "export-manifest.json", "导出清单没有记录 Excel 路径。")
        else:
            excel_path = Path(str(excel_value))
            if not excel_path.is_absolute():
                excel_path = run_dir / excel_path
            if not excel_path.is_file():
                add_issue("MISSING_EXCEL", str(excel_path), "导出的 Excel 文件不存在。")
            elif excel_entry.get("sha256") != file_hash(excel_path):
                add_issue("STALE_EXPORT", str(excel_path), "导出的 Excel 已在生成后发生变化。")

    voting_inputs = {
        "terminal_basic": "terminal-basic.json",
        "field_observations": "field-observations.json",
        "export_manifest": "export-manifest.json",
    }
    for metadata_name in ["voting/voting-request.json", "voting/candidate-input.json"]:
        metadata = payloads.get(metadata_name)
        if metadata is None:
            continue
        hashes = metadata.get("input_sha256") or {}
        for key, name in voting_inputs.items():
            path = run_dir / name
            if path.is_file() and hashes.get(key) != file_hash(path):
                add_issue("STALE_VOTING_INPUT", metadata_name, f"投票输入未绑定当前 {name}。")

    candidate_input_path = run_dir / "voting/candidate-input.json"
    if candidate_input_path.is_file():
        candidate_sha = file_hash(candidate_input_path)
        for name, payload in payloads.items():
            if name.startswith("voting/round-") and payload.get("candidate_input_sha256") != candidate_sha:
                add_issue("STALE_VOTING_RESULT", name, "投票结果未绑定当前候选池。")
        if voting_request is not None:
            try:
                ranking_path = voting_ranking_path(run_dir, voting_request)
            except SystemExit:
                ranking_path = None
            if ranking_path is not None and ranking_path.is_file():
                ranking_name = str(ranking_path.relative_to(run_dir))
                ranking = payloads.get(ranking_name)
                if ranking is None:
                    try:
                        ranking = load_json(ranking_path)
                        payloads[ranking_name] = ranking
                    except (OSError, json.JSONDecodeError):
                        ranking = None
                if ranking is not None and ranking.get("candidate_input_sha256") != candidate_sha:
                    add_issue("STALE_VOTING_RESULT", ranking_name, "投票总榜未绑定当前候选池。")
                human_approval = payloads.get("voting/human-approval.json")
                if human_approval is not None and human_approval.get("ranking_sha256") != file_hash(ranking_path):
                    add_issue("STALE_HUMAN_APPROVAL", "voting/human-approval.json", "人工确认文件未绑定当前投票总榜。")

    if phase == "completed":
        human_approval = payloads.get("voting/human-approval.json")
        if human_approval is not None and (
            human_approval.get("status") != "approved"
            or not str(human_approval.get("reviewer") or "").strip()
            or not str(human_approval.get("reviewed_at") or "").strip()
        ):
            add_issue("INCOMPLETE_HUMAN_APPROVAL", "voting/human-approval.json", "已完成运行缺少有效的具名人工确认。")

    integrity_codes = {item["code"] for item in issues if item["code"] != "MISSING_ARTIFACT"}
    if "INVALID_JSON" in integrity_codes or "RUN_ID_MISMATCH" in integrity_codes:
        next_action_cn = "停止继续运行；先恢复或重新生成状态中列出的损坏/跨运行 JSON 文件。"
        next_command = None
    elif missing:
        next_action_cn = "当前阶段产物不完整；请从最早缺失环节补齐或重新生成上述文件。"
        next_command = None
    elif "STALE_APPROVAL" in integrity_codes:
        next_action_cn = "候选审批链已失效；请从候选确认阶段重新建立后续产物。"
        next_command = None
    elif "STALE_VALIDATION" in integrity_codes or "INVALID_VALIDATION" in integrity_codes:
        next_action_cn = "Basic 数据或证据已变化，请重新校验；校验通过后再导出。"
        next_command = "请让 WorkBuddy 重新使用 $collect-terminal-basics 执行校验"
    elif "STALE_EXPORT" in integrity_codes or "INVALID_EXPORT" in integrity_codes or "MISSING_EXCEL" in integrity_codes:
        next_action_cn = "导出产物已失效，请使用当前有效校验重新导出 Excel。"
        next_command = "请让 WorkBuddy 重新使用 $export-terminal-basic-excel"
    elif integrity_codes & {"STALE_VOTING_INPUT", "STALE_VOTING_RESULT", "STALE_HUMAN_APPROVAL", "INVALID_VOTING_REQUEST"}:
        next_action_cn = "投票链已失效，请从当前 Stage 2 产物重新生成投票候选和结果。"
        next_command = "请让 WorkBuddy 重新使用 $quarterly-highlight-voting"
    elif phase in {"candidate_discovery", "awaiting_approval"}:
        next_action_cn = "完成候选清单后，请具名确认正式候选。"
        next_command = f"python3 .workbuddy/skills/smart-terminal-collection/scripts/workflow.py approve --run-dir {run_dir} --all-formal --reviewer '<姓名>'"
    elif phase in {"approved", "collecting"}:
        next_action_cn = "采集 Basic 数据和字段证据，然后执行校验与 Excel 导出。"
        next_command = "请让 WorkBuddy 继续使用 $collect-terminal-basics 和 $export-terminal-basic-excel"
    elif phase == "validated":
        next_action_cn = "使用当前 validation.json 导出标准 Excel。"
        next_command = "请让 WorkBuddy 使用 $export-terminal-basic-excel"
    elif phase == "exported":
        next_action_cn = "采集已交付；如需季度亮点，再启动投票。"
        next_command = f"python3 .workbuddy/skills/smart-terminal-collection/scripts/workflow.py start-voting --run-dir {run_dir} --quarter YYYYQn --cutoff YYYY-MM-DD"
    elif phase == "voting":
        approval_exists = files.get("voting/human-approval.json", False)
        if missing:
            next_action_cn = "补齐候选池和投票结果；状态中的 missing_files 即当前缺件。"
            next_command = "请让 WorkBuddy 使用 $quarterly-highlight-voting 生成缺失文件"
        elif not approval_exists:
            next_action_cn = "投票结果已齐，生成可填写的人工确认文件。"
            next_command = f"python3 .workbuddy/skills/smart-terminal-collection/scripts/workflow.py prepare-voting-approval --run-dir {run_dir}"
        else:
            next_action_cn = "校验投票链并进入人工确认闸门。"
            next_command = f"python3 .workbuddy/skills/smart-terminal-collection/scripts/workflow.py await-voting-approval --run-dir {run_dir}"
    elif phase == "awaiting_human_approval":
        approval = load_json(run_dir / "voting/human-approval.json") if files.get("voting/human-approval.json") else {}
        if approval.get("status") == "approved":
            next_action_cn = "人工确认已完成，结束本次运行。"
            next_command = f"python3 .workbuddy/skills/smart-terminal-collection/scripts/workflow.py complete --run-dir {run_dir}"
        else:
            next_action_cn = "逐项记录人工决定和原因，然后由具名复核人确认。"
            next_command = f"python3 .workbuddy/skills/smart-terminal-collection/scripts/workflow.py set-voting-decision --run-dir {run_dir} --highlight-id '<ID>' --decision recommended --reason '<原因>'"
    else:
        next_action_cn = "本次运行已完成，可归档整个运行目录。"
        next_command = None

    return {
        "state": state,
        "readiness": "blocked" if issues else "ready",
        "blocking_issues": issues,
        "missing_files": missing,
        "next_action_cn": next_action_cn,
        "next_command": next_command,
        "files": files,
    }


def validate_consolidated_ranking(ranking: dict[str, Any], round_payloads: list[dict[str, Any]]) -> None:
    weights = ranking.get("round_weights")
    if (
        not isinstance(weights, list)
        or len(weights) != 3
        or not all(isinstance(value, (int, float)) and value >= 0 for value in weights)
        or not math.isclose(sum(weights), 1.0, abs_tol=1e-9)
    ):
        raise SystemExit("consolidated-ranking.json requires three weights summing to 1")
    round_maps = [{item.get("highlight_id"): item for item in payload.get("results", [])} for payload in round_payloads]
    ids = set(round_maps[0])
    if any(set(mapping) != ids for mapping in round_maps[1:]):
        raise SystemExit("Voting round candidate IDs are inconsistent")
    for key in ["run_id", "quarter", "cutoff_date", "candidate_input_sha256"]:
        if ranking.get(key) != round_payloads[0].get(key):
            raise SystemExit(f"consolidated-ranking.json {key} does not match voting rounds")
    ranked = {item.get("highlight_id"): item for item in ranking.get("results", [])}
    if set(ranked) != ids:
        raise SystemExit("consolidated-ranking.json candidate IDs do not match voting rounds")
    for highlight_id in ids:
        items = [mapping[highlight_id] for mapping in round_maps]
        scores = [float(item.get("composite_score")) for item in items]
        expected_score = round(sum(score * weight for score, weight in zip(scores, weights)), 3)
        if not math.isclose(float(ranked[highlight_id].get("weighted_score", -1)), expected_score, abs_tol=0.0011):
            raise SystemExit(f"consolidated-ranking.json has an invalid weighted score for {highlight_id}")
        statuses = [item.get("final_status") for item in items]
        official_verified = all(
            any(source.get("source_type") == "official" and source.get("status") == "verified" for source in item.get("evidence", []))
            for item in items
        )
        expected_status = statuses[0] if official_verified and len(set(statuses)) == 1 else "human_review"
        if ranked[highlight_id].get("final_status") != expected_status:
            raise SystemExit(f"consolidated-ranking.json has an invalid final status for {highlight_id}")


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
    market = re.sub(r"[^a-z0-9]+", "-", str(request["market"]).lower()).strip("-") or "market"
    return f"{market}_{start}_{end}_{fingerprint}"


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

    state_path = run_dir / "run-state.json"
    if state_path.exists():
        state = load_state(run_dir)
        require_same_run_id(run_id, {"run-state.json": state})
    else:
        state = {
            "contract_version": "1.0",
            "run_id": run_id,
            "phase": "candidate_discovery",
            "updated_at": now_iso(),
            "next_action": "Use discover-terminal-candidates, validate candidate-list.json, then request human approval.",
        }
        write_json(state_path, state)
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
    require_phase(run_dir, {"candidate_discovery", "awaiting_approval", "approved"}, "approve candidates")
    candidate_path = run_dir / "candidate-list.json"
    request_path = run_dir / "collection-request.json"
    if not candidate_path.exists() or not request_path.exists():
        raise SystemExit("collection-request.json and candidate-list.json are required")

    candidate_list = load_json(candidate_path)
    reviewer = str(args.reviewer or "").strip()
    if not reviewer:
        raise SystemExit("Candidate approval requires an explicit non-empty reviewer")
    request = load_json(request_path)
    run_id = request.get("run_id")
    if not run_id:
        raise SystemExit("collection-request.json requires run_id")
    require_same_run_id(run_id, {"candidate-list.json": candidate_list, "run-state.json": load_state(run_dir)})
    for key in ["start_date", "end_date"]:
        if candidate_list.get(key) != request.get(key):
            raise SystemExit(f"candidate-list.json {key} does not match collection-request.json")

    validator = Path(__file__).resolve().parents[2] / "discover-terminal-candidates" / "scripts" / "validate_candidates.py"
    if not validator.is_file():
        raise SystemExit(f"Candidate validator is unavailable: {validator}")
    validation = subprocess.run(
        [sys.executable, str(validator), str(candidate_path), "--request", str(request_path), "--json"],
        text=True,
        capture_output=True,
    )
    if validation.returncode != 0:
        detail = validation.stdout.strip() or validation.stderr.strip()
        raise SystemExit(f"Candidate validation failed before approval:\n{detail}")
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
        "run_id": run_id,
        "candidate_list_sha256": candidate_sha,
        "approved_candidate_ids": approved,
        "rejected_candidate_ids": rejected,
        "reviewer": reviewer,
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
    state = load_state(run_dir)
    payload = status_payload(run_dir, state)
    if args.human:
        print(f"运行：{state['run_id']}")
        print(f"阶段：{state['phase']}")
        print(f"就绪状态：{'可继续' if payload['readiness'] == 'ready' else '已阻断'}")
        if payload["missing_files"]:
            print("缺少：" + "、".join(payload["missing_files"]))
        for issue in payload["blocking_issues"]:
            if issue["code"] != "MISSING_ARTIFACT":
                print(f"问题：[{issue['code']}] {issue['message_cn']}")
        print("下一步：" + payload["next_action_cn"])
        if payload["next_command"]:
            print("命令：" + payload["next_command"])
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 1 if args.strict and payload["readiness"] == "blocked" else 0


def command_prepare_voting_approval(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    state = require_phase(run_dir, {"voting"}, "prepare voting approval")
    voting_request_path = run_dir / "voting/voting-request.json"
    if not voting_request_path.is_file():
        raise SystemExit("voting/voting-request.json is required")
    voting_request = load_json(voting_request_path)
    require_same_run_id(state["run_id"], {"voting-request.json": voting_request})
    ranking_path = voting_ranking_path(run_dir, voting_request)
    if not ranking_path.is_file():
        raise SystemExit(f"Voting ranking is missing: {ranking_path.relative_to(run_dir)}")
    ranking = load_json(ranking_path)
    require_same_run_id(state["run_id"], {ranking_path.name: ranking})
    results = ranking.get("results") or []
    highlight_ids = [item.get("highlight_id") for item in results]
    if not highlight_ids or any(not item for item in highlight_ids) or len(highlight_ids) != len(set(highlight_ids)):
        raise SystemExit("Voting ranking requires unique non-empty highlight IDs")
    approval_path = run_dir / "voting/human-approval.json"
    if approval_path.exists() and not args.reset:
        raise SystemExit("human-approval.json already exists; use --reset only if you intend to discard its decisions")
    approval = {
        "contract_version": "1.0",
        "run_id": state["run_id"],
        "quarter": voting_request.get("quarter"),
        "ranking_sha256": file_hash(ranking_path),
        "status": "awaiting_human_approval",
        "decisions": [
            {
                "highlight_id": item["highlight_id"],
                "system_recommendation": item.get("final_status"),
                "human_decision": None,
                "reason": None,
            }
            for item in results
        ],
        "reviewer": None,
        "reviewed_at": None,
    }
    write_json(approval_path, approval)
    print(json.dumps({"created": str(approval_path), "decisions": len(results)}, ensure_ascii=False))
    return 0


def command_set_voting_decision(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    require_phase(run_dir, {"awaiting_human_approval"}, "record a human voting decision")
    approval_path = run_dir / "voting/human-approval.json"
    if not approval_path.is_file():
        raise SystemExit("voting/human-approval.json is required")
    reason = str(args.reason or "").strip()
    if not reason:
        raise SystemExit("A non-empty decision reason is required")
    approval = load_json(approval_path)
    if approval.get("status") != "awaiting_human_approval":
        raise SystemExit("human-approval.json is not open for editing")
    matches = [item for item in approval.get("decisions", []) if item.get("highlight_id") == args.highlight_id]
    if len(matches) != 1:
        raise SystemExit(f"Unknown or duplicate highlight_id: {args.highlight_id}")
    matches[0]["human_decision"] = args.decision
    matches[0]["reason"] = reason
    write_json(approval_path, approval)
    remaining = sum(1 for item in approval.get("decisions", []) if item.get("human_decision") not in HUMAN_FINAL_DECISIONS)
    print(json.dumps({"updated": args.highlight_id, "decision": args.decision, "remaining": remaining}, ensure_ascii=False))
    return 0


def command_finalize_voting_approval(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    state = require_phase(run_dir, {"awaiting_human_approval"}, "finalize voting approval")
    reviewer = str(args.reviewer or "").strip()
    if not reviewer:
        raise SystemExit("Voting approval requires an explicit non-empty reviewer")
    approval_path = run_dir / "voting/human-approval.json"
    voting_request_path = run_dir / "voting/voting-request.json"
    if not approval_path.is_file() or not voting_request_path.is_file():
        raise SystemExit("human-approval.json and voting-request.json are required")
    approval = load_json(approval_path)
    voting_request = load_json(voting_request_path)
    require_same_run_id(state["run_id"], {"human-approval.json": approval, "voting-request.json": voting_request})
    ranking_path = voting_ranking_path(run_dir, voting_request)
    if not ranking_path.is_file() or approval.get("ranking_sha256") != file_hash(ranking_path):
        raise SystemExit("human-approval.json is not bound to the current voting ranking")
    ranking = load_json(ranking_path)
    validate_human_decision_scope(approval, ranking)
    incomplete = [
        item.get("highlight_id", "<missing>")
        for item in approval.get("decisions", [])
        if item.get("human_decision") not in HUMAN_FINAL_DECISIONS or not str(item.get("reason") or "").strip()
    ]
    if incomplete or not approval.get("decisions"):
        raise SystemExit(f"Human decisions are incomplete: {', '.join(incomplete) or 'no decisions'}")
    approval.update({"status": "approved", "reviewer": reviewer, "reviewed_at": now_iso()})
    write_json(approval_path, approval)
    print(json.dumps({"status": "approved", "reviewer": reviewer, "decisions": len(approval["decisions"])}, ensure_ascii=False))
    return 0


def command_start_voting(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    require_phase(run_dir, {"exported"}, "start voting")
    required = [
        run_dir / "collection-request.json",
        run_dir / "candidate-list.json",
        run_dir / "candidate-approval.json",
        run_dir / "terminal-basic.json",
        run_dir / "field-observations.json",
        run_dir / "validation.json",
        run_dir / "export-manifest.json",
    ]
    missing = [path.name for path in required if not path.is_file()]
    if missing:
        raise SystemExit(f"Voting requires exported Stage 2 artifacts: {', '.join(missing)}")
    if not re.fullmatch(r"\d{4}Q[1-4]", args.quarter):
        raise SystemExit("quarter must use YYYYQ1, YYYYQ2, YYYYQ3 or YYYYQ4")
    parse_date(args.cutoff)

    request = load_json(run_dir / "collection-request.json")
    basic = load_json(run_dir / "terminal-basic.json")
    observations = load_json(run_dir / "field-observations.json")
    validation = load_json(run_dir / "validation.json")
    manifest = load_json(run_dir / "export-manifest.json")
    run_id = request.get("run_id")
    require_same_run_id(
        run_id,
        {
            "terminal-basic.json": basic,
            "field-observations.json": observations,
            "validation.json": validation,
            "export-manifest.json": manifest,
            "run-state.json": load_state(run_dir),
        },
    )
    if validation.get("status") != "valid" or validation.get("error_count", len(validation.get("errors", []))) != 0:
        raise SystemExit("Voting requires validation.json with status=valid and zero errors")

    manifest_artifacts = manifest.get("artifacts") or {}
    expected_inputs = {
        "terminal_basic": run_dir / "terminal-basic.json",
        "field_observations": run_dir / "field-observations.json",
        "candidate_approval": run_dir / "candidate-approval.json",
        "candidate_list": run_dir / "candidate-list.json",
        "validation": run_dir / "validation.json",
    }
    for name, path in expected_inputs.items():
        recorded = (manifest_artifacts.get(name) or {}).get("sha256")
        if recorded != file_hash(path):
            raise SystemExit(f"Export manifest is stale for {name}; rerun validation and export")

    excel_entry = manifest_artifacts.get("excel") or {}
    excel_value = excel_entry.get("path")
    if not excel_value:
        raise SystemExit("export-manifest.json does not identify the exported Excel file")
    excel_path = Path(excel_value)
    if not excel_path.is_absolute():
        excel_path = run_dir / excel_path
    if not excel_path.is_file() or excel_entry.get("sha256") != file_hash(excel_path):
        raise SystemExit("Exported Excel is missing or changed after export")

    voting_dir = run_dir / "voting"
    for number in range(1, args.rounds + 1):
        (voting_dir / f"round-{number}").mkdir(parents=True, exist_ok=True)
    voting_request = {
        "contract_version": "1.0",
        "run_id": run_id,
        "quarter": args.quarter,
        "cutoff_date": args.cutoff,
        "rounds": args.rounds,
        "blind_final_round": args.rounds == 3,
        "input_sha256": {
            "terminal_basic": file_hash(run_dir / "terminal-basic.json"),
            "field_observations": file_hash(run_dir / "field-observations.json"),
            "export_manifest": file_hash(run_dir / "export-manifest.json"),
        },
        "input_files": {
            "terminal_basic": "terminal-basic.json",
            "field_observations": "field-observations.json",
            "validation": "validation.json",
            "excel": str(excel_path.relative_to(run_dir)),
            "export_manifest": "export-manifest.json",
            "human_nominations": None,
            "industry_reports": [],
            "financial_context": [],
        },
    }
    write_json(voting_dir / "voting-request.json", voting_request)
    write_json(
        run_dir / "run-state.json",
        {
            "contract_version": "1.0",
            "run_id": run_id,
            "phase": "voting",
            "updated_at": now_iso(),
            "next_action": "Use quarterly-highlight-voting to create candidate-input.json and round results; stop for human approval.",
        },
    )
    print(json.dumps({"run_id": run_id, "voting_dir": str(voting_dir), "rounds": args.rounds}, ensure_ascii=False))
    return 0


def command_await_voting_approval(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    require_phase(run_dir, {"voting"}, "mark voting ready for human approval")
    request = load_json(run_dir / "collection-request.json")
    voting_request_path = run_dir / "voting/voting-request.json"
    candidate_input_path = run_dir / "voting/candidate-input.json"
    approval_path = run_dir / "voting/human-approval.json"
    if not voting_request_path.is_file() or not candidate_input_path.is_file() or not approval_path.is_file():
        raise SystemExit("voting-request.json, candidate-input.json, and human-approval.json are required")
    voting_request = load_json(voting_request_path)
    candidate_input = load_json(candidate_input_path)
    basic = load_json(run_dir / "terminal-basic.json")
    approval = load_json(approval_path)
    run_id = request.get("run_id")
    require_same_run_id(
        run_id,
        {
            "voting-request.json": voting_request,
            "candidate-input.json": candidate_input,
            "terminal-basic.json": basic,
            "human-approval.json": approval,
            "run-state.json": load_state(run_dir),
        },
    )
    if approval.get("status") != "awaiting_human_approval":
        raise SystemExit("human-approval.json must have status=awaiting_human_approval")
    if approval.get("quarter") != voting_request.get("quarter"):
        raise SystemExit("human-approval.json quarter does not match voting-request.json")
    for key in ["quarter", "cutoff_date"]:
        if candidate_input.get(key) != voting_request.get(key):
            raise SystemExit(f"candidate-input.json {key} does not match voting-request.json")
    expected_voting_inputs = {
        "terminal_basic": run_dir / "terminal-basic.json",
        "field_observations": run_dir / "field-observations.json",
        "export_manifest": run_dir / "export-manifest.json",
    }
    candidate_hashes = candidate_input.get("input_sha256") or {}
    request_hashes = voting_request.get("input_sha256") or {}
    for name, path in expected_voting_inputs.items():
        actual = file_hash(path)
        if candidate_hashes.get(name) != actual or request_hashes.get(name) != actual:
            raise SystemExit(f"Voting inputs are stale or unbound for {name}")
    basic_products = {item.get("product_id"): item.get("product_name") for item in basic.get("records", [])}
    candidate_models: set[str] = set()
    seen_product_ids: set[str] = set()
    for index, item in enumerate(candidate_input.get("candidates", []), start=1):
        product_id = item.get("product_id")
        model = item.get("model")
        if not product_id or product_id not in basic_products:
            raise SystemExit(f"candidate-input.json candidates[{index}] is not in this run's Basic records")
        if product_id in seen_product_ids:
            raise SystemExit(f"candidate-input.json repeats product_id {product_id}")
        if model != basic_products[product_id]:
            raise SystemExit(f"candidate-input.json model does not match Basic record {product_id}")
        seen_product_ids.add(product_id)
        candidate_models.add(str(model))
    if not candidate_models:
        raise SystemExit("candidate-input.json requires a non-empty candidate pool")
    candidate_input_sha = file_hash(candidate_input_path)

    rounds = voting_request.get("rounds")
    voting_ranking_path(run_dir, voting_request)
    result_paths = [run_dir / f"voting/round-{number}/voting-result.json" for number in range(1, rounds + 1)]
    missing = [str(path.relative_to(run_dir)) for path in result_paths if not path.is_file()]
    if missing:
        raise SystemExit(f"Missing voting results: {', '.join(missing)}")
    validator = Path(__file__).resolve().parents[2] / "quarterly-highlight-voting" / "scripts" / "validate_voting.py"
    round_payloads = []
    for path in result_paths:
        result_payload = load_json(path)
        round_payloads.append(result_payload)
        for key in ["quarter", "cutoff_date"]:
            if result_payload.get(key) != voting_request.get(key):
                raise SystemExit(f"{path.name} {key} does not match voting-request.json")
        if result_payload.get("run_id") != run_id:
            raise SystemExit(f"{path.name} run_id does not match this run")
        if result_payload.get("round_number") != result_paths.index(path) + 1:
            raise SystemExit(f"{path.name} round_number is inconsistent")
        if result_payload.get("candidate_input_sha256") != candidate_input_sha:
            raise SystemExit(f"{path.name} is not bound to candidate-input.json")
        result_models = {str(model) for item in result_payload.get("results", []) for model in item.get("models", [])}
        unknown_models = sorted(result_models - candidate_models)
        if unknown_models:
            raise SystemExit(f"{path.name} references models outside candidate-input.json: {', '.join(unknown_models)}")
        result = subprocess.run([sys.executable, str(validator), str(path)], text=True, capture_output=True)
        if result.returncode != 0:
            raise SystemExit(f"Voting validation failed for {path.name}:\n{result.stdout.strip() or result.stderr.strip()}")

    ranking_path = voting_ranking_path(run_dir, voting_request)
    if not ranking_path.is_file():
        raise SystemExit(f"Voting ranking is missing: {ranking_path.relative_to(run_dir)}")
    ranking = load_json(ranking_path)
    if rounds == 3:
        validate_consolidated_ranking(ranking, round_payloads)
    if approval.get("ranking_sha256") != file_hash(ranking_path):
        raise SystemExit("human-approval.json is not bound to the current voting ranking")
    validate_human_decision_scope(approval, ranking)

    write_json(
        run_dir / "run-state.json",
        {
            "contract_version": "1.0",
            "run_id": run_id,
            "phase": "awaiting_human_approval",
            "updated_at": now_iso(),
            "next_action": "A named human reviewer must complete every decision and record a reason.",
        },
    )
    print(json.dumps({"run_id": run_id, "phase": "awaiting_human_approval", "ranking": str(ranking_path)}, ensure_ascii=False))
    return 0


def command_complete(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir).expanduser().resolve()
    require_phase(run_dir, {"awaiting_human_approval"}, "complete voting")
    approval_path = run_dir / "voting/human-approval.json"
    if not approval_path.is_file():
        raise SystemExit("voting/human-approval.json is required")
    approval = load_json(approval_path)
    state = load_state(run_dir)
    require_same_run_id(state["run_id"], {"human-approval.json": approval})
    voting_request = load_json(run_dir / "voting/voting-request.json")
    candidate_input_path = run_dir / "voting/candidate-input.json"
    if not candidate_input_path.is_file():
        raise SystemExit("voting/candidate-input.json is required")
    candidate_input = load_json(candidate_input_path)
    require_same_run_id(
        state["run_id"],
        {"voting-request.json": voting_request, "candidate-input.json": candidate_input},
    )
    current_inputs = {
        "terminal_basic": run_dir / "terminal-basic.json",
        "field_observations": run_dir / "field-observations.json",
        "export_manifest": run_dir / "export-manifest.json",
    }
    for name, path in current_inputs.items():
        actual = file_hash(path)
        if (voting_request.get("input_sha256") or {}).get(name) != actual:
            raise SystemExit(f"Voting input changed after entering human approval: {name}")
        if (candidate_input.get("input_sha256") or {}).get(name) != actual:
            raise SystemExit(f"Voting candidate input is stale for: {name}")

    manifest = load_json(run_dir / "export-manifest.json")
    manifest_artifacts = manifest.get("artifacts") or {}
    manifest_inputs = {
        "terminal_basic": run_dir / "terminal-basic.json",
        "field_observations": run_dir / "field-observations.json",
        "candidate_approval": run_dir / "candidate-approval.json",
        "candidate_list": run_dir / "candidate-list.json",
        "validation": run_dir / "validation.json",
    }
    for name, path in manifest_inputs.items():
        if (manifest_artifacts.get(name) or {}).get("sha256") != file_hash(path):
            raise SystemExit(f"Export manifest became stale after entering human approval: {name}")
    excel_entry = manifest_artifacts.get("excel") or {}
    excel_path = Path(str(excel_entry.get("path") or ""))
    if not excel_path.is_absolute():
        excel_path = run_dir / excel_path
    if not excel_path.is_file() or excel_entry.get("sha256") != file_hash(excel_path):
        raise SystemExit("Exported Excel changed after entering human approval")

    ranking_path = voting_ranking_path(run_dir, voting_request)
    if not ranking_path.is_file() or approval.get("ranking_sha256") != file_hash(ranking_path):
        raise SystemExit("Voting ranking changed after entering human approval")
    ranking = load_json(ranking_path)
    if ranking.get("candidate_input_sha256") != file_hash(candidate_input_path):
        raise SystemExit("candidate-input.json changed after entering human approval")
    if approval.get("quarter") != voting_request.get("quarter"):
        raise SystemExit("Human approval quarter no longer matches voting request")
    for key in ["quarter", "cutoff_date"]:
        if candidate_input.get(key) != voting_request.get(key) or ranking.get(key) != voting_request.get(key):
            raise SystemExit(f"Voting {key} changed after entering human approval")
    validate_human_decision_scope(approval, ranking)
    if approval.get("status") != "approved":
        raise SystemExit("human-approval.json status must be approved")
    if not str(approval.get("reviewer") or "").strip() or not str(approval.get("reviewed_at") or "").strip():
        raise SystemExit("Human approval requires reviewer and reviewed_at")
    try:
        datetime.fromisoformat(str(approval["reviewed_at"]).replace("Z", "+00:00"))
    except ValueError as exc:
        raise SystemExit("Human approval reviewed_at must be an ISO timestamp") from exc
    incomplete = [
        item.get("highlight_id", "<missing>")
        for item in approval.get("decisions", [])
        if item.get("human_decision") not in HUMAN_FINAL_DECISIONS or not str(item.get("reason") or "").strip()
    ]
    if incomplete or not approval.get("decisions"):
        raise SystemExit(f"Human decisions are incomplete: {', '.join(incomplete) or 'no decisions'}")
    state.update(
        {
            "phase": "completed",
            "updated_at": now_iso(),
            "next_action": "Archive the complete run package for replay.",
        }
    )
    write_json(run_dir / "run-state.json", state)
    print(json.dumps({"run_id": state["run_id"], "phase": "completed", "reviewer": approval["reviewer"]}, ensure_ascii=False))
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
    approve_parser.add_argument("--reviewer", required=True)
    approve_parser.set_defaults(func=command_approve)

    status_parser = subparsers.add_parser("status", help="Show workflow phase and required artifact presence")
    status_parser.add_argument("--run-dir", required=True)
    status_parser.add_argument("--human", action="store_true", help="Print a concise Chinese status and next command")
    status_parser.add_argument("--strict", action="store_true", help="Return exit code 1 when the run is blocked")
    status_parser.set_defaults(func=command_status)

    voting_parser = subparsers.add_parser("start-voting", help="Create the optional Stage 3 voting request")
    voting_parser.add_argument("--run-dir", required=True)
    voting_parser.add_argument("--quarter", required=True, help="Quarter in YYYYQn format")
    voting_parser.add_argument("--cutoff", required=True, help="Evidence cutoff date, YYYY-MM-DD")
    voting_parser.add_argument("--rounds", type=int, choices=[1, 3], default=1)
    voting_parser.set_defaults(func=command_start_voting)

    prepare_parser = subparsers.add_parser("prepare-voting-approval", help="Create a decision form from the current ranking")
    prepare_parser.add_argument("--run-dir", required=True)
    prepare_parser.add_argument("--reset", action="store_true", help="Discard and rebuild an existing decision form")
    prepare_parser.set_defaults(func=command_prepare_voting_approval)

    await_parser = subparsers.add_parser("await-voting-approval", help="Validate voting outputs and enter the human approval gate")
    await_parser.add_argument("--run-dir", required=True)
    await_parser.set_defaults(func=command_await_voting_approval)

    decision_parser = subparsers.add_parser("set-voting-decision", help="Record one human voting decision and reason")
    decision_parser.add_argument("--run-dir", required=True)
    decision_parser.add_argument("--highlight-id", required=True)
    decision_parser.add_argument("--decision", required=True, choices=sorted(HUMAN_FINAL_DECISIONS))
    decision_parser.add_argument("--reason", required=True)
    decision_parser.set_defaults(func=command_set_voting_decision)

    finalize_parser = subparsers.add_parser("finalize-voting-approval", help="Close the decision form with a named reviewer")
    finalize_parser.add_argument("--run-dir", required=True)
    finalize_parser.add_argument("--reviewer", required=True)
    finalize_parser.set_defaults(func=command_finalize_voting_approval)

    complete_parser = subparsers.add_parser("complete", help="Complete a run after recorded human voting approval")
    complete_parser.add_argument("--run-dir", required=True)
    complete_parser.set_defaults(func=command_complete)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
