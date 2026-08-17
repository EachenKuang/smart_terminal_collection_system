from __future__ import annotations

import json
import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".workbuddy/skills/smart-terminal-collection/scripts/workflow.py"
VALIDATE_CANDIDATES = ROOT / ".workbuddy/skills/discover-terminal-candidates/scripts/validate_candidates.py"
VALIDATE_BASICS = ROOT / ".workbuddy/skills/collect-terminal-basics/scripts/validate_basics.py"
EXPORT = ROOT / ".workbuddy/skills/export-terminal-basic-excel/scripts/export_excel.py"
VALIDATE_VOTING = ROOT / ".workbuddy/skills/quarterly-highlight-voting/scripts/validate_voting.py"
CONSOLIDATE_VOTING = ROOT / ".workbuddy/skills/quarterly-highlight-voting/scripts/consolidate_rounds.py"
RUN_DEMO = ROOT / "scripts/run_demo.py"
DEMO = ROOT / "examples/demo-run"


class WorkflowTests(unittest.TestCase):
    def run_command(self, *args: str, expected: int = 0) -> subprocess.CompletedProcess[str]:
        result = subprocess.run([sys.executable, *args], cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(result.returncode, expected, msg=result.stdout + result.stderr)
        return result

    def copy_demo_sources(self, directory: str) -> Path:
        run_dir = Path(directory) / "demo-run"
        run_dir.mkdir()
        for name in [
            "collection-request.json",
            "candidate-list.json",
            "terminal-basic.json",
            "field-observations.json",
            "field-reviews.json",
        ]:
            shutil.copy2(DEMO / name, run_dir / name)
        request = json.loads((run_dir / "collection-request.json").read_text(encoding="utf-8"))
        self.write_state(run_dir, request["run_id"], "candidate_discovery")
        return run_dir

    def write_state(self, run_dir: Path, run_id: str, phase: str) -> None:
        (run_dir / "run-state.json").write_text(
            json.dumps(
                {
                    "contract_version": "1.0",
                    "run_id": run_id,
                    "phase": phase,
                    "updated_at": "2026-08-12T10:00:00+08:00",
                    "next_action": "test fixture",
                }
            ),
            encoding="utf-8",
        )

    def approve_and_validate(self, run_dir: Path) -> None:
        self.run_command(str(WORKFLOW), "approve", "--run-dir", str(run_dir), "--all-formal", "--reviewer", "test")
        self.run_command(
            str(VALIDATE_BASICS),
            str(run_dir / "terminal-basic.json"),
            str(run_dir / "field-observations.json"),
            "--approval",
            str(run_dir / "candidate-approval.json"),
            "--candidate-list",
            str(run_dir / "candidate-list.json"),
            "--output",
            str(run_dir / "validation.json"),
        )

    def export_run(self, run_dir: Path) -> Path:
        output = run_dir / "output" / "demo.xlsx"
        self.run_command(
            str(EXPORT),
            str(run_dir / "terminal-basic.json"),
            "--reviews",
            str(run_dir / "field-reviews.json"),
            "--validation",
            str(run_dir / "validation.json"),
            "--output",
            str(output),
        )
        return output

    def test_init_is_stable_and_does_not_regress_approval(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            first = self.run_command(
                str(WORKFLOW), "init", "--start", "2026-07-01", "--end", "2026-07-31", "--output-root", directory
            )
            first_payload = json.loads(first.stdout)
            run_dir = Path(first_payload["run_dir"])
            request = json.loads((run_dir / "collection-request.json").read_text(encoding="utf-8"))
            candidates = json.loads((DEMO / "candidate-list.json").read_text(encoding="utf-8"))
            candidates.update({"run_id": request["run_id"], "start_date": request["start_date"], "end_date": request["end_date"]})
            (run_dir / "candidate-list.json").write_text(json.dumps(candidates), encoding="utf-8")
            self.run_command(str(WORKFLOW), "approve", "--run-dir", str(run_dir), "--all-formal", "--reviewer", "test")

            second = self.run_command(
                str(WORKFLOW), "init", "--start", "2026-07-01", "--end", "2026-07-31", "--output-root", directory
            )
            self.assertEqual(first_payload["run_id"], json.loads(second.stdout)["run_id"])
            state = json.loads((run_dir / "run-state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["phase"], "approved")

    def test_offline_demo_labels_expected_registry_warning(self) -> None:
        result = self.run_command(str(RUN_DEMO))
        self.assertIn("DEMO_NOTE 离线样例品牌未登记是预期行为", result.stdout)
        self.assertNotIn("WARN:", result.stdout)
        self.assertIn("DEMO_OK", result.stdout)

    def test_approval_rejects_cross_run_candidate_list(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_command(
                str(WORKFLOW), "init", "--start", "2026-07-01", "--end", "2026-07-31", "--output-root", directory
            )
            run_dir = Path(json.loads(result.stdout)["run_dir"])
            shutil.copy2(DEMO / "candidate-list.json", run_dir / "candidate-list.json")
            rejected = self.run_command(
                str(WORKFLOW), "approve", "--run-dir", str(run_dir), "--all-formal", "--reviewer", "test", expected=1
            )
            self.assertIn("run_id mismatch", rejected.stderr)

    def test_out_of_window_formal_candidate_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate-list.json"
            payload = json.loads((DEMO / "candidate-list.json").read_text(encoding="utf-8"))
            payload["candidates"][0]["announce_date_cn"] = "2026-06-15"
            payload["candidates"][0]["first_sale_date_cn"] = "2026-08-20"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            result = self.run_command(str(VALIDATE_CANDIDATES), str(path), expected=1)
            self.assertIn("neither China announcement nor first-sale date", result.stdout)

    def test_registered_brand_rejects_lookalike_official_domain(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate-list.json"
            payload = json.loads((DEMO / "candidate-list.json").read_text(encoding="utf-8"))
            payload["candidates"][0]["brand"] = "小米（REDMI）"
            payload["candidates"][0]["official_url"] = "https://www.mi.com.evil.example/product"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            result = self.run_command(str(VALIDATE_CANDIDATES), str(path), expected=1)
            self.assertIn("official_url is not registered for brand", result.stdout)

    def test_registered_brand_accepts_verified_official_domain(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate-list.json"
            payload = json.loads((DEMO / "candidate-list.json").read_text(encoding="utf-8"))
            payload["candidates"][0]["brand"] = "小米（REDMI）"
            payload["candidates"][0]["official_url"] = "https://www.mi.com/shop/product/example"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            result = self.run_command(str(VALIDATE_CANDIDATES), str(path))
            self.assertNotIn("official_url is not registered", result.stdout)

    def test_global_brand_domain_requires_registered_china_path(self) -> None:
        cases = [
            ("一加", "https://www.oneplus.com/us/example"),
            ("真我", "https://www.realme.com/global/example"),
            ("努比亚", "https://intl.nubia.com/products/example"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            payload = json.loads((DEMO / "candidate-list.json").read_text(encoding="utf-8"))
            template = payload["candidates"][0]
            payload["candidates"] = []
            for index, (brand, url) in enumerate(cases):
                candidate = dict(template)
                candidate.update(
                    {
                        "candidate_id": f"wrong_market_{index}",
                        "brand": brand,
                        "product_name_cn": f"非中国区样例 {brand}",
                        "official_url": url,
                    }
                )
                payload["candidates"].append(candidate)
            path = Path(directory) / "candidate-list.json"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            result = self.run_command(str(VALIDATE_CANDIDATES), str(path), expected=1)
            self.assertEqual(result.stdout.count("official_url is not registered for brand"), len(cases))

    def test_expanded_registry_accepts_major_and_historical_terminal_brands(self) -> None:
        cases = [
            ("apple", "Apple", "https://www.apple.com.cn/iphone/"),
            ("samsung", "三星", "https://www.samsung.com.cn/smartphones/"),
            ("vivo", "vivo", "https://www.vivo.com.cn/vivo/param/example"),
            ("iqoo", "iQOO", "https://www.iqoo.com/cn/products/example"),
            ("oneplus", "一加", "https://www.oneplus.com/cn/example"),
            ("realme", "真我", "https://www.realme.com/cn/realme-example"),
            ("meizu", "魅族", "https://detail.meizu.com/example.html"),
            ("nubia", "努比亚", "https://www.nubia.com/cn/example"),
            ("redmagic", "红魔", "https://shop.nubia.com/product/detail/s/example"),
            ("motorola", "联想moto", "https://item.lenovo.com.cn/product/example.html"),
            ("zte", "中兴", "https://www.zte.com.cn/china/product/example.html"),
            ("moonix", "心眸科技(Moonix)", "https://moonix.cn/"),
            ("lawaken", "李未可", "https://www.lawaken.com/"),
            ("okii", "小天才", "https://www.okii.com/html/mobile/products/example.html"),
            ("xiaodu", "小度(百度)", "https://xiaodu.baidu.com/example"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate-list.json"
            payload = json.loads((DEMO / "candidate-list.json").read_text(encoding="utf-8"))
            template = payload["candidates"][0]
            payload["candidates"] = []
            for suffix, brand, url in cases:
                candidate = dict(template)
                candidate.update(
                    {
                        "candidate_id": f"verified_{suffix}",
                        "brand": brand,
                        "product_name_cn": f"核验样例 {brand}",
                        "official_url": url,
                    }
                )
                payload["candidates"].append(candidate)
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            result = self.run_command(str(VALIDATE_CANDIDATES), str(path), "--json")
            validation = json.loads(result.stdout)
            self.assertEqual(validation["formal_count"], len(cases))
            self.assertEqual(validation["errors"], [])
            self.assertEqual(validation["warnings"], [])

    def test_stale_candidate_approval_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_dir = self.copy_demo_sources(directory)
            self.run_command(str(WORKFLOW), "approve", "--run-dir", str(run_dir), "--all-formal", "--reviewer", "test")
            candidates = json.loads((run_dir / "candidate-list.json").read_text(encoding="utf-8"))
            candidates["candidates"][0]["notes"] = "changed after approval"
            (run_dir / "candidate-list.json").write_text(json.dumps(candidates), encoding="utf-8")
            result = self.run_command(
                str(VALIDATE_BASICS),
                str(run_dir / "terminal-basic.json"),
                str(run_dir / "field-observations.json"),
                "--approval",
                str(run_dir / "candidate-approval.json"),
                "--candidate-list",
                str(run_dir / "candidate-list.json"),
                "--output",
                str(run_dir / "validation.json"),
                expected=1,
            )
            self.assertIn("STALE_APPROVAL", result.stdout)

    def test_approval_requires_named_reviewer(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_dir = self.copy_demo_sources(directory)
            result = self.run_command(
                str(WORKFLOW),
                "approve",
                "--run-dir",
                str(run_dir),
                "--all-formal",
                "--reviewer",
                "",
                expected=1,
            )
            self.assertIn("non-empty reviewer", result.stderr)

    def test_basic_validation_rejects_forged_approval_scope(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_dir = self.copy_demo_sources(directory)
            self.run_command(str(WORKFLOW), "approve", "--run-dir", str(run_dir), "--all-formal", "--reviewer", "test")
            approval = json.loads((run_dir / "candidate-approval.json").read_text(encoding="utf-8"))
            approval.update(
                {
                    "approved_candidate_ids": ["rogue_not_in_candidate_pool"],
                    "rejected_candidate_ids": [],
                    "reviewer": "",
                    "approved_at": "",
                }
            )
            (run_dir / "candidate-approval.json").write_text(json.dumps(approval), encoding="utf-8")
            basic = json.loads((run_dir / "terminal-basic.json").read_text(encoding="utf-8"))
            basic["records"][0]["product_id"] = "rogue_not_in_candidate_pool"
            (run_dir / "terminal-basic.json").write_text(json.dumps(basic), encoding="utf-8")
            observations = json.loads((run_dir / "field-observations.json").read_text(encoding="utf-8"))
            for item in observations["observations"]:
                item["product_id"] = "rogue_not_in_candidate_pool"
            (run_dir / "field-observations.json").write_text(json.dumps(observations), encoding="utf-8")
            result = self.run_command(
                str(VALIDATE_BASICS),
                str(run_dir / "terminal-basic.json"),
                str(run_dir / "field-observations.json"),
                "--approval",
                str(run_dir / "candidate-approval.json"),
                "--candidate-list",
                str(run_dir / "candidate-list.json"),
                "--output",
                str(run_dir / "validation.json"),
                expected=1,
            )
            self.assertIn("INVALID_APPROVAL_SCOPE", result.stdout)
            self.assertIn("MISSING_REVIEWER", result.stdout)
            self.assertIn("INVALID_APPROVED_AT", result.stdout)
            self.assertIn("INVALID_APPROVAL_ID", result.stdout)

    def test_confirmed_high_risk_fields_require_matching_supports_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_dir = self.copy_demo_sources(directory)
            self.run_command(str(WORKFLOW), "approve", "--run-dir", str(run_dir), "--all-formal", "--reviewer", "test")
            observations = json.loads((run_dir / "field-observations.json").read_text(encoding="utf-8"))
            observations["observations"] = [
                {
                    "product_id": "demo_phone_cn",
                    "field_key": "wireless_charging_w",
                    "value": None,
                    "source_url": "https://not-official.example/spec",
                    "source_type": "official_product_page",
                    "retrieved_at": "2026-08-01T10:30:00+08:00",
                    "status": "supports",
                    "note": "does not support populated facts",
                }
            ]
            (run_dir / "field-observations.json").write_text(json.dumps(observations), encoding="utf-8")
            result = self.run_command(
                str(VALIDATE_BASICS),
                str(run_dir / "terminal-basic.json"),
                str(run_dir / "field-observations.json"),
                "--approval",
                str(run_dir / "candidate-approval.json"),
                "--candidate-list",
                str(run_dir / "candidate-list.json"),
                "--output",
                str(run_dir / "validation.json"),
                expected=1,
            )
            self.assertIn("NO_OFFICIAL_EVIDENCE", result.stdout)
            self.assertIn("EVIDENCE_GAP", result.stdout)

    def test_basic_rejects_fake_official_domain_for_registered_brand(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_dir = self.copy_demo_sources(directory)
            self.run_command(str(WORKFLOW), "approve", "--run-dir", str(run_dir), "--all-formal", "--reviewer", "test")
            basic = json.loads((run_dir / "terminal-basic.json").read_text(encoding="utf-8"))
            basic["records"][0]["brand"] = "OPPO"
            (run_dir / "terminal-basic.json").write_text(json.dumps(basic), encoding="utf-8")
            result = self.run_command(
                str(VALIDATE_BASICS),
                str(run_dir / "terminal-basic.json"),
                str(run_dir / "field-observations.json"),
                "--approval",
                str(run_dir / "candidate-approval.json"),
                "--candidate-list",
                str(run_dir / "candidate-list.json"),
                "--output",
                str(run_dir / "validation.json"),
                expected=1,
            )
            self.assertIn("UNREGISTERED_OFFICIAL_DOMAIN", result.stdout)

    def test_export_requires_current_valid_validation_and_keeps_template(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_dir = self.copy_demo_sources(directory)
            self.approve_and_validate(run_dir)
            output = self.export_run(run_dir)
            with zipfile.ZipFile(output) as workbook:
                self.assertIn("xl/worksheets/sheet6.xml", workbook.namelist())
                main_sheet = workbook.read("xl/worksheets/sheet2.xml").decode("utf-8")
                review_sheet = workbook.read("xl/worksheets/sheet5.xml").decode("utf-8")
                table = workbook.read("xl/tables/table1.xml").decode("utf-8")
                review_table = workbook.read("xl/tables/table3.xml").decode("utf-8")
                self.assertIn("demo_phone_cn", main_sheet)
                self.assertIn('ref="A1:AS4"', main_sheet)
                self.assertIn('xSplit="3" ySplit="3"', main_sheet)
                self.assertIn('ref="A3:AS4"', table)
                self.assertNotIn("sample_phone_cn", review_sheet)
                self.assertIn('ref="A1:J8"', review_sheet)
                self.assertIn('xSplit="2" ySplit="7"', review_sheet)
                self.assertIn('ref="A7:J8"', review_table)
            manifest = json.loads((run_dir / "export-manifest.json").read_text(encoding="utf-8"))
            state = json.loads((run_dir / "run-state.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["status"], "exported")
            self.assertEqual(state["phase"], "exported")

            basic = json.loads((run_dir / "terminal-basic.json").read_text(encoding="utf-8"))
            basic["records"][0]["brand"] = "changed after validation"
            (run_dir / "terminal-basic.json").write_text(json.dumps(basic), encoding="utf-8")
            stale = self.run_command(
                str(EXPORT),
                str(run_dir / "terminal-basic.json"),
                "--validation",
                str(run_dir / "validation.json"),
                "--output",
                str(run_dir / "output/stale.xlsx"),
                expected=1,
            )
            self.assertIn("changed after validation", stale.stderr)

    def test_status_reports_stale_and_invalid_artifacts_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_dir = self.copy_demo_sources(directory)
            self.approve_and_validate(run_dir)
            self.export_run(run_dir)
            ready = json.loads(self.run_command(str(WORKFLOW), "status", "--run-dir", str(run_dir)).stdout)
            self.assertEqual(ready["readiness"], "ready")

            candidate_path = run_dir / "candidate-list.json"
            hidden_candidate_path = run_dir / "candidate-list.hidden"
            candidate_path.rename(hidden_candidate_path)
            missing = json.loads(self.run_command(str(WORKFLOW), "status", "--run-dir", str(run_dir)).stdout)
            self.assertIn("candidate-list.json", missing["missing_files"])
            self.assertIn("最早缺失环节", missing["next_action_cn"])
            hidden_candidate_path.rename(candidate_path)

            original_basic = (run_dir / "terminal-basic.json").read_bytes()
            basic = json.loads(original_basic)
            basic["records"][0]["brand"] = "changed after export"
            (run_dir / "terminal-basic.json").write_text(json.dumps(basic), encoding="utf-8")
            stale = json.loads(self.run_command(str(WORKFLOW), "status", "--run-dir", str(run_dir)).stdout)
            stale_codes = {item["code"] for item in stale["blocking_issues"]}
            self.assertEqual(stale["readiness"], "blocked")
            self.assertIn("STALE_VALIDATION", stale_codes)
            self.assertIn("STALE_EXPORT", stale_codes)
            self.assertIn("重新校验", stale["next_action_cn"])
            strict = json.loads(
                self.run_command(
                    str(WORKFLOW), "status", "--run-dir", str(run_dir), "--strict", expected=1
                ).stdout
            )
            self.assertEqual(strict["readiness"], "blocked")

            (run_dir / "terminal-basic.json").write_bytes(original_basic)
            (run_dir / "validation.json").write_text("{broken", encoding="utf-8")
            invalid = json.loads(self.run_command(str(WORKFLOW), "status", "--run-dir", str(run_dir)).stdout)
            self.assertIn("INVALID_JSON", {item["code"] for item in invalid["blocking_issues"]})
            readable = self.run_command(str(WORKFLOW), "status", "--run-dir", str(run_dir), "--human").stdout
            self.assertIn("就绪状态：已阻断", readable)
            self.assertIn("问题：[INVALID_JSON]", readable)
            self.assertIn("停止继续运行", readable)

    def test_draft_required_blanks_are_visible_warnings_not_fabrication_pressure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_dir = self.copy_demo_sources(directory)
            self.run_command(
                str(WORKFLOW), "approve", "--run-dir", str(run_dir), "--all-formal", "--reviewer", "test"
            )
            required_blanks = {"height_mm", "wifi_version", "bluetooth_version", "nfc_support"}
            basics = json.loads((run_dir / "terminal-basic.json").read_text(encoding="utf-8"))
            record = basics["records"][0]
            record["data_status"] = "draft"
            for field in required_blanks:
                record[field] = None
            record["missing_fields"] = ",".join(
                sorted(key for key, value in record.items() if key != "missing_fields" and (value is None or value == ""))
            )
            (run_dir / "terminal-basic.json").write_text(
                json.dumps(basics, ensure_ascii=False), encoding="utf-8"
            )
            observations = json.loads((run_dir / "field-observations.json").read_text(encoding="utf-8"))
            observations["observations"] = [
                item for item in observations["observations"] if item.get("field_key") not in required_blanks
            ]
            (run_dir / "field-observations.json").write_text(
                json.dumps(observations, ensure_ascii=False), encoding="utf-8"
            )
            result = self.run_command(
                str(VALIDATE_BASICS),
                str(run_dir / "terminal-basic.json"),
                str(run_dir / "field-observations.json"),
                "--approval",
                str(run_dir / "candidate-approval.json"),
                "--candidate-list",
                str(run_dir / "candidate-list.json"),
                "--output",
                str(run_dir / "validation.json"),
            )
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "valid")
            self.assertEqual(payload["warning_count"], 4)
            self.assertTrue(all(issue["code"] == "REQUIRED_UNDISCLOSED" for issue in payload["warnings"]))

    def test_q3_voting_rounds_validate_and_consolidate(self) -> None:
        demo = ROOT / "examples/q3-voting-demo"
        round_paths = [demo / name / "voting-result.json" for name in ["round-1", "round-2", "round-3"]]
        for path in round_paths:
            self.run_command(str(VALIDATE_VOTING), str(path))
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "ranking.json"
            self.run_command(str(CONSOLIDATE_VOTING), *(str(path) for path in round_paths), "--output", str(output))
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(len(payload["results"]), 18)
            self.assertEqual(payload["results"][0]["models"][0], "小天才电话手表 Z7 Pro")
            self.assertAlmostEqual(payload["results"][0]["weighted_score"], 86.392)
            self.assertEqual(len(payload["round_sha256"]), 3)

    def test_voting_validator_rejects_empty_models_and_status_promotion(self) -> None:
        template = json.loads(
            (ROOT / ".workbuddy/skills/quarterly-highlight-voting/assets/templates/voting-result.json").read_text(
                encoding="utf-8"
            )
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid-voting.json"
            template["results"][0]["models"] = []
            template["results"][0]["final_status"] = "recommended"
            template["summary"]["recommended_count"] = 1
            template["summary"]["human_review_count"] = 0
            path.write_text(json.dumps(template), encoding="utf-8")
            result = self.run_command(str(VALIDATE_VOTING), str(path), expected=1)
            self.assertIn("models must be a non-empty array", result.stdout)
            self.assertIn("cannot be higher than default_tier", result.stdout)

    def test_start_voting_requires_exported_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            self.write_state(run_dir, "missing", "approved")
            result = self.run_command(
                str(WORKFLOW),
                "start-voting",
                "--run-dir",
                str(run_dir),
                "--quarter",
                "2026Q3",
                "--cutoff",
                "2026-07-24",
                expected=1,
            )
            self.assertIn("Cannot start voting", result.stderr)

    def test_start_voting_rejects_changed_or_invalid_stage2(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_dir = self.copy_demo_sources(directory)
            self.approve_and_validate(run_dir)
            self.export_run(run_dir)

            validation = json.loads((run_dir / "validation.json").read_text(encoding="utf-8"))
            validation["status"] = "invalid"
            validation["error_count"] = 1
            validation["errors"] = [{"code": "TEST", "message": "tampered"}]
            (run_dir / "validation.json").write_text(json.dumps(validation), encoding="utf-8")
            invalid = self.run_command(
                str(WORKFLOW),
                "start-voting",
                "--run-dir",
                str(run_dir),
                "--quarter",
                "2026Q3",
                "--cutoff",
                "2026-09-30",
                expected=1,
            )
            self.assertIn("status=valid", invalid.stderr)

    def test_voting_candidate_pool_must_reference_this_runs_basic_records(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_dir = self.copy_demo_sources(directory)
            self.approve_and_validate(run_dir)
            self.export_run(run_dir)
            self.run_command(
                str(WORKFLOW),
                "start-voting",
                "--run-dir",
                str(run_dir),
                "--quarter",
                "2026Q3",
                "--cutoff",
                "2026-07-24",
            )
            request = json.loads((run_dir / "voting/voting-request.json").read_text(encoding="utf-8"))
            candidate_input = {
                "contract_version": "1.0",
                "run_id": request["run_id"],
                "quarter": request["quarter"],
                "cutoff_date": request["cutoff_date"],
                "input_sha256": request["input_sha256"],
                "candidates": [{"candidate_id": "foreign", "product_id": "foreign_phone", "model": "外部机型"}],
            }
            (run_dir / "voting/candidate-input.json").write_text(json.dumps(candidate_input), encoding="utf-8")
            result_path = run_dir / "voting/round-1/voting-result.json"
            shutil.copy2(ROOT / "examples/q3-voting-demo/round-1/voting-result.json", result_path)
            approval = {
                "contract_version": "1.0",
                "run_id": request["run_id"],
                "quarter": request["quarter"],
                "ranking_sha256": hashlib.sha256(result_path.read_bytes()).hexdigest(),
                "status": "awaiting_human_approval",
                "decisions": [],
                "reviewer": None,
                "reviewed_at": None,
            }
            (run_dir / "voting/human-approval.json").write_text(json.dumps(approval), encoding="utf-8")
            rejected = self.run_command(
                str(WORKFLOW), "await-voting-approval", "--run-dir", str(run_dir), expected=1
            )
            self.assertIn("not in this run's Basic records", rejected.stderr)

    def test_voting_requires_bound_ranking_and_named_human_completion(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_dir = self.copy_demo_sources(directory)
            self.approve_and_validate(run_dir)
            self.export_run(run_dir)
            self.run_command(
                str(WORKFLOW),
                "start-voting",
                "--run-dir",
                str(run_dir),
                "--quarter",
                "2026Q3",
                "--cutoff",
                "2026-07-24",
            )
            status = json.loads(
                self.run_command(str(WORKFLOW), "status", "--run-dir", str(run_dir)).stdout
            )
            self.assertIn("voting/round-1/voting-result.json", status["files"])
            self.assertIn("voting/candidate-input.json", status["missing_files"])
            readable = self.run_command(
                str(WORKFLOW), "status", "--run-dir", str(run_dir), "--human"
            ).stdout
            self.assertIn("阶段：voting", readable)
            self.assertIn("下一步：", readable)
            result_path = run_dir / "voting/round-1/voting-result.json"
            run_id = json.loads((run_dir / "collection-request.json").read_text(encoding="utf-8"))["run_id"]
            candidate_input = {
                "contract_version": "1.0",
                "run_id": run_id,
                "quarter": "2026Q3",
                "cutoff_date": "2026-07-24",
                "input_sha256": {
                    "terminal_basic": hashlib.sha256((run_dir / "terminal-basic.json").read_bytes()).hexdigest(),
                    "field_observations": hashlib.sha256((run_dir / "field-observations.json").read_bytes()).hexdigest(),
                    "export_manifest": hashlib.sha256((run_dir / "export-manifest.json").read_bytes()).hexdigest(),
                },
                "candidates": [
                    {
                        "candidate_id": "2026q3-demo-01",
                        "product_id": "demo_phone_cn",
                        "brand": "示例品牌",
                        "model": "示例手机",
                        "launch_date": "2026-07-20",
                        "price_range_cny": {"min": 3999, "max": 3999},
                        "raw_selling_points": ["示例原始卖点"],
                        "sources": [],
                        "previous_generation_comparison": None,
                        "same_price_competitor_comparison": None,
                        "nominations": [],
                    }
                ],
            }
            candidate_input_path = run_dir / "voting/candidate-input.json"
            candidate_input_path.write_text(json.dumps(candidate_input, ensure_ascii=False), encoding="utf-8")
            result_payload = json.loads(
                (ROOT / ".workbuddy/skills/quarterly-highlight-voting/assets/templates/voting-result.json").read_text(
                    encoding="utf-8"
                )
            )
            result_payload.update(
                {
                    "run_id": run_id,
                    "round_number": 1,
                    "cutoff_date": "2026-07-24",
                    "candidate_input_sha256": hashlib.sha256(candidate_input_path.read_bytes()).hexdigest(),
                }
            )
            result_payload["results"][0]["models"] = ["示例手机"]
            result_path.write_text(json.dumps(result_payload, ensure_ascii=False), encoding="utf-8")
            approval_path = run_dir / "voting/human-approval.json"
            self.run_command(str(WORKFLOW), "prepare-voting-approval", "--run-dir", str(run_dir))
            approval = json.loads(approval_path.read_text(encoding="utf-8"))
            self.run_command(str(WORKFLOW), "await-voting-approval", "--run-dir", str(run_dir))

            rejected = self.run_command(str(WORKFLOW), "complete", "--run-dir", str(run_dir), expected=1)
            self.assertIn("status must be approved", rejected.stderr)
            original_ranking = result_path.read_bytes()
            result_path.write_bytes(original_ranking + b"\n")
            changed = self.run_command(str(WORKFLOW), "complete", "--run-dir", str(run_dir), expected=1)
            self.assertIn("ranking changed", changed.stderr)
            result_path.write_bytes(original_ranking)
            original_basic = (run_dir / "terminal-basic.json").read_bytes()
            basic = json.loads(original_basic)
            basic["records"][0]["brand"] = "changed after human gate"
            (run_dir / "terminal-basic.json").write_text(json.dumps(basic), encoding="utf-8")
            upstream_changed = self.run_command(str(WORKFLOW), "complete", "--run-dir", str(run_dir), expected=1)
            self.assertIn("Voting input changed", upstream_changed.stderr)
            (run_dir / "terminal-basic.json").write_bytes(original_basic)
            original_candidate_input = candidate_input_path.read_bytes()
            changed_candidate_input = json.loads(original_candidate_input)
            changed_candidate_input["candidates"][0]["raw_selling_points"] = ["changed after human gate"]
            candidate_input_path.write_text(json.dumps(changed_candidate_input), encoding="utf-8")
            stale_status = json.loads(
                self.run_command(str(WORKFLOW), "status", "--run-dir", str(run_dir)).stdout
            )
            self.assertIn(
                "STALE_VOTING_RESULT",
                {item["code"] for item in stale_status["blocking_issues"]},
            )
            candidate_changed = self.run_command(str(WORKFLOW), "complete", "--run-dir", str(run_dir), expected=1)
            self.assertIn("candidate-input.json changed", candidate_changed.stderr)
            candidate_input_path.write_bytes(original_candidate_input)
            approval.update({"status": "approved", "reviewer": "human", "reviewed_at": "2026-08-12T12:00:00+08:00"})
            for item in approval["decisions"]:
                item["human_decision"] = "rejected"
                item["reason"] = "人工复核后同意系统建议"
            approval["decisions"][0]["human_decision"] = "banana"
            approval_path.write_text(json.dumps(approval), encoding="utf-8")
            invalid_decision = self.run_command(str(WORKFLOW), "complete", "--run-dir", str(run_dir), expected=1)
            self.assertIn("Human decisions are incomplete", invalid_decision.stderr)
            approval.update({"status": "awaiting_human_approval", "reviewer": None, "reviewed_at": None})
            for item in approval["decisions"]:
                item["human_decision"] = None
                item["reason"] = None
            approval_path.write_text(json.dumps(approval), encoding="utf-8")
            for item in approval["decisions"]:
                self.run_command(
                    str(WORKFLOW),
                    "set-voting-decision",
                    "--run-dir",
                    str(run_dir),
                    "--highlight-id",
                    item["highlight_id"],
                    "--decision",
                    "rejected",
                    "--reason",
                    "人工复核后同意系统建议",
                )
            self.run_command(
                str(WORKFLOW), "finalize-voting-approval", "--run-dir", str(run_dir), "--reviewer", "human"
            )
            self.run_command(str(WORKFLOW), "complete", "--run-dir", str(run_dir))
            state = json.loads((run_dir / "run-state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["phase"], "completed")


if __name__ == "__main__":
    unittest.main()
