---
name: quarterly-highlight-voting
description: Use when extracting, merging, scoring, voting on, or reviewing quarterly mobile smart-terminal product highlights, especially for Q1/Q2/Q3/Q4 hotspot nominations, mixed-quality evidence, multi-role evaluation, and historical-quarter replay.
---

# 季度亮点智能投票

## Overview

把“多人提报”转成有证据、可比较、可复核的季度候选亮点。票数只表示共识，事实证据决定准入，最终结论必须由人工确认。

## 执行流程

1. 只在 Basic 数据已经完成有效校验和 Excel 导出后启动。要求同一运行目录存在未失效的 `export-manifest.json`，再读取 `terminal-basic.json`、`field-observations.json`、人工提报和季度上下文；不要直接从候选发现结果跳到投票。
2. 创建 `voting/` 子目录，按 [workflow-contract.md](references/workflow-contract.md) 保存请求、候选、每轮结果、汇总和人工确认。使用 [voting-request.json](assets/templates/voting-request.json) 与 [candidate-input.json](assets/templates/candidate-input.json) 统一输入；每个候选的 `product_id` 和 `model` 必须回到本次 Basic 记录，缺失值保留 `null`，不要猜测。
3. 给每条来源标记 `official`、`trusted_secondary` 或 `unverified`。官方产品页、官方商城、官方发布材料用于确认事实；媒体和人工提报只用于发现线索或补充反馈。
4. 将卖点拆成原子亮点：一个技术机制对应一个用户价值。同义表述合并，不同用户问题或技术路线拆开。
5. 读取 [q1-q2-calibration.md](references/q1-q2-calibration.md)，为每项标记 `new`、`evolved`、`continued` 或 `repeated`，说明相较历史季度的新变化。
6. 按 [scoring-rubric.md](references/scoring-rubric.md) 完成七维规则评分。
7. 让消费者、行业管理、终端企业、供应链技术、报告编辑五个角色独立投票。每个角色输出分数、理由、风险；不要先协商统一结论。
8. 计算 `综合分 = 规则评分 × 60% + 五角色平均分 × 40%`，再执行证据门槛和人工复核规则。
9. 按 [output-schema.md](references/output-schema.md) 输出候选清单、角色明细、推荐层级、风险和待核问题。优先复制 [voting-result.json](assets/templates/voting-result.json) 与 [hotspot-summary.md](assets/templates/hotspot-summary.md)。
10. 默认执行一轮；需要稳定性验证时执行三轮，第三轮必须盲选，不读取前两轮角色分数。每轮结果写入相同的 `run_id`、正确的 `round_number` 和 `candidate_input_sha256`，再运行 `scripts/validate_voting.py`；三轮结束后运行 `scripts/consolidate_rounds.py`。
11. 由总流程运行 `prepare-voting-approval` 生成 [human-approval.json](assets/templates/human-approval.json)，自动将 `ranking_sha256` 绑定到当前一轮结果或三轮总榜；再进入 `await-voting-approval` 并暂停。系统推荐不得直接写成最终季度结论。

## 硬性规则

- 没有官方证据的候选项不得进入“建议入选”。
- 仅有参数提升、营销命名或高提名次数，不得直接认定为亮点。
- 横向同价位差异和纵向代际新增至少满足一项；两项都缺失时最高为“观察”。
- “首个、唯一、领先、销量、激活量、好评率、播放量”必须有与主张匹配的原始证据。
- 数值冲突、季度边界不清、比较基准缺失、角色分差超过 30 分或合并范围影响排序时，强制标记“待人工复核”。
- 单人提报不能因热度直接入选；若创新和证据强，可进入“观察”或“待人工复核”。
- 合格候选不足时输出“待补位”，不要用低质量候选凑数。
- 始终保留人工最终决定和改判原因，作为下一季度回放数据。

## 快速检查

输出前确认：来源分级完成、同义项已合并、历史关系已标注、七维评分齐全、五角色均有独立理由、硬性复核已执行、人工确认字段未遗漏。

验证命令：

```bash
python3 .workbuddy/skills/quarterly-highlight-voting/scripts/validate_voting.py voting/round-1/voting-result.json
python3 .workbuddy/skills/quarterly-highlight-voting/scripts/consolidate_rounds.py \
  voting/round-1/voting-result.json voting/round-2/voting-result.json voting/round-3/voting-result.json \
  --output voting/consolidated-ranking.json
```
