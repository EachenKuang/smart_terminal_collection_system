# 中国区官方域名注册表审计记录

核验日期：2026-08-12

## 纳入依据

本轮不是从品牌名单凭空生成域名，而是先汇总已有数据，再回到厂商站点核验：

1. 原库 `smart_terminal_insight/artifacts/excel/2026-07/cn_terminal_basic_18_devices_3agent_reviewed.xlsx` 提供了 vivo、iQOO、REDMI、OPPO、三星、荣耀、MOONIX、李未可和小天才的历史产品 URL。
2. 原库 `docs/candidate-devices.md` 补充了 Apple、一加、realme 等历史候选品牌；`docs/data-sources.md` 提供 Apple、Samsung 等官方新闻入口线索。
3. 当前库运行底稿补充了努比亚、红魔、联想 moto、中兴、小度等实际或高频候选品牌。
4. 所有进入注册表的域名均重新打开品牌官方页面核验；历史表中的媒体、电商短链和全球站不会因曾被使用而自动升级为中国区官方证据。

## 已登记范围

手机和综合终端主品牌 15 个：华为、荣耀、小米/REDMI、OPPO、Apple、Samsung、vivo、iQOO、一加、realme、魅族、努比亚、红魔、联想/moto、中兴。

专用智能终端品牌 4 个：MOONIX、李未可、小天才、小度。

机器使用的完整域名、品牌别名和来源角色见 `official-domains-cn.json`。

## 明确不纳入

- 京东、天猫、微博、IT之家、安兔兔、新浪等第三方页面：可以做商城或补充线索，不能标记为品牌官方产品页、官方商城或官方发布材料。
- `intl.nubia.com` 等全球站：可以证明品牌身份，但不能单独证明中国区发布、开售或价格。
- Google Pixel：原库有候选识别规则，但本轮没有确认到中国大陆消费产品官方入口，继续进入观察池和人工核验。
- Sony Xperia：原库有品牌识别规则，但当前中国区手机产品入口未达到本注册表的稳定核验标准，暂不登记。
- GSMArena、DXOMARK、PhoneArena 等参数或评测站：保持 `trusted_secondary`，不能因专业度较高而冒充厂商官方来源。

## 维护规则

1. 新增品牌前先保存中国区品牌主页或产品页，再确认商城、发布和支持角色。
2. 一个域名属于品牌，不代表该域下任意页面支持当前产品、日期或参数；字段证据仍必须逐项匹配。
3. 修改规范源后，同步两个 Skill 资产并运行 `scripts/bootstrap_check.py`，防止打包副本漂移。
4. 每次复核更新 `verified_at`；无法重新打开或发生区域跳转的入口应降级为人工核验，而不是继续自动信任。
