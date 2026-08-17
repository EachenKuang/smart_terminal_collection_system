#!/usr/bin/env python3
"""Export terminal Basic JSON by patching the standard six-sheet workbook."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET


MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS = {"x": MAIN_NS}
ET.register_namespace("x", MAIN_NS)
MAX_RECORDS = 200
FIELD_REVIEW_START = 8
FIELD_REVIEW_END = 207

ENUM_DISPLAY = {
    "category": {
        "smartphone": "smartphone（智能手机）",
        "tablet": "tablet（平板电脑）",
        "watch": "watch（智能手表）",
        "glasses": "glasses（智能眼镜）",
        "earbuds": "earbuds（无线耳机）",
    },
    "form_factor": {
        "bar": "bar（直板）",
        "foldable": "foldable（大折叠）",
        "flip": "flip（小折叠）",
        "watch": "watch（手表）",
        "glasses": "glasses（眼镜）",
        "earbuds": "earbuds（耳机）",
        "tablet": "tablet（平板）",
    },
    "product_status": {
        "announced": "announced（已发布）",
        "released": "released（已上市）",
        "discontinued": "discontinued（已停产）",
    },
    "sales_status": {
        "pre_order": "pre_order（预售）",
        "on_sale": "on_sale（在售）",
        "sold_out": "sold_out（售罄）",
        "discontinued": "discontinued（已停售）",
    },
    "data_status": {
        "confirmed": "confirmed（已确认）",
        "draft": "draft（草稿）",
        "needs_review": "needs_review（待复核）",
        "archived": "archived（已归档）",
    },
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


def manifest_path_value(path: Path, run_dir: Path) -> str:
    try:
        return str(path.resolve().relative_to(run_dir.resolve()))
    except ValueError:
        return str(path.resolve())


def qname(local: str) -> str:
    return f"{{{MAIN_NS}}}{local}"


def column_letters(number: int) -> str:
    result = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        result = chr(65 + remainder) + result
    return result


def cell_value(cell: ET.Element) -> str:
    node = cell.find("x:v", NS)
    return node.text if node is not None and node.text is not None else ""


def read_field_contract(sheet_xml: bytes) -> list[dict[str, str]]:
    root = ET.fromstring(sheet_xml)
    fields: list[dict[str, str]] = []
    for row in root.findall(".//x:row", NS):
        values = [cell_value(cell) for cell in row.findall("x:c", NS)]
        if len(values) >= 5 and values[0].isdigit() and values[1]:
            fields.append({"key": values[1], "column": values[2], "type": values[4]})
    if len(fields) != 45:
        raise SystemExit(f"Expected 45 fields in template dictionary, found {len(fields)}")
    return fields


def row_by_number(root: ET.Element, number: int) -> ET.Element:
    row = root.find(f".//x:row[@r='{number}']", NS)
    if row is None:
        sheet_data = root.find("x:sheetData", NS)
        if sheet_data is None:
            raise SystemExit("Template worksheet has no sheetData")
        row = ET.SubElement(sheet_data, qname("row"), {"r": str(number)})
    return row


def cell_by_reference(row: ET.Element, reference: str) -> ET.Element:
    cell = row.find(f"x:c[@r='{reference}']", NS)
    if cell is None:
        cell = ET.SubElement(row, qname("c"), {"r": reference})
    return cell


def clear_cell(cell: ET.Element, preserve_formula: bool = False) -> None:
    for child in list(cell):
        if preserve_formula and child.tag == qname("f"):
            continue
        cell.remove(child)
    if not preserve_formula:
        cell.attrib.pop("t", None)


def excel_serial(value: str) -> int:
    parsed = date.fromisoformat(value)
    return (parsed - date(1899, 12, 30)).days


def enum_display(key: str, value: Any) -> Any:
    if not isinstance(value, str) or "（" in value:
        return value
    return ENUM_DISPLAY.get(key, {}).get(value, value)


def set_cell(cell: ET.Element, value: Any, data_type: str = "TEXT", field_key: str = "") -> None:
    clear_cell(cell)
    if value is None or value == "":
        return
    value = enum_display(field_key, value)
    if data_type == "DATE":
        cell.attrib["t"] = "n"
        node = ET.SubElement(cell, qname("v"))
        node.text = str(excel_serial(str(value)))
    elif data_type in {"INTEGER", "REAL", "BOOLEAN"}:
        cell.attrib["t"] = "n"
        node = ET.SubElement(cell, qname("v"))
        if isinstance(value, bool):
            value = int(value)
        node.text = str(value)
    else:
        cell.attrib["t"] = "str"
        node = ET.SubElement(cell, qname("v"))
        node.text = str(value)


def update_range_suffix(value: str, last_row: int) -> str:
    match = re.fullmatch(r"([A-Z]+)(\d+):([A-Z]+)(\d+)", value)
    if not match:
        return value
    return f"{match.group(1)}{match.group(2)}:{match.group(3)}{last_row}"


def trim_sheet_rows(root: ET.Element, last_row: int, last_column: str) -> None:
    sheet_data = root.find("x:sheetData", NS)
    if sheet_data is None:
        raise SystemExit("Template worksheet has no sheetData")
    for row in list(sheet_data.findall("x:row", NS)):
        if int(row.attrib.get("r", "0")) > last_row:
            sheet_data.remove(row)
    dimension = root.find("x:dimension", NS)
    if dimension is None:
        dimension = ET.Element(qname("dimension"))
        root.insert(0, dimension)
    dimension.attrib["ref"] = f"A1:{last_column}{last_row}"
    for validation in root.findall(".//x:dataValidation", NS):
        if "sqref" in validation.attrib:
            validation.attrib["sqref"] = update_range_suffix(validation.attrib["sqref"], last_row)
    for formatting in root.findall(".//x:conditionalFormatting", NS):
        if "sqref" in formatting.attrib:
            formatting.attrib["sqref"] = update_range_suffix(formatting.attrib["sqref"], last_row)


def set_freeze_pane(root: ET.Element, x_split: int, y_split: int, top_left: str) -> None:
    sheet_view = root.find("x:sheetViews/x:sheetView", NS)
    if sheet_view is None:
        return
    for child in list(sheet_view):
        if child.tag in {qname("pane"), qname("selection")}:
            sheet_view.remove(child)
    pane = ET.Element(
        qname("pane"),
        {
            "xSplit": str(x_split),
            "ySplit": str(y_split),
            "topLeftCell": top_left,
            "activePane": "bottomRight",
            "state": "frozen",
        },
    )
    sheet_view.insert(0, pane)
    for active_pane, active_cell in [
        ("topRight", top_left[:1] + "1"),
        ("bottomLeft", "A" + re.search(r"\d+$", top_left).group()),
        ("bottomRight", top_left),
    ]:
        ET.SubElement(
            sheet_view,
            qname("selection"),
            {"pane": active_pane, "activeCell": active_cell, "sqref": active_cell},
        )


def patch_main_sheet(sheet_xml: bytes, records: list[dict[str, Any]], fields: list[dict[str, str]]) -> bytes:
    root = ET.fromstring(sheet_xml)
    last_row = max(4, 3 + len(records))
    for row_number in range(4, last_row + 1):
        row = row_by_number(root, row_number)
        for column_number in range(1, 46):
            reference = f"{column_letters(column_number)}{row_number}"
            clear_cell(cell_by_reference(row, reference))

    for offset, record in enumerate(records, start=4):
        row = row_by_number(root, offset)
        for column_number, field in enumerate(fields, start=1):
            reference = f"{column_letters(column_number)}{offset}"
            set_cell(cell_by_reference(row, reference), record.get(field["key"]), field["type"], field["key"])

    trim_sheet_rows(root, last_row, "AS")
    set_freeze_pane(root, 3, 3, "D4")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def patch_review_sheet(sheet_xml: bytes, review_tasks: list[dict[str, Any]]) -> bytes:
    if len(review_tasks) > FIELD_REVIEW_END - FIELD_REVIEW_START + 1:
        raise SystemExit("field-reviews.json exceeds the 200-row template capacity")
    root = ET.fromstring(sheet_xml)
    last_row = max(FIELD_REVIEW_START, FIELD_REVIEW_START - 1 + len(review_tasks))
    for row_number in range(FIELD_REVIEW_START, last_row + 1):
        row = row_by_number(root, row_number)
        for column in ["A", "B", "C", "D", "E", "F", "G", "H", "J"]:
            clear_cell(cell_by_reference(row, f"{column}{row_number}"))
        formula_cell = cell_by_reference(row, f"I{row_number}")
        value = formula_cell.find("x:v", NS)
        if value is not None:
            formula_cell.remove(value)

    keys = ["product_id", "product_name", "field_key", "field_name", "current_value", "agent1", "agent2", "agent3", "reason"]
    columns = ["A", "B", "C", "D", "E", "F", "G", "H", "J"]
    for row_number, task in enumerate(review_tasks, start=FIELD_REVIEW_START):
        row = row_by_number(root, row_number)
        for key, column in zip(keys, columns):
            value = task.get(key)
            value_type = "REAL" if key == "current_value" and isinstance(value, (int, float)) else "TEXT"
            set_cell(cell_by_reference(row, f"{column}{row_number}"), value, value_type)

        votes = [task.get("agent1"), task.get("agent2"), task.get("agent3")]
        if not task.get("product_id") or not task.get("field_key"):
            final_result = ""
        elif any(value in {None, ""} for value in votes):
            final_result = "待复核"
        elif all(value == "通过" for value in votes):
            final_result = "通过"
        else:
            final_result = "不通过"
        formula_cell = cell_by_reference(row, f"I{row_number}")
        formula_cell.attrib["t"] = "str"
        cached = formula_cell.find("x:v", NS)
        if cached is None:
            cached = ET.SubElement(formula_cell, qname("v"))
        cached.text = final_result

    final_results = []
    for task in review_tasks:
        votes = [task.get("agent1"), task.get("agent2"), task.get("agent3")]
        if not task.get("product_id") or not task.get("field_key"):
            final_results.append("")
        elif any(value in {None, ""} for value in votes):
            final_results.append("待复核")
        elif all(value == "通过" for value in votes):
            final_results.append("通过")
        else:
            final_results.append("不通过")
    summary_values = {
        "B4": len(review_tasks),
        "D4": final_results.count("通过"),
        "F4": final_results.count("不通过"),
        "H4": final_results.count("待复核"),
    }
    for reference, summary_value in summary_values.items():
        cell = cell_by_reference(row_by_number(root, 4), reference)
        cell.attrib["t"] = "n"
        cached = cell.find("x:v", NS)
        if cached is None:
            cached = ET.SubElement(cell, qname("v"))
        cached.text = str(summary_value)
    for formula in root.findall(".//x:row[@r='4']/x:c/x:f", NS):
        if formula.text:
            formula.text = formula.text.replace("$207", f"${last_row}")
    trim_sheet_rows(root, last_row, "J")
    set_freeze_pane(root, 2, 7, "C8")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def patch_table(table_xml: bytes, last_row: int) -> bytes:
    root = ET.fromstring(table_xml)
    reference = f"A3:AS{last_row}"
    root.attrib["ref"] = reference
    auto_filter = root.find("x:autoFilter", NS)
    if auto_filter is not None:
        auto_filter.attrib["ref"] = reference
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def patch_review_table(table_xml: bytes, last_row: int) -> bytes:
    root = ET.fromstring(table_xml)
    reference = f"A7:J{last_row}"
    root.attrib["ref"] = reference
    auto_filter = root.find("x:autoFilter", NS)
    if auto_filter is not None:
        auto_filter.attrib["ref"] = reference
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def patch_workbook(workbook_xml: bytes) -> bytes:
    root = ET.fromstring(workbook_xml)
    calc = root.find("x:calcPr", NS)
    if calc is None:
        calc = ET.SubElement(root, qname("calcPr"))
    calc.attrib.update({"calcMode": "auto", "fullCalcOnLoad": "1", "forceFullCalc": "1"})
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def main() -> int:
    if sys.version_info < (3, 9):
        raise SystemExit("Python 3.9 or newer is required for deterministic Excel export")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("basic", type=Path, help="terminal-basic.json")
    parser.add_argument("--reviews", type=Path, help="Optional field-reviews.json")
    parser.add_argument("--validation", type=Path, required=True, help="Current validation.json with status=valid")
    parser.add_argument(
        "--template",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "assets" / "cn_terminal_basic_template.xlsx",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, help="Defaults to export-manifest.json beside terminal-basic.json")
    args = parser.parse_args()

    payload = load_json(args.basic)
    records = payload.get("records", [])
    if not isinstance(records, list):
        raise SystemExit("terminal-basic.json records must be a list")
    if len(records) > MAX_RECORDS:
        raise SystemExit(f"A workbook supports at most {MAX_RECORDS} products")
    validation = load_json(args.validation)
    if validation.get("status") != "valid" or validation.get("error_count", len(validation.get("errors", []))) != 0:
        raise SystemExit("Refusing export: validation.json must have status=valid and zero errors")
    if validation.get("run_id") != payload.get("run_id"):
        raise SystemExit("Refusing export: validation.json run_id does not match terminal-basic.json")
    validation_inputs = validation.get("input_sha256") or {}
    if validation_inputs.get("terminal_basic") != file_hash(args.basic):
        raise SystemExit("Refusing export: terminal-basic.json changed after validation")
    if validation_inputs.get("template") != file_hash(args.template):
        raise SystemExit("Refusing export: Excel template changed after validation")

    run_dir = args.basic.resolve().parent
    bound_inputs = {
        "field_observations": run_dir / "field-observations.json",
        "candidate_approval": run_dir / "candidate-approval.json",
        "candidate_list": run_dir / "candidate-list.json",
    }
    for name, path in bound_inputs.items():
        expected = validation_inputs.get(name)
        if not path.is_file() or expected != file_hash(path):
            raise SystemExit(f"Refusing export: {path.name} is missing or changed after validation")
    state_path = run_dir / "run-state.json"
    state = load_json(state_path) if state_path.is_file() else None
    if state is not None:
        if state.get("run_id") != payload.get("run_id"):
            raise SystemExit("Refusing export: run-state.json has a different run_id")
        if state.get("phase") not in {"validated", "exported"}:
            raise SystemExit(f"Refusing export from workflow phase {state.get('phase')!r}")
        expected_manifest = run_dir / "export-manifest.json"
        if args.manifest is not None and args.manifest.resolve() != expected_manifest:
            raise SystemExit("Managed runs must write <run-dir>/export-manifest.json")
        try:
            args.output.resolve().relative_to(run_dir)
        except ValueError as exc:
            raise SystemExit("Managed runs must write the Excel file inside the run directory") from exc
    review_tasks = load_json(args.reviews).get("review_tasks", []) if args.reviews else []
    review_last_row = max(FIELD_REVIEW_START, FIELD_REVIEW_START - 1 + len(review_tasks))

    with zipfile.ZipFile(args.template) as source:
        fields = read_field_contract(source.read("xl/worksheets/sheet3.xml"))
        replacements = {
            "xl/worksheets/sheet2.xml": patch_main_sheet(source.read("xl/worksheets/sheet2.xml"), records, fields),
            "xl/worksheets/sheet5.xml": patch_review_sheet(source.read("xl/worksheets/sheet5.xml"), review_tasks),
            "xl/tables/table1.xml": patch_table(source.read("xl/tables/table1.xml"), max(4, 3 + len(records))),
            "xl/tables/table3.xml": patch_review_table(source.read("xl/tables/table3.xml"), review_last_row),
            "xl/workbook.xml": patch_workbook(source.read("xl/workbook.xml")),
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as temporary:
            temporary_path = Path(temporary.name)
        try:
            with zipfile.ZipFile(temporary_path, "w") as target:
                for info in source.infolist():
                    target.writestr(info, replacements.get(info.filename, source.read(info.filename)))
            shutil.move(str(temporary_path), args.output)
        finally:
            if temporary_path.exists():
                temporary_path.unlink()

    manifest_path = args.manifest or run_dir / "export-manifest.json"
    manifest = {
        "contract_version": "1.0",
        "run_id": payload.get("run_id"),
        "status": "exported",
        "exported_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "record_count": len(records),
        "warning_count": validation.get("warning_count", len(validation.get("warnings", []))),
        "artifacts": {
            "terminal_basic": {"path": manifest_path_value(args.basic, run_dir), "sha256": file_hash(args.basic)},
            "field_observations": {
                "path": manifest_path_value(bound_inputs["field_observations"], run_dir),
                "sha256": file_hash(bound_inputs["field_observations"]),
            },
            "candidate_approval": {
                "path": manifest_path_value(bound_inputs["candidate_approval"], run_dir),
                "sha256": file_hash(bound_inputs["candidate_approval"]),
            },
            "candidate_list": {
                "path": manifest_path_value(bound_inputs["candidate_list"], run_dir),
                "sha256": file_hash(bound_inputs["candidate_list"]),
            },
            "validation": {"path": manifest_path_value(args.validation, run_dir), "sha256": file_hash(args.validation)},
            "excel": {"path": manifest_path_value(args.output, run_dir), "sha256": file_hash(args.output)},
            "template": {"path": manifest_path_value(args.template, run_dir), "sha256": file_hash(args.template)},
        },
    }
    write_json(manifest_path, manifest)

    if state is not None:
        state.update(
            {
                "phase": "exported",
                "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "next_action": "Deliver the Excel workbook or explicitly start quarterly highlight voting.",
            }
        )
        write_json(state_path, state)

    print(
        json.dumps(
            {
                "status": "exported",
                "records": len(records),
                "review_tasks": len(review_tasks),
                "warnings": manifest["warning_count"],
                "output": str(args.output.resolve()),
                "manifest": str(manifest_path.resolve()),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
