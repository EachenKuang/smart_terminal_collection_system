# Q3亮点投票真实样例

本目录保留2026Q3七月18个终端候选的三轮运行记录：

- `round-1/`：第一轮独立投票。
- `round-2/`：第二轮独立投票。
- `round-3/`：第三轮盲选，不读取前两轮角色分数。
- `consolidated-ranking.json`：按30%/30%/40%汇总的可复算总榜。
- `2026Q3_7月终端亮点三轮投票整合及最终总榜.xlsx`：人工查看和复核版本。

这些结果用于演示数据契约和稳定性验证，不代表已经完成人工最终确认。重新运行前应先校验每轮：

```bash
python3 .workbuddy/skills/quarterly-highlight-voting/scripts/validate_voting.py examples/q3-voting-demo/round-1/voting-result.json
```
