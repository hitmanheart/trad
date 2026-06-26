<!-- 文件路径：docs/architecture/SECTOR_WEAK_MONEYFLOW_HISTORY_RETIREMENT_PLAN.md -->
<!-- 文件名：SECTOR_WEAK_MONEYFLOW_HISTORY_RETIREMENT_PLAN.md -->
<!-- 文件职责：旧 4 个板块弱资金流字段的历史 artifact 清单、兼容边界与彻底物理退役前置条件说明，避免未来误删或误回归。 -->

# 旧 4 字段历史兼容与物理退役前置条件

## 1. 我们想做什么 / 为什么 / 怎么验收

- **我们想做什么（目标）**
  - 把旧 4 个板块弱资金流字段的"历史兼容链路"盘清楚，回答它们现在到底还服务哪些历史 artifact、哪些解释链路、哪些测试与文档。
  - 在此基础上，给出"什么时候才允许彻底物理删除"的前置条件清单。

- **为什么要做（贴近炒股赚钱）**
  - 这 4 个字段已经退出当前正式赚钱主链；但如果把历史兼容也一刀删掉，后面再追查"以前哪版训练 / 回测 / 选股为什么赚或亏"，可能会失去证据链，反而降低后续优化决策质量。
  - 反过来，如果一直不说明"旧兼容到底还保什么"，新人或新 AI 又容易把旧字段误接回今天的训练 / 回测 / 报告主链。

- **做完如何判断有没有用（验收）**
  - 必须能明确回答：
    - 旧字段还在哪些历史链路里存在；
    - 这些链路是"仍有实际用途"还是"只是散落技术债"；
    - 哪些前置条件没满足前，不能做彻底物理删除。

## 2. 这次评估的对象

- **旧 4 字段**
  - `industry_net_amount_rate`
  - `concept_net_amount_rate`
  - `industry_moneyflow_strength`
  - `concept_moneyflow_strength`

- **当前正式替代口径**
  - `LGBM` 正式：`stock_selection_features_v11_1_energy_profile_trader_specific`
  - `RL` 正式：`d1_observation_v10_3_raw_env_sector_facts`
  - 正式替代 Top3：
    - `industry_flow_balance_ratio`
    - `concept_flow_balance_ratio`
    - `industry_net_amount_per_company`

## 3. 当前结论（先说结论）

- **正式主链状态**
  - 旧 4 字段已经退出当前正式 `LGBM / RL` 主链。
  - 正常按正式入口训练、推理、离线验证，不会自动吃回旧 4 字段。

- **历史兼容状态**
  - 旧 4 字段还没有完成彻底物理退役。
  - 它们仍分散在：
    - `LGBM v5` 历史模型兼容链路
    - `RL v5 / v7` 历史 observation 兼容链路
    - 历史报告 / 历史清单 / 部分只读测试样本

- **是否可无风险直接删除**
  - 结论：**当前不可按"无风险"直接物理删除**。
  - 原因：项目契约仍显式保留这些历史版本的解释语义，删掉会打断历史 artifact 的可读性与回归验证。

## 4. 历史 artifact 清单

### 4.1 LGBM 历史链路

- **历史版本**
  - `stock_selection_features_v5`

