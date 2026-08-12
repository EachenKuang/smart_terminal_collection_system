---
name: export-terminal-basic-excel
description: Use when validated terminal Basic JSON must be exported to the standard China terminal Excel workbook. Preserves the existing six-sheet template, data types, validations, review formulas, category rules, and delivery naming convention.
---

# Export Terminal Basic Excel

Export only after Basic validation reports zero errors.

## Procedure

1. Read `terminal-basic.json`; optionally read `field-reviews.json` for Agent review rows.
2. Run `scripts/export_excel.py` with the bundled standard template and the current required `validation.json`.
3. Name the output `cn_terminal_basic_<start_date>_to_<end_date>.xlsx`.
4. Reopen or inspect the workbook and confirm:
   - six expected sheets exist;
   - the `终端数据` table contains one row per record and all 45 columns;
   - date and numeric cells keep their types;
   - the sample row in `字段复核` is removed;
   - no formula errors appear.
5. Confirm `export-manifest.json` binds the workbook to the candidate list, approval, Basic data, observations, validation, and template hashes.
6. Report the workbook path, manifest path, record count, and visible warning count.

The exporter patches the supplied template instead of rebuilding formatting from scratch. See [excel-contract.md](references/excel-contract.md).
