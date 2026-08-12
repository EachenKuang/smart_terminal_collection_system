# Excel contract

Required sheet order:

1. 使用说明
2. 终端数据
3. 字段字典
4. 枚举选项
5. 字段复核
6. 品类字段规则

`终端数据` contains 45 columns from `product_id` through `last_verified_at`. The exporter supports at most 200 products per workbook.

`字段复核` accepts optional rows with `product_id`, `product_name`, `field_key`, `field_name`, `current_value`, `agent1`, `agent2`, `agent3`, and `reason`. The final-result formula remains in the workbook.

Blank means undisclosed, unresolved, or not applicable according to the category rule. Do not replace blanks with text placeholders.

Export requires a current `validation.json` with `status=valid` and zero errors. The exporter rejects changed inputs, writes `export-manifest.json`, and advances a managed run from `validated` to `exported`.
