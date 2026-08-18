<!-- 文件路径：docs/architecture/STOCK_SELECTION_FEATURE_VERSION_ARCHIVE.md -->
<!-- 文件名：STOCK_SELECTION_FEATURE_VERSION_ARCHIVE.md -->
<!-- 文件职责：记录 stock selection feature 各版本的生命周期、差异、消费者与测试口径，供人和 AI 快速查阅。 -->

# Stock Selection Feature Version Archive

## 1）文档目标

- 本文件只回答 5 件事：
  - 当前正式特征版本是什么；
  - 历史版本和候选版本分别是谁；
  - 每个版本为什么存在；
  - 代码实现放在哪；
  - 哪些测试在保护这些版本。
- 版本状态的代码级 SSOT 仍以 `share/contracts/model_version_contracts.py` 为准。
- 单次实验流水、收益对比过程、已证伪细节不在本文展开。

## 2）当前读法

- 当前正式实现入口：`share/utils/stock_selection_feature_builders.py`
- 历史/候选版本不再保留独立运行时 builder；解释以版本契约、manifest 和既有报告为准。
- 当前正式版本：`stock_selection_features_v11_1_energy_profile_trader_specific`
- 当前正式评分版本：`stock_selection_features_v11_1_energy_profile_trader_specific`
- 隔离 candidate 评分版本：`stock_selection_features_v12_adjusted_price_dual_view_candidate`；仅在 payload 明确声明 `raw_ohlc_times_same_day_adj_factor_v1` 且因子覆盖完整时允许只读 candidate 评分，不改变正式 registry current。
- 历史兼容版本：`stock_selection_features_v2`、`v3`、`v4`、`v5`、`v6`、`v11`
- 当前候选版本：
  - `stock_selection_features_v7_sector_resonance_candidate`
  - `stock_selection_features_v8_large_order_flow_candidate`
  - `stock_selection_features_v9_structure_intent_candidate`
  - `stock_selection_features_v10_1_market_heat_plus_structure_candidate`
  - `stock_selection_features_v10_2a_market_heat_candidate`
  - `stock_selection_features_v10_2b_structure_candidate`
  - `stock_selection_features_v11_1_energy_profile_candidate`
  - `stock_selection_features_v12_adjusted_price_dual_view_candidate`
- serving 退役边界：
  - `strategies/stock_selector_lgbm_ranker.py` 不再为上述历史/候选版本提供当前评分兼容分支；
  - 显式传入已退役版本会返回 `archived_feature_set_version:<version>`；
  - 训练、research-only paired-control、历史报告解释和归档 builder 不等于当前 serving 支持。
- adjusted candidate 的 artifact、manifest、registry 与 serving 必须共享逐席 `price_input_identity`；identity 缺失或 artifact/model-row 不相等时只能停在 candidate/NO-GO，不能进入 OOS adopt。`recipe_identity` 同样必须与 paired OOS receipt 的 candidate recipe 绑定。

## 3）版本总表

| 版本 | 状态 | 关键差异 | 当前实现位置 | 是否建议继续保留运行实现 |
| --- | --- | --- | --- | --- |
| `stock_selection_features_v2` | `history_only` | 基础 OHLCV 排序特征 | archive / 历史解释 | 已从当前 serving 退役 |
| `stock_selection_features_v3` | `history_only` | 在 v2 基础上增加基本面、行业、融资融券 | archive / 历史解释 | 已从当前 serving 退役 |
| `stock_selection_features_v4` | `history_only` | 在 v3 基础上增加财务 PIT | archive / 历史解释 | 已从当前 serving 退役 |
| `stock_selection_features_v5` | `history_only` | 在 v4 基础上增加市场环境、股性、旧弱板块资金流字段 | archive / 历史解释 | 已从当前 serving 退役 |
| `stock_selection_features_v6_sector_top3` | `history_only` | 在 v5 基础上移除旧弱板块资金流字段，收口到 Top3 板块资金流正式主干 | 训练/历史解释 | 已从当前 serving 退役 |
| `stock_selection_features_v7_sector_resonance_candidate` | `candidate` | 在 v6 基础上增加 S2 板块共振候选字段 | research / paired-control | 已从当前 serving 退役 |
| `stock_selection_features_v8_large_order_flow_candidate` | `candidate` | 在 v6 基础上增加 S4 大单资金流候选字段 | research / paired-control | 从未接入当前 serving |
| `stock_selection_features_v9_structure_intent_candidate` | `candidate` | 在 v6 基础上增加结构意图候选字段 | research / paired-control | 已从当前 serving 退役 |
| `stock_selection_features_v10_1_market_heat_plus_structure_candidate` | `candidate` | 在 v6 基础上增加强弱/量能与结构质量候选字段 | research / paired-control | 已从当前 serving 退役 |
| `stock_selection_features_v10_2a_market_heat_candidate` | `candidate` | 单独验证 `relative_strength_20d / volume_ratio_10d` | research / paired-control | 从未接入当前 serving |
| `stock_selection_features_v10_2b_structure_candidate` | `candidate` | 单独验证 `structure_pullback_quality / structure_distribution_risk_score` | research / paired-control | 已从当前 serving 退役 |
| `stock_selection_features_v11_structure_stable_heat` | `history_only` | 四个 trader 共享结构质量字段，stable 额外启用强弱/量能个性字段 | history / replay | 已从当前 serving 退役 |
| `stock_selection_features_v11_1_energy_profile_trader_specific` | `formal` | stable 保留 v11 边界并排除 energy profile，trend/opportunistic/explorer 启用 5 个 energy profile 字段 | `stock_selection_feature_builders.py` + serving registry | 当前正式版本 |
| `stock_selection_features_v12_adjusted_price_dual_view_candidate` | `candidate` | raw OHLC 乘同日 exact adj_factor 形成连续价格；volume/amount、执行和交易约束保持 raw | candidate builder + 隔离 serving 分支 | 仅候选评分/OOS，不自动 adopt |