- **仍在保留的代码入口**
  - `share/utils/stock_selection_feature_builders.py`
    - 当前唯一中性实现入口；正式/候选/历史 builder 已统一经由该入口消费
  - `strategies/stock_selector_lgbm_ranker.py`
    - 仍保留 `stock_selection_features_v5` payload 识别与构造分支
  - `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
    - 仍保留 `v5` shared-scan / iterator 兼容路径
  - `zservices/sector/sector_feature_provider.py`
    - `StockSectorFeatures` 仍保留旧 `rate` 占位字段，供历史路径读取

- **仍在保留的说明 / 测试 / 报告**
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - 多个 `tests/unit/*quality*` / `tests/unit/*factor_governance*`
  - `tests/strategies/test_stock_selector_lgbm_ranker.py`
  - `tests/zservices/training/test_stock_selection_lgbm_ranker_ssot_dataset_service_v5.py`

- **这条历史链路还有什么用**
  - 解释旧模型 payload 的真实特征口径
  - 解释旧 compare / quality / factor governance 报告
  - 防止未来误以为"历史 LGBM v5 和今天的正式 v6 是同一套特征"

### 4.2 RL 历史链路

- **历史版本**
  - `d1_observation_v5`
  - `d1_observation_v7_behavior5_market4`

- **仍在保留的代码入口**
  - `zservices/training/rl_training_runtime_observation.py`
    - observation profile registry 仍保留：
      - `d1_observation_v5 -> enable_sector_weak_moneyflow_features=true`
      - `d1_observation_v7_behavior5_market4 -> enable_sector_weak_moneyflow_features=true`
  - `strategies/ai_traders/trader_stable_observation.py`
    - 仍保留 `D1_SECTOR_FEATURE_NAMES_LEGACY`
  - `zservices/training/rl_training_runtime.py`
    - 仍会根据历史 observation profile 解析 `enable_sector_weak_moneyflow_features`

- **仍在保留的说明 / 测试 / 报告**
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - `tests/unit/zservices/training/test_rl_training_env_enable_fundamental.py`
  - `tests/zservices/training/test_rl_training_runtime.py`
  - `tests/unit/test_cloud_review_payload_service.py`

- **这条历史链路还有什么用**
  - 解释历史 RL run manifest 的 observation 维度
  - 解释历史云端复盘 / 训练后评审数据
  - 让历史 `v5 / v7` run 仍可被正确理解为"旧板块口径"，而不是今天正式 `v9`

### 4.3 文档 / 治理 / 研究链路

- **仍保留旧字段语义的文档**
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - `README.md`
  - 多份 archive 文档

- **仍保留旧字段名的研究链路**
  - `zservices/training/sector_moneyflow_feature_research_service.py`
  - 研究语义是：把旧字段当"退役/弱字段样本"，用于对照，不是重返正式主链

- **这条链路还有什么用**
  - 防止未来重复把已经证明无效的旧字段重新包装成"新候选"
  - 给 AI / 新人保留"为什么当初退役"的证据

## 5. 选项 B 到底针对什么历史链路

- **不是针对今天正式赚钱主链**
  - 选项 B 不针对当前正式 `v6 / v9`。
  - 它针对的是"散落在多个文件里的历史兼容路径"。

- **主要针对 3 类历史链路**
  - `LGBM v5` 历史模型兼容链路
  - `RL v5 / v7` 历史 observation 兼容链路
  - 历史报告 / 云端复盘 / 研究对照链路

- **选项 B 想做什么**
  - 不是删除这些历史语义。
  - 而是把它们统一收口成更明显的 `history_only` 兼容层，减少散落在主代码里的误读机会。

## 6. 为什么还要保留旧兼容路径

- **直接原因**
  - 历史 artifact 还需要可读、可解释、可回归。

- **人话解释**
  - 旧兼容路径像"老账本翻译器"。
  - 今天真钱主链不再用它，但你以后如果想看"以前哪版训练 / 评估到底吃了什么输入"，还需要它把老账本翻译成人能看懂的话。

- **当前是否还有用**
  - **有用，但用途已经降级为历史解释 / 回归 / 对照**。
  - **没有用在今天正式赚钱主链**。

## 7. 是否可以做统一

- **可以，而且推荐做统一**
  - 推荐方向不是"今天立刻删光"，而是先做"统一历史兼容层"。

- **当前已落地的最小统一**
  - 自 `2026-04-06` 起，旧 4 字段、正式 Top3、research-only 板块资金流字段分组，已统一收口到：
    - `share/contracts/sector_moneyflow_feature_contracts.py`
  - 人话：以后判断"这是正式字段、历史字段还是研究字段"，先看这一份共享契约，不要再去多处源码里猜。

- **推荐统一方式**
  - `LGBM`：
    - 把 `v5` 相关兼容逻辑继续集中到版本分支，不让新路径默认碰到
    - 明确标记 `history_only`
  - `RL`：
    - 把 `legacy observation names / switches / feature names` 集中收口到 observation contract 边界
    - 避免业务层、训练层、页面层各自散写一份旧字段清单
  - `文档`：
    - 正式主链文档只写当前主线
    - 历史说明统一收口到 registry / archive / 专门兼容文档

- **统一后的直接收益**
  - 新人 / 新 AI 更容易一眼看懂"什么是正式、什么是历史"
  - 后续真要物理删除时，影响面更清楚
  - 降低旧字段误回归主链的概率

## 8. 彻底物理退役的前置条件清单

- **前置条件 1：历史模型不再需要被仓内代码直接读取**
  - 必须确认没有业务再需要：
    - 读取 `stock_selection_features_v5` 模型 payload
    - 读取 `d1_observation_v5 / v7` 历史 run 的明细解释

- **前置条件 2：历史报告改为"静态只读解释"，不再依赖运行时代码回放**
  - 若还要继续打开历史报告并动态解释，就不能删兼容字段解析逻辑

- **前置条件 3：云端复盘 / UI / 质量页不再消费旧版本语义**
  - 若历史 review payload、质量页或页面测试仍要展示旧版本，就不能直接删

- **前置条件 4：测试全面迁移**
  - 不能只删代码、不删测试
  - 必须同步清掉或改写：
    - 历史 v5/v7 测试
    - 历史字段 fixture
    - 历史版本说明测试

- **前置条件 5：文档完成归档收口**
  - 必须确保：
    - 正式文档不再把旧版本写成当前候选
    - 历史版本说明集中在 archive / registry

- **前置条件 6：明确接受历史解释能力降级**
  - 如果业务上仍要求"能快速解释 3 月底 / 4 月初历史训练与回测"，就不该删

## 9. 当前推荐动作

- **推荐方案（当前最省心）**
  - 保持：
    - LGBM 当前评分 serving 只认 `stock_selection_features_v11_1_energy_profile_trader_specific`，RL 正式 observation 继续按版本总表
    - 历史兼容继续保留
  - 同时逐步把旧兼容路径统一标记成 `history_only`

- **不推荐方案（当前不要做）**
  - 不做"无脑物理删除旧 4 字段"
  - 原因：现在还没有满足上面的前置条件

## 10. 本次评估后的执行结论

- **执行结论**
  - 当前阶段：
    - 可以继续收紧文档、测试、入口提示
    - 可以继续做兼容层统一
    - 不应直接物理删除旧 4 字段全链路

- **停止条件**
  - 在未完成前置条件 1~6 之前，任何"彻底物理退役"都应视为高风险动作。
