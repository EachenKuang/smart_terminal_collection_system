# 智能终端采集交付系统

这是一个面向 WorkBuddy 的本地交付仓库。主流程分为采集和投票两个连续阶段：

1. 输入开始日期、结束日期、市场与品类。
2. 发现候选终端，生成候选清单并暂停。
3. 人工确认候选后，按官方来源优先级深度采集。
4. 校验数据并导出标准 45 字段、6 工作表 Excel。
5. 按需提取季度亮点，执行规则评分、多角色投票和人工确认。

第一次使用请直接打开 [00-开始使用.md](00-开始使用.md)。

本版本的易用性改动与验收边界见 [v1.2.1 易用性优化结果](docs/v1.2.1-易用性优化结果.md)。

## 设计边界

- V1 依赖 WorkBuddy 的搜索、浏览器和模型能力，不宣称内置品牌定向爬虫。
- 中国大陆正式发布日或首次开售日任一命中时间窗，才进入正式候选池。
- 预售未发布、传闻、仅海外发布且没有中国区落地证据的产品进入观察池。
- Excel 是交付与人工复核视图；JSON 运行记录和字段证据是可追溯底稿。
- 审批、校验和导出由 `run_id` 与 SHA-256 串联；任一上游文件改变后必须重新执行下游阶段。
- 19 个手机与智能终端品牌已提供中国区官方域名注册表；机器只验证站点身份，具体产品日期和字段仍需页面级证据。
- 多智能体亮点投票已经迁入 `.workbuddy/skills/`，但只在 Excel 导出后按需启动，不会提前干扰采集流程。

## 已交付的 WorkBuddy Skill

- `smart-terminal-collection`：总流程编排和人工闸门。
- `discover-terminal-candidates`：日期范围内的候选发现。
- `collect-terminal-basics`：45字段与字段级证据采集。
- `export-terminal-basic-excel`：标准6工作表Excel导出。
- `quarterly-highlight-voting`：亮点提取、七维规则评分、五角色投票、三轮稳定性验证和人工确认。

Q3真实三轮样例位于 `examples/q3-voting-demo/`，Q1/Q2历史校准材料位于 `reference-data/quarterly-hotspots/`。

## 本地快速检查

```bash
python3 --version  # 需要 3.9+
python3 scripts/bootstrap_check.py
python3 scripts/run_demo.py
```

`BOOTSTRAP_OK` 会同时检查五个 `.skill` 安装包、`dist/MANIFEST.sha256`、`dist/release.json` 与当前源码是否一致；如果修改过 Skill，请先运行 `python3 scripts/package_skills.py`。

自动化验收可使用机器可读输出：

```bash
python3 scripts/bootstrap_check.py --json
```

查看某次运行进度时，优先使用可读状态：

```bash
python3 .workbuddy/skills/smart-terminal-collection/scripts/workflow.py status \
  --run-dir runs/<run_id> --human
```

状态检查不仅看文件是否存在，还会核对 `run_id`、审批/校验/导出/投票哈希、Excel 是否被修改，以及 JSON 是否损坏。它只做诊断，不会自动覆盖运行文件。
自动化流程可追加 `--strict`：状态为 `blocked` 时返回退出码 1，可直接作为流水线门禁。

运行成功后，示例 Excel 位于 `examples/demo-run/output/`。

投票样例校验成功后，会在 `examples/q3-voting-demo/output/` 生成一份重新计算的总榜；仓库内的基准总榜不会被覆盖。

离线演示使用 `example.invalid` 和未登记的示例品牌来证明“不访问真实网站也能回放”，脚本会将这项预期提示标记为 `DEMO_NOTE`，不是安装失败；真实任务仍需使用已登记官网或人工核验来源。