## 4）各版本保留理由

### 4.1 `v2-v4`

- 当前定位：
  - 历史兼容版本，不属于正式主链，也不是当前候选主线。
- 为什么还不直接删：
  - 仍被训练数据构造、历史 payload 解释和回归测试消费；
  - 独立 archive builder 已删除，当前只在 canonical builder 中保留仍有消费者的实现。
- 后续删除条件：
  - 没有旧 payload / 旧回放 / 旧测试再依赖其运行实现；
  - 对应版本差异已能仅靠文档和固定样本解释；
  - 删除后不影响现有历史验证链。

### 4.2 `v5`

- 当前定位：
  - 高价值历史兼容版本。
- 为什么比 `v2-v4` 更应该保留：
  - 它是 `v6` 之前最近的正式历史台阶；
  - 与旧弱板块资金流退役链路、历史质量报告、旧 factor 治理读法关系最强。

### 4.3 `v6`

- 当前定位：
  - 历史正式版本，不再属于当前评分 serving 支持版本。
- 为什么仍能在训练/研究代码中看到：
  - 它是 v7-v11 系列演进底座；
  - 可用于历史解释、paired-control 对照和训练侧归档测试；
  - 不得恢复为当前 `strategies/stock_selector_lgbm_ranker.py` serving 分支。

### 4.4 `v7/v8`

- 当前定位：
  - 候选版本，不是历史垃圾。
- 为什么仍在 canonical builder 中保留：
  - paired-control 和训练研究仍需要可运行实现；
  - serving 白名单显式阻断其成为当前正式版本。

## 5）主要消费者

- 正式主链消费者：
  - `strategies/stock_selector_lgbm_ranker.py`
  - `zservices/training/lgbm_training_runtime.py`
  - `share/contracts/stock_selection_feature_supply_registry.py`
  - 注意：正式 registry 仍只接受 v11.1；v12 需要 payload 价格语义与完整因子身份，缺失时 fail-closed。
- 候选/研究消费者：
  - `tools/stock_selector_quality_repair_presets.py`
  - paired-control / quality repair 相关工具与测试
- 历史解释消费者：
  - 历史回放、旧 payload 解释、旧版本回归测试

## 6）测试口径

- 当前正式实现主测：
  - `tests/unit/share/utils/test_stock_selection_feature_builders.py`
- 历史 + 候选存在性护栏：
  - `tests/unit/share/utils/test_stock_selection_feature_builders.py`
  - 版本生命周期同时由版本契约、manifest 和 serving 白名单保护。
- 旧入口退役护栏：
  - `tests/unit/share/utils/test_stock_selection_feature_import_guard.py`

## 7）后续治理建议

- 推荐方案（最省心）
  - 当前保持现在结构：
    - 当前评分 serving 只保留 v11.1；
    - 仍有训练/研究消费者的历史和候选实现只保留在 canonical builder；
    - 不再创建独立 archive builder，也不把历史/候选分支恢复到 `stock_selector_lgbm_ranker.py`。
- 备选方案（更强但更复杂）
  - 后续单独评估 `v2-v4` 是否可以从`保留运行实现`降级为`只保留文档和固定测试样本`。
