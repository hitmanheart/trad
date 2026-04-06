# 文件路径：fix-sectorenv-gpt.md
# 文件名：fix-sectorenv-gpt.md
# 文件职责：记录 sector_env 最小治理方案、当前代码事实、分阶段实施项、测试与验收口径，避免后续围绕板块环境能力脑裂开发。

## 0. 结论小结

- 我们想做什么（目标）
  - 给 `sector_env` 补一条“最小但真实可用”的治理闭环：能验证、能周度汇总、能让新人快速找到入口。
- 为什么要做（贴近炒股赚钱）
  - 板块环境是 RL、选股、交易计划会消费的上游事实。如果这层看起来很热闹，但没人知道数据是不是近似回放、有没有分层价值，就容易把不稳输入喂给真钱决策。
- 做完如何判断有没有用（验收）
  - Docker 内定向测试通过；
  - 生成 `runtime_data/sector_env_validation_last.json`（+ history）；
  - `runtime_data/weekly_governance_review_last.json` 能看到 `results.sector_env_validation` 摘要；
  - 新人能从 `README.md / PROJECT_CONTRACTS.md / tools/readme-tools.md` 找到正式入口。

---

## 1. 现状防脑裂（已核对）

- 当前已经存在的正式链路
  - 训练/校准入口：`zservices/market_env/sector_env_training_runtime.py`
  - 特征提供器：`zservices/sector/sector_feature_provider.py`
  - 运行时 latest：`runtime_data/sector_env_model_last.json`
  - RL 消费：`zservices/training/rl_training_runtime.py`
  - Observation 消费：`strategies/ai_traders/trader_stable_observation.py`
  - 周度环境串行任务：`market_env_training -> sector_env_training -> RL`

- 当前缺口
  - 缺少 `sector_env` 自己的验证闭环；
  - 缺少“member 快照其实是不是近似窗口”的明确边界；
  - 缺少 `weekly_governance_review` 对板块环境的只读摘要；
  - `tools/readme-tools.md` 里没有显眼登记 `sector_env` 正式验证入口。

- 当前不做的事（防过度设计）
  - 不新建第二套 `sector_env` 训练入口；
  - 不把 `sector_env` 升级成“独立第二交易大脑”；
  - 不在本轮引入新 UI 页面；
  - 不在本轮改 RL observation 维度。

---

## 2. 方案对比

### 方案 A：最小治理版（推荐）

- 做法
  - 复用现有 `SectorFeatureProvider` 与 `sector_env_model_last.json`；
  - 新增 `sector_env_validation` 服务与 CLI；
  - 接入 `weekly_governance_review`；
  - 同步更新 README / 契约 / 工具索引 / 测试。
- 优点
  - 最省心；
  - 改动小；
  - 能最快回答“板块环境当前到底能不能放心引用”。
- 缺点
  - 暂时还不是像 `market_env` 那样更重的多维验证闭环。

### 方案 B：独立重模型治理版（备选，不推荐当前推进）

- 做法
  - 把 `sector_env` 做成更复杂的多目标模型与更重周报。
- 不推荐原因
  - 成本高；
  - 本地板块成员历史并不完整，先做重模型容易把“历史近似”伪装成“高精度事实”；
  - 与当前“先跑通最小可验证闭环”的项目阶段不符。

---

## 3. 推荐实施项

### P1 文档与入口收口

- 状态：`已完成`
- 工作项
  - 在 `README.md` 增加 `sector_env` 验证入口；
  - 在 `docs/architecture/PROJECT_CONTRACTS.md` 写清 `sector_env_validation` SSOT 契约与周治理聚合位置；
  - 在 `docs/architecture/MODEL_VERSION_REGISTRY.md` 补 `sector_env` 验证入口说明；
  - 在 `tools/readme-tools.md` 登记正式诊断工具。
  - 在 `README.md / docs/howto` 同步把 RL 正式 observation 示例从 `d1_observation_v5` 更新为 `d1_observation_v8_sector10`，避免新人继续按旧默认口径跑。

### P2 新增 `sector_env_validation`

- 状态：`已完成`
- 工作项
  - 新增 `zservices/sector/sector_validation_service.py`
  - 新增 `tools/diagnostics/build_sector_env_validation.py`
  - 生成：
    - `runtime_data/sector_env_validation_last.json`
    - `runtime_data/sector_env_validation_history/*.json`
- 最小回答问题
  - 板块 summary facts 是否有基础分层价值；
  - 当前板块 member 快照是否只是“近似窗口”；
  - 当前能否当作 `governed reference`（治理级正式引用）使用。

### P3 evidence gate（边界门）

- 状态：`已完成`
- 工作项
  - 显式写出：
    - `member_snapshot_fallback_used`
    - `member_snapshot_earliest_anchor_used`
    - `member_snapshot_effective_date`
    - `member_snapshot_proxy_window_used`
    - `ready_for_governed_reference`
    - `claim_boundary`
- 业务意义
  - 避免把“当前 member 快照回看历史窗口”的近似做法误当成正式高可信历史证据。
  - 同时明确告诉后续人：这不是“少跑一次下载”，而是上游 `ths_member` 天生更像“当前全量快照”，旧历史无法真实反补。

### P4 接入周治理

- 状态：`已完成`
- 工作项
  - 在 `zservices/preflight/weekly_governance_review_service.py` 增加：
    - `results.sector_env_validation`
    - `artifacts.sector_env_validation_last`
    - `artifacts.sector_env_validation_history`

### P5 测试脚本修订

