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
- 历史 + 候选实现入口：`share/utils/stock_selection_feature_builders_archive.py`
- 当前正式版本：`stock_selection_features_v11_structure_stable_heat`
- 历史兼容版本：`stock_selection_features_v2`、`v3`、`v4`、`v5`、`v6`
- 当前候选版本：
  - `stock_selection_features_v7_sector_resonance_candidate`
  - `stock_selection_features_v8_large_order_flow_candidate`
  - `stock_selection_features_v9_structure_intent_candidate`
  - `stock_selection_features_v10_1_market_heat_plus_structure_candidate`
  - `stock_selection_features_v10_2a_market_heat_candidate`
  - `stock_selection_features_v10_2b_structure_candidate`

## 3）版本总表

| 版本 | 状态 | 关键差异 | 当前实现位置 | 是否建议继续保留运行实现 |
| --- | --- | --- | --- | --- |
| `stock_selection_features_v2` | `history_only` | 基础 OHLCV 排序特征 | `stock_selection_feature_builders_archive.py` | 暂时保留 |
| `stock_selection_features_v3` | `history_only` | 在 v2 基础上增加基本面、行业、融资融券 | `stock_selection_feature_builders_archive.py` | 暂时保留 |
| `stock_selection_features_v4` | `history_only` | 在 v3 基础上增加财务 PIT | `stock_selection_feature_builders_archive.py` | 暂时保留 |
| `stock_selection_features_v5` | `history_only` | 在 v4 基础上增加市场环境、股性、旧弱板块资金流字段 | `stock_selection_feature_builders_archive.py` | 需要保留 |
| `stock_selection_features_v6_sector_top3` | `history_only` | 在 v5 基础上移除旧弱板块资金流字段，收口到 Top3 板块资金流正式主干 | `stock_selection_feature_builders.py` | 必须保留，作为 v11 历史底座 |
| `stock_selection_features_v7_sector_resonance_candidate` | `candidate` | 在 v6 基础上增加 S2 板块共振候选字段 | `stock_selection_feature_builders_archive.py` | 需要保留 |
| `stock_selection_features_v8_large_order_flow_candidate` | `candidate` | 在 v6 基础上增加 S4 大单资金流候选字段 | `stock_selection_feature_builders_archive.py` | 需要保留 |
| `stock_selection_features_v9_structure_intent_candidate` | `candidate` | 在 v6 基础上增加结构意图候选字段 | `stock_selection_feature_builders.py` | 需要保留 |
| `stock_selection_features_v10_1_market_heat_plus_structure_candidate` | `candidate` | 在 v6 基础上增加强弱/量能与结构质量候选字段 | `stock_selection_feature_builders.py` | 需要保留 |
| `stock_selection_features_v10_2a_market_heat_candidate` | `candidate` | 单独验证 `relative_strength_20d / volume_ratio_10d` | `stock_selection_lgbm_ranker_ssot_dataset_service.py` | 需要保留 |
| `stock_selection_features_v10_2b_structure_candidate` | `candidate` | 单独验证 `structure_pullback_quality / structure_distribution_risk_score` | `stock_selection_lgbm_ranker_ssot_dataset_service.py` | 需要保留 |
| `stock_selection_features_v11_structure_stable_heat` | `formal` | 四个 trader 共享结构质量字段，stable 额外启用强弱/量能个性字段 | `stock_selection_feature_builders.py` + `lgbm_training_runtime.py` scope 投影 | 必须保留 |

## 4）各版本保留理由

### 4.1 `v2-v4`

- 当前定位：
  - 历史兼容版本，不属于正式主链，也不是当前候选主线。
- 为什么还不直接删：
  - 仍用于解释历史 payload、旧回放、旧回归测试；
  - 现在先从正式实现文件中拆出去，比“立刻物理删除”更稳。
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
  - 当前正式特征版本。
- 为什么单独放在正式实现文件：
  - 它是今天训练、推理、排障时最常看的版本；
  - 不应继续和历史/候选逻辑混在一个主文件里。

### 4.4 `v7/v8`

- 当前定位：
  - 候选版本，不是历史垃圾。
- 为什么放在 archive 实现文件而不是正式主文件：
  - 它们仍需要可运行实现；
  - 但不能让人误读成当前正式版本。

## 5）主要消费者

- 正式主链消费者：
  - `strategies/stock_selector_lgbm_ranker.py`
  - `zservices/training/lgbm_training_runtime.py`
  - `share/contracts/stock_selection_feature_supply_registry.py`
- 候选/研究消费者：
  - `tools/stock_selector_quality_repair_presets.py`
  - paired-control / quality repair 相关工具与测试
- 历史解释消费者：
  - 历史回放、旧 payload 解释、旧版本回归测试

## 6）测试口径

- 当前正式实现主测：
  - `tests/unit/share/utils/test_stock_selection_feature_builders.py`
- 历史 + 候选存在性护栏：
  - `tests/unit/share/utils/test_stock_selection_feature_builders_archive.py`
- 旧入口退役护栏：
  - `tests/unit/share/utils/test_stock_selection_feature_import_guard.py`

## 7）后续治理建议

- 推荐方案（最省心）
  - 先保持现在结构：
    - 正式 `v6` 在正式主文件；
    - `v2-v5 + v7/v8` 在 archive 文件；
    - 全量版本信息在本文。
- 备选方案（更强但更复杂）
  - 后续单独评估 `v2-v4` 是否可以从“保留运行实现”降级为“只保留文档和固定测试样本”。
