# 文件路径：fix-huanjing.md
# 文件名：fix-huanjing.md
# 文件职责：收口 MarketEnv `V2 vs V4` 根因诊断补验证方案，作为本轮实施与后续收口的单一入口，避免脑裂开发。

创建时间：2026-04-06
当前状态：🟩 Phase 1 已完成；🟩 Phase 2（`index_core_v5` 候选验证 + 低置信度校准治理）已完成；🟩 Phase 3（`index_core_v5` 正式主链切换）已完成
最高约束：`DESIGN.md > 用户当前指令 > AGENTS.md > 本文档`

---

## 0）结论小结

- 我们想做什么（目标）
  - 给 `MarketEnv V2 vs V4` 补一条“根因诊断”只读链，重点回答：
    - 为什么 `V4` 看起来更强调长期趋势结构，却在当前验证里不如 `V2`；
    - 问题更像验证指标、训练侧标签映射、模型不适配，还是特征噪音。

- 为什么要做（贴近炒股赚钱）
  - 大盘环境判断是交易计划、选股解释、RL 输入的上游；如果这一层判断偏了，系统会在错误盘面下放大错误动作，影响收益稳定性和回撤控制。

- 做完如何判断有没有用（验收）
  - 必须新增一份只读根因诊断报告，至少回答 4 件事：
    - 分指数比较：`V2/V4` 是否只是在个别指数上拖后腿；
    - 未来收益/回撤分层：`V4` 是否虽然语义更差，但对后续表现更有用；
    - 聚类质量：`V4` 是否把簇结构弄得更散；
    - 单特征轻量消融：`V4` 哪些新增特征最可能拖累结果。

---

## 1）Step 1：需求理解

- 业务目标
  - 不直接改正式 `market_env` 主链；
  - 先补“根因诊断证据层”，回答 `V4` 不如 `V2` 的真正原因；
  - 为后续是否进入 `mapping_profile` 候选实验提供证据，而不是靠猜。

- 影响模块
  - 诊断/报告层：
    - `tools/diagnostics/build_market_env_rootcause_report.py`
    - `zservices/market_env/market_env_rootcause_report_service.py`
  - 文档入口：
    - `README.md`
    - `tools/readme-tools.md`
  - 测试层：
    - `tests/tools/*`
    - `tests/unit/zservices/market_env/*`

- 输入输出
  - 输入：
    - `runtime_data/market_env_validation_last.json`
    - `runtime_data/market_env_validation_history/*.json`
    - `models/registry/versions.json`
    - `models/registry/models/*.pkl`
    - 本地指数日线与 `market_env_daily_facts`
  - 输出：
    - `runtime_data/market_env_rootcause_last.json`
    - `runtime_data/market_env_rootcause_history/*.json`

- 与长期演化关系
  - 这项工作属于“验证与治理增强”，不是直接改生产交易语义；
  - 当前先补证据，不直接晋升 `V4`，也不直接改 `label_mapping`。

---

## 2）Step 2：方案对比

### 方案 A：先补根因诊断只读链（推荐）

- 方案定义
  - 新增一条只读诊断工具链；
  - 基于已有 `V2/V4` 报告与模型产物，补 4 项验证；
  - 不直接改生产 `label_mapping`。

- 为什么推荐
  - 风险最低；
  - 不会把“验证裁判口径”直接反写进训练主链；
  - 更符合“先看清真相，再决定是否改模型”的纪律。

### 方案 B：直接做 `mapping_profile` 候选训练对照（备选）

- 方案定义
  - 直接新增候选 `trend_aware_mapping_v1`，把 `V2/V4` 重新训练对照。

- 当前不作为第一步原因
  - 会跨到训练主链；
  - 若根因诊断还没补齐，容易把“训练映射改好了，但到底为什么好”说不清。

### 当前结论

- 推荐方案：`方案 A`
- 备选方案：`方案 B`
- 停止条件：
  - 若根因报告无法给出明确趋势，就不直接推进主链改动。

---

## 3）Step 3：关键确认点（当前已确认）

- 已确认
  - 用户同意：
    - 新增文档 `fix-huanjing.md`
    - 把 4 项补验证都做完

- 本轮不做
  - 不直接上线新的 `label_mapping`
  - 不直接改 `KMeans` 簇数
  - 不直接改 `Transformer` 架构

---