- 状态：`已完成`
- 工作项
  - 新增：
    - `tests/unit/zservices/sector/test_sector_validation_service.py`
    - `tests/tools/test_build_sector_env_validation.py`
  - 修订：
    - `tests/services/test_weekly_governance_review_service.py`

### P6 废弃代码/脚本清理

- 状态：`本轮无需删除`
- 说明
  - 当前是补治理闭环，不是替换旧入口；
  - 未发现需要安全删除的重复 `sector_env` 正式脚本。

### P7 向前积累快照工具

- 状态：`已完成`
- 工作项
  - 新增 `tools/diagnostics/archive_sector_snapshot_once.py`
  - 作用：手工归档一次最新 `ths_index / ths_member`，防止未来继续扩大历史快照缺口
- 重要边界
  - 只允许归档“当前快照”
  - 不允许伪造 `2026-03` 之前的历史板块成员

### P8 RL 板块 14 维成熟度审计

- 状态：`已完成`
- 审计结论
  - 当前 `14` 维不是“都成熟可用”：
    - 可继续保留为 `facts-only` 观察输入的主干字段：
      - `sector_pct_change / sector_turnover_rate / sector_count`
      - `industry_net_amount / concept_net_amount`
      - `sector_heat_level_code / sector_heat_strength / sector_heat_persistence / sector_breadth_ratio / sector_concentration_hhi`
    - 当前明确偏弱或空壳的字段：
      - `industry_net_amount_rate / concept_net_amount_rate`
      - `industry_moneyflow_strength / concept_moneyflow_strength`
- 已核对证据
  - 最近正式 RL 训练 manifest 中：
    - `sector_pct_change / sector_turnover_rate / sector_heat_strength / sector_breadth_ratio` 覆盖率约 `99.5%+`
  - `runtime_data/sector_env_validation_last.json` 中：
    - `industry_moneyflow_strength / concept_moneyflow_strength` 最近一年 `nunique=1`，实际为常数列 `0`
    - `sector_heat_persistence / sector_concentration_hhi` 已出现基础分层价值
    - `sector_heat_level_code / sector_heat_strength / sector_breadth_ratio` 当前尚未观察到稳定分层价值
  - 正式样本抽查中：
    - `industry_net_amount_rate / concept_net_amount_rate` 覆盖率为 `0%`
- 业务解释（人话）
  - 现在不是“板块维度全都不能用”，而是“有一批字段已经能当观察事实，有一批还只是占位或弱信号”；
  - 如果把空壳字段也当强因子继续喂 RL，模型会更容易学到假规律。

### P9 `SectorHeatAnalyzer` 兼容边界

- 状态：`已完成`
- 当前判断
  - `SectorHeatAnalyzer` 不是死代码；
  - 但它当前只剩 `MarketEnvJudgeService.analyze_sector_heat()` 这条兼容/展示入口在用，不属于 `sector_env` summary facts 正式主链。
- 推荐动作
  - 当前不直接删除；
  - 先冻结为 `legacy-compatible adapter`（人话：老接口还靠它转一下，新主链不要再依赖它）；
  - 未来若 `IMarketEnvJudge.analyze_sector_heat` 无正式消费者，可再安排退役。

### P10 板块资金流弱字段退役与候选字段研究入口

- 状态：`进行中`
- 当前事实
  - 旧 4 个字段：
    - `industry_net_amount_rate`
    - `concept_net_amount_rate`
    - `industry_moneyflow_strength`
    - `concept_moneyflow_strength`
  - 已在正式 RL 主链中禁用，并在注册表中标记为 `deprecated`
  - 新候选字段家族：
    - `flow_balance_ratio`
    - `net_amount_per_company`
  - 为了保留“行业 / 概念”两域，研究落地为 4 个 concrete 字段：
    - `industry_flow_balance_ratio`
    - `industry_net_amount_per_company`
    - `concept_flow_balance_ratio`
    - `concept_net_amount_per_company`
- 当前边界
  - 本轮只允许进入 `research-only`
  - 初筛入口统一为：`tools/build_sector_moneyflow_feature_research.py`
  - 初筛方法统一复用 `ICIR` 同口径统计，不允许另写第二套口径

--- 

## 4. 契约与验收口径

- 契约 1：只读复用现有正式链路
  - `sector_env_validation` 只能读取：
    - `SectorFeatureProvider`
    - `runtime_data/sector_env_model_last.json`
    - 本地 unified sector raw 数据
  - 禁止再造第二套板块 summary 口径。

- 契约 2：只做 facts-only，不改生产语义
  - 验证报告只产出事实与边界；
  - 禁止直接改写训练 latest、交易计划或 RL 行为。

- 契约 3：遇到 member 历史近似，必须显式降级口径
  - 若 `member_snapshot_effective_date > data_start_date`，必须写：
    - `member_snapshot_proxy_window_used=true`
    - `ready_for_governed_reference=false`
    - `claim_boundary=research_only_member_snapshot_proxy`

- 验收命令（正式口径：Docker）
  - 单测：
    - `docker compose exec -T app sh -lc "cd /app && pytest -q -o addopts='' tests/unit/zservices/sector/test_sector_validation_service.py tests/tools/test_build_sector_env_validation.py tests/services/test_weekly_governance_review_service.py"`
  - 实际生成：
    - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/diagnostics/build_sector_env_validation.py"`

---

## 5. 给后续 AI / 新人的一句话提醒

- `sector_env` 现在已经有正式训练 latest，但这不等于“已有完整治理闭环”。
- 以后若想增强板块环境，优先沿 `sector_env_validation -> weekly_governance_review -> 文档入口` 这条线补证据，不要另起第二套脚本或第二套页面。
