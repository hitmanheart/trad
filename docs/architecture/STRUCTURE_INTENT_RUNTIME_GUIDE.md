# 文件路径：docs/architecture/STRUCTURE_INTENT_RUNTIME_GUIDE.md
# 文件名：STRUCTURE_INTENT_RUNTIME_GUIDE.md
# 文件职责：收口 structure_intent 运行时产物、消费者边界与 live latest 统一读法，降低研究晋级路径的认知成本。

# Structure Intent Runtime Guide

## 1. 当前两套产物

- fullscope 正式上游供给入口
  - `runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json`
  - `runtime_data/tmp/structure_intent_fullscope/structure_intent_report_history/*.json`
  - `runtime_data/tmp/structure_intent_fullscope/structure_intent_manifest_last.json`
  - 固定 `symbol_scope=stock_daily_symbols`
- legacy research-only 旧路径
  - `runtime_data/tmp/structure_intent_report_last.json`
  - `runtime_data/tmp/structure_intent_report_history/*.json`
  - `runtime_data/tmp/structure_intent_manifest_last.json`
  - 历史上主要对应候选池范围 `snapshot_candidates`
  - 当前只按历史遗留文件理解，不再作为推荐重建口径

## 2. 当前统一规则

- live latest 只读消费者统一只认 fullscope latest。
- live latest 缺 fullscope 时必须 fail-closed，不再回退 legacy latest。
- live latest 缺 `symbol_readout_map` 时必须 fail-closed，不再用 `sample_rows_preview` 兜底。
- 现存 legacy 文件若仍存在，只能用于：
  - 历史归档核对；
  - 旧研究结论对照；
  - 明确点名的历史窗口解释。
- 自 `2026-06-17` 起，legacy 运行时根不再允许新写；历史研究若需重算，应直接用当前 fullscope 口径按需重建。
- fullscope history 保留跨快照日覆盖；同一文件名前缀快照日若因重跑产生多份报告，所有历史消费者只读取最后修改的一份。较早副本不代表独立样本，可在确认最新成功报告存在后删除，避免重复解析和训练内存放大。

## 3. 消费者矩阵

- 正式结构字段上游
  - `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
  - 允许：只读 fullscope history / latest 中 `lgbm_selector_feature_contract` 明确授权的 `structure_pullback_quality / structure_distribution_risk_score`；缺日期或缺单票时保留 `NaN`
  - 禁止：LGBM 训练再回退 legacy `structure_intent_report_last/history`
- live/latest 只读研究与展示
  - `zservices/preflight/style_fit_shadow_report_service.py`
  - `zservices/preflight/structure_intent_research_readout_service.py`
  - `zservices/preflight/trading_plan_briefing_service.py`
  - `zui/pages/stock_selection_info_page.py`
  - `zui/services/system_tools_data_service.py`
  - 允许：只读 fullscope latest
  - 禁止：legacy latest fallback、`sample_rows_preview` fallback
  - 补充：`structure_intent_research_readout_last.json/history` 不再是 live/latest 必需产物；service 与 CLI 默认 no-write，仅保留手工显式写盘能力用于研究留痕。
- 正式交易与资金行为
  - 订单 / 仓位 / TradingPolicy / PositionSizing / RL / 正式计划裁决
  - 禁止直接消费 structure_intent research-only 产物

### 3.1 LGBM 窄授权与历史兼容

- `formal_use_allowed=false` 是广义行为授权，仍表示该报告不得进入订单、仓位、资金、RL 或计划裁决；它不否定已在项目契约登记的两项 LGBM selector 特征。
- 新 fullscope 报告必须写 `lgbm_selector_feature_contract`：仅允许 `structure_pullback_quality`、`structure_distribution_risk_score` 被同日 LGBM selector 数据集只读使用，并显式列出禁止消费者。
- `structure_intent_phase1a_probe_v2` 的 fullscope 历史报告可作为迁移兼容输入，仅在其 `facts_only=true`、`symbol_scope=stock_daily_symbols` 且读取器只取上述两字段时成立；兼容读取最迟保留至 `2027-02-01`，届时固定 6 个月训练窗已不再需要 2026-07-21 前的旧报告。
- 读取器不得因该兼容条款放宽到 legacy 根、第三个结构字段、订单、仓位、TradingPolicy、PositionSizing、RebalanceScheduler、RL 或 registry 证据。

## 4. 这样收口的原因

- fullscope 已是当前正式结构特征上游供给入口。
- live/latest 若继续回退 legacy，会把候选池范围和全市场范围混在一起，降低解释质量并增加误读风险。
- `sample_rows_preview` 只有预览性质，覆盖不全；拿它补 live/latest 单票读板会造成缺票、漏票和误判。

## 5. 推荐读法

- 看今天 live latest：直接读 fullscope latest。
- 看历史窗口：按 `PROJECT_CONTRACTS.md` 的 cutover 日期规则判断能否兼容 legacy。
- 看消费者边界：先看本文件，再看 `PROJECT_CONTRACTS.md` 的结构意图契约。
- 手工补 research-only 产物：`tools/diagnostics/build_structure_intent_phase1a_probe.py --mode phase1b_scores --write` 默认会写到 fullscope 根；legacy runtime 根写盘已退役。
- 手工补 `structure_intent research readout`：`tools/diagnostics/build_structure_intent_research_readout.py` 现在默认只打印摘要；只有显式传 `--write` 才会写 `runtime_data/tmp/structure_intent_research_readout_last.json/history`。
- 代码侧无参默认：`generate_structure_intent_phase1a_probe_report()` 现在也默认写到 fullscope 根，并默认使用 `stock_daily_symbols`；若传 legacy 写盘参数，必须显式失败，不再偷偷兼容。