## 4）Step 4：反脑裂调研

- 检索关键词（不超过 10 个）
  - `market_env_validation`
  - `label_mapping`
  - `semantic_proxy`
  - `feature_profile`
  - `silhouette_score`
  - `future_performance_by_environment`
  - `rally_from_60d_low`
  - `ma20_ma60_persistence_days`
  - `weekly_governance_review`
  - `model_feature_contract`

- 关键命中摘要（不超过 10 条）
  - `validation_report_service.py` 已有未来 `5/10/20` 日收益、回撤、波动分层，但没有 `V2/V4` 根因级对照摘要。
  - `training_runtime.py::_derive_label_mapping()` 只按 `20d ret/vol` 给簇贴标签。
  - `ml_models.py` 已有 `silhouette_score / calinski_harabasz_score`，但当前治理面板未聚合这类证据。
  - `model_feature_contract.py` 已明确 `V2=12维`、`V4=19维`。
  - `market_env_validation_last.json` 当前正式 latest 是 `V2`，`V4` 需要从 history 文件读取。

- 本次结论
  - 类型：`扩展`
  - 不是：重写 `market_env`
  - 不是：直接改生产训练标签映射

---

## 5）Step 5：契约优先

- 新增报告产物（只读）
  - `runtime_data/market_env_rootcause_last.json`
  - `runtime_data/market_env_rootcause_history/*.json`

- 报告核心字段
  - `compare_profiles`
  - `per_index_comparison`
  - `future_stratification_comparison`
  - `cluster_quality_comparison`
  - `feature_ablation_comparison`
  - `recommendations`

- 强约束
  - 只读消费现有 `validation history / model registry / model artifacts / index daily`
  - 禁止在这条链里偷偷重训或改生产 latest

---

## 6）Step 6：集成设计

- 计划修改/新增
  - 文档：
    - `[completed]` `fix-huanjing.md`
    - `[completed]` `README.md` 入口
    - `[completed]` `tools/readme-tools.md` 入口
  - 工具/服务：
    - `[completed]` `zservices/market_env/market_env_rootcause_report_service.py`
    - `[completed]` `tools/diagnostics/build_market_env_rootcause_report.py`
  - 测试：
    - `[completed]` 根因报告结构测试
    - `[completed]` CLI 工具测试
    - `[completed]` Docker 冒烟验证

- 依赖方向
  - `tools` → `zservices.market_env` → 已有 `runtime_data/models`
  - 只读依赖，不反向修改生产服务

---

## 7）Step 7：补验证 4 项（本轮全部实施）

### 7.1 分指数比较（高必要）

- 目标
  - 回答 `V4` 是否是“总体均值输了”，还是“只在个别指数严重拖后腿”。

- 结果格式
  - 每个指数输出：
    - `semantic`
    - `turn_capture`
    - `low_confidence`
    - `flip_rate`
    - `delta(v4-v2)`

### 7.2 未来收益/回撤分层比较（高必要）

- 目标
  - 回答 `V4` 是否虽然语义更差，但对未来收益/回撤分层更有用。

- 结果格式
  - 按环境标签输出：
    - `future_5d/10d/20d_return_mean`
    - `future_5d/10d/20d_max_drawdown_mean`
    - `future_5d/10d/20d_volatility_mean`
  - 同时给 `V2/V4` 对照差值与简要排序。

### 7.3 聚类质量比较（高必要）

- 目标
  - 回答 `V4` 是否把簇结构弄散，导致模型更没把握。

- 结果格式
  - 输出：
    - `silhouette_score`
    - `calinski_harabasz_score`
    - `transformer_accuracy`
    - `transformer_loss`
    - `cluster_stats`

### 7.4 单特征轻量消融（高必要）

- 目标
  - 回答 `V4` 哪些新增特征最可能拖累结果。

- 当前实施策略（低风险）
  - 只对 `V4` 新增的 7 个特征做“轻量消融分析”；
  - 优先采用只读 / 低成本方法，避免直接改生产 profile；
  - 若需要训练级验证，只作为候选建议，不在本轮自动改正式模型。

---

## 8）测试与验证清单

- 单元测试
  - `[completed]` 根因报告结构与字段完整性
  - `[completed]` 分指数比较与未来分层对照逻辑
  - `[completed]` 聚类质量读取逻辑
  - `[completed]` 轻量消融结果结构

