# 投票运行契约

投票是采集流程的第三阶段，仅在 `terminal-basic.json`、`field-observations.json`、有效的 `validation.json`、标准 Excel 和未失效的 `export-manifest.json` 已生成后启动。

每次运行在原采集目录下新增：

```text
voting/
├── voting-request.json
├── candidate-input.json
├── round-1/
│   ├── voting-result.json
│   └── hotspot-summary.md
├── round-2/                  # 仅稳定性验证需要
├── round-3/                  # 盲选，不读取前两轮角色分数
├── consolidated-ranking.json
└── human-approval.json
```

`voting-request.json` 记录季度、截止日期、运行轮数和宏观上下文文件。产品参数只是上下文的一部分；行业研报、财经信息和市场信号必须与事实数据分开保存，不能覆盖官方产品事实。

`candidate-input.json` 记录本次 Basic、字段证据与导出清单的 SHA-256；每个候选必须用 `product_id` 和 `model` 回到本次 Basic 记录。每轮结果必须记录 `run_id`、`round_number` 与 `candidate_input_sha256`，否则不得进入人工闸门。

一轮适合日常候选推荐；三轮适合版本验收和稳定性验证。三轮默认权重为第一轮30%、第二轮30%、第三轮盲选40%。候选ID必须一致；状态不一致或任一轮缺少官方核验时，汇总结果强制进入人工复核。

`human-approval.json` 必须由总流程的 `prepare-voting-approval` 从当前总榜生成，再用 `set-voting-decision` 逐项记录人工决定和原因，并由 `finalize-voting-approval` 写入具名复核人和时间。人工未确认前，运行状态只能是 `awaiting_human_approval`。
