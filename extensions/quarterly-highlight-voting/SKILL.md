---
name: quarterly-highlight-voting
description: Use when extracting, merging, scoring, voting on, or reviewing quarterly mobile smart-terminal product highlights, especially for Q1/Q2/Q3/Q4 hotspot nominations, mixed-quality evidence, multi-role evaluation, and historical-quarter replay.
---

# 季度亮点智能投票

## Overview

把“多人提报”转成有证据、可比较、可复核的季度候选亮点。票数只表示共识，事实证据决定准入，最终结论必须由人工确认。

## 执行流程

1. 读取当季候选机型、人工提报和历史季度材料。使用模板 [candidate-input.json](assets/templates/candidate-input.json) 统一字段；缺失值保留 `null`，不要猜测。
2. 给每条来源标记 `official`、`trusted_secondary` 或 `unverified`。官方产品页、官方商城、官方发布材料用于确认事实；媒体和人工提报只用于发现线索或补充反馈。
3. 将卖点拆成原子亮点：一个技术机制对应一个用户价值。同义表述合并，不同用户问题或技术路线拆开。
4. 读取 [q1-q2-calibration.md](references/q1-q2-calibration.md)，为每项标记 `new`、`evolved`、`continued` 或 `repeated`，说明相较历史季度的新变化。
5. 按 [scoring-rubric.md](references/scoring-rubric.md) 完成七维规则评分。
6. 让消费者、行业管理、终端企业、供应链技术、报告编辑五个角色独立投票。每个角色输出分数、理由、风险；不要先协商统一结论。
7. 计算 `综合分 = 规则评分 × 60% + 五角色平均分 × 40%`，再执行证据门槛和人工复核规则。
8. 按 [output-schema.md](references/output-schema.md) 输出候选清单、角色明细、推荐层级、风险和待核问题。优先复制 [voting-result.json](assets/templates/voting-result.json) 与 [hotspot-summary.md](assets/templates/hotspot-summary.md)。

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