- 关键路径测试
  - `[completed]` Docker 内执行根因报告脚本并写出 `runtime_data/market_env_rootcause_last.json`
  - `[completed]` 保证现有 `market_env_validation` 不回归

- 正式命令口径
  - 优先容器：`scheduler_iofast`

---

## 9）当前实施建议

- 推荐顺序
  - 第一步：补 `fix-huanjing.md` 与入口文档
  - 第二步：实现根因报告服务与 CLI
  - 第三步：补测试并在 Docker 内跑通
  - 第四步：根据报告再决定是否进入 `mapping_profile` 候选实验

- 当前最重要的人话
  - 现在不是急着证明 `V4` 一定更科学，也不是急着否定 `V4`；
  - 而是先把“它到底输在哪里、有没有可能只是裁判和训练口径没对齐”用证据讲清楚。

## 10）Phase 2：`index_core_v5` 候选验证（新增）

- 我们想做什么（目标）
  - 在不污染正式 latest 的前提下，把原临时 `v4_slim` 收口为 `index_core_v5`，作为 `V4` 的 challenger。

- 为什么要做（贴近炒股赚钱）
  - 这样可以明确记录“哪些指标当前不值得继续花大时间测试、为什么先撤、以后什么条件下才允许恢复”，避免反复拿不合适的指标浪费机器时间和决策时间。

- 做完如何判断有没有用（验收）
  - 必须留下：
    - `V2 / V3 / V4 / V5` 指标构成对照说明；
    - `V5` 取消 / 弱化的指标清单；
    - 每个被撤指标的恢复条件；
    - 候选训练与只读验证结果路径；
    - `low_confidence` 至少同时保留原始比例、`harmful_rate`、`calibrated_low_confidence_rate` 与 `confidence_ece_proxy`，避免继续只看一个比例误杀 challenger。

- `V5` 当前定义
  - 保留：`index_core_v2 + ma20_ma60_cross + drawdown_from_60d_high + rally_from_60d_low + rsi_5d_change`
  - 当前撤出：
    - `ma60_slope_20d`
    - `ma20_ma60_persistence_days`
    - `ma20_ma60_cross_recency`

- 当前撤出原因
  - `ma20_ma60_cross_recency`：与交叉方向 / 持续性表达重复嫌疑最高。
  - `ma20_ma60_persistence_days`：在当前聚类 + 标签映射下，可能把趋势切得过细，增加噪音。
  - `ma60_slope_20d`：业务上可能有价值，但当前与其他长期结构特征耦合过强，需要单独验证。

- 重新启用条件
  - 输入卫生持续稳定：根因报告连续显示无非有限值污染。
  - 验证代理升级：若未来长期 K 线语义代理、低置信度口径或转折点验证口径升级，可重新纳入 challenger。
  - 训练语义升级：若未来 `label_mapping`、聚类骨架或监督模型替代发生版本变化，可重新做对照。
  - 候选实验有明确增益：至少一项核心指标稳定改善，而非单次偶然波动。

---

## 10）当前结果收口（2026-04-07）

- 已落地产物
  - `runtime_data/market_env_rootcause_last.json`
  - `runtime_data/market_env_rootcause_history/2026-04-05_a371ec04b054_market_env_rootcause.json`

- 本轮新增/修改完成
  - 新增：
    - `zservices/market_env/market_env_rootcause_report_service.py`
    - `tools/diagnostics/build_market_env_rootcause_report.py`
    - `tests/unit/zservices/market_env/test_rootcause_report_service.py`
    - `tests/tools/test_build_market_env_rootcause_report.py`
  - 更新：
    - `README.md`
    - `tools/readme-tools.md`

- 结果摘要
  - `V4` 总体语义一致率低于 `V2`，且低置信占比明显更高；
  - `V4` 不是所有指数都更差：`000300.SH` 语义一致率更好，但 4 个指数低置信都更差；
  - 聚类质量方面，`V4` 的 `silhouette_score` 与 `calinski_harabasz_score` 都低于 `V2`，更像特征空间/模型适配问题；
  - 轻量消融优先怀疑：`rally_from_60d_low`、`ma60_slope_20d`、`ma20_ma60_cross_recency`；
  - 消融链同时发现 `V4` 重建特征里存在非有限值，本轮已做对齐训练侧口径的清洗兜底，避免诊断工具被脏数据中断。
