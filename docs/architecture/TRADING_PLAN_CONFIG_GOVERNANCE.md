# 文件路径：docs/architecture/TRADING_PLAN_CONFIG_GOVERNANCE.md
# 文件名：TRADING_PLAN_CONFIG_GOVERNANCE.md
# 文件职责：定义 `TradingPlanGenerationConfig` 的字段分层、SSOT 迁移边界与后续治理顺序，避免交易计划参数继续散落。

# 交易计划配置治理（Trading Plan Config Governance）

## 结论小结

- 目标：把 `TradingPlanGenerationConfig` 这张"大参数表"拆清楚，明确哪些字段属于正式生产配置、哪些只是代码兜底、哪些只该由测试或显式传参控制。
- 为什么要做：如果交易计划的仓位、证据门槛、候选池限制散在多处，后面你调策略时就容易"以为已经改了，实际上正式生成计划时没生效"，这会直接影响回测一致性、实盘稳定性和赚钱效率。
- 做完如何判断有没有用：看 3 件事--`config/config.json` 能不能一眼看清关键交易计划参数、生产路径是否减少裸 `TradingPlanGenerationConfig()`、Docker 内交易计划关键测试是否继续通过。
- 速查卡与变更检查清单已并入本文，不再单独维护第二套 howto 入口。

## 1）当前事实

- 当前目标类：`zservices/trading/trading_plan_generation_service.py::TradingPlanGenerationConfig`
- 当前字段数：`31`
  - 不是"40+ 字段"
  - 但已经足够形成配置治理压力
- 当前已接入 builder + SSOT 的字段：`19`
  - 入口：`_try_build_trading_plan_generation_config_from_ssot()`
  - SSOT：`config/config.json::trading_plan_generation.*`
- 当前仍只保留在 dataclass 默认值里的字段：`11`
- 当前还存在"绕过该 dataclass 直接读取 SSOT"的相邻配置
  - 例如：
    - `trading_plan_generation.position_sizing.*`
    - `trading_plan_generation.exit_policy.*`
    - `trading_plan_generation.rebalance_scheduler.*`
    - `trading_plan_generation.trade_executability_snapshot_gate.required_keys`
- 当前公共导入面很稳定
  - `TradingPlanGenerationConfig` 被 `zservices/`、`tools/`、`tests/` 多处直接导入和实例化
  - 这意味着：不能把"字段很多"简单等同于"适合马上大拆"

## 2）问题定义（准确口径）

- 这个问题存在
  - 但更准确的说法不是"全是硬编码"
  - 更准确的说法是：
    - 一部分业务默认值写在 dataclass 默认字段里
    - 一部分字段已接入 SSOT
    - 一部分相邻参数还在模块里直接读 SSOT
    - 一部分调用方继续直接 `TradingPlanGenerationConfig(...)`
- 人话解释
  - 现在像是"正式总表 + 部分后台开关 + 一些代码内默认答案"混在一起。
  - 这样短期还能跑，但以后你想调仓位、调证据门槛、调候选池范围时，很容易改漏，最后把赚钱证据跑偏。

## 3）当前结构 -> 目标结构

- 当前结构
  - `TradingPlanGenerationConfig`
    - 既承担稳定 public contract（对外稳定契约）
    - 又承担默认值仓库
    - 还承担部分正式生产配置入口
  - `trading_plan_generation.*`
    - 一部分通过 builder 装配
    - 一部分由子模块直接读 SSOT
- 目标结构
  - `TradingPlanGenerationConfig`
    - 保留稳定 public contract
    - 保留测试/兜底默认值
  - `config/config.json::trading_plan_generation.*`
    - 承接正式生产可调参数
  - 相邻子模块
    - 继续允许直接读 SSOT
    - 但必须在文档里明确"它不属于 `TradingPlanGenerationConfig` 字段面"

## 4）字段分层总表（30 个字段）

### A 类：已接入 SSOT，继续保留

- `max_position_size`
  - 现状：已接入 `trading_plan_generation.max_position_size`
  - 口径：单票仓位上限
- `target_gross_exposure`
  - 现状：已接入 SSOT
  - 口径：目标总暴露
- `exposure_cap`
  - 现状：已接入 SSOT
  - 口径：总暴露硬上限
- `max_orders_per_trader`
  - 现状：已接入 SSOT
  - 口径：每个 trader 的基础订单数上限
- `max_orders_per_trader_cap`
  - 现状：已接入 SSOT
  - 口径：动态订单膨胀上限
- `max_candidate_eval_per_trader`
  - 现状：已接入 SSOT
  - 口径：候选评估上限
- `candidate_ohlcv_lookback_days`
  - 现状：已接入 SSOT
  - 口径：本地 OHLCV 证据窗口
- `trader_rl_serving_registry_path`
  - 现状：已接入 SSOT
  - 口径：正式 RL 冠军注册表路径
- `enable_local_market_data_preflight`
  - 现状：已接入 `trading_plan_generation.enable_local_market_data_preflight`
  - 口径：生产底线护栏
- `local_market_data_max_insufficient_history_symbols`
  - 现状：已接入 SSOT
  - 口径：短历史个股容忍阈值
- `local_market_data_max_behind_symbols`
  - 现状：已接入 SSOT
  - 口径：数据落后个股容忍阈值
- `enable_offline_eval_weights`
  - 现状：已接入 SSOT
  - 口径：是否启用 offline-eval 权重链
- `offline_eval_horizon`
  - 现状：已接入 SSOT
  - 口径：offline-eval 权重主窗口；当前按 fair25d 作为 Trader 当前强弱判断主窗口；Team Gate 权重计算只读取该窗口
- `offline_eval_max_staleness_trading_days`
  - 现状：已接入 SSOT
  - 口径：offline-eval 新鲜度门禁
- `offline_eval_carry_forward_max_staleness_trading_days`
  - 现状：已接入 SSOT
  - 口径：兼容残留字段；当前正式 fallback 不再沿用旧权重，离线评估缺失/过期/质量不足时直接等权
- `market_env_weight_policy_path`
  - 现状：已接入 SSOT
  - 口径：显式研究/兼容 policy 产物路径；正式默认不消费该 policy 改权重
- `market_env_weight_policy_min_samples`
  - 现状：已接入 SSOT
  - 口径：显式研究 apply 的样本量门禁
- `market_env_weight_policy_clip`
  - 现状：已接入 SSOT
  - 口径：显式研究 apply 的权重乘数上下界
- `market_env_weight_policy_max_window_end_lag_days`
  - 现状：已接入 SSOT
  - 口径：显式研究 apply 的新鲜度门禁
- 团队席位预算权重
  - 现状：不提供 SSOT 模式开关
  - 口径：正式链固定读取同源 arbitration weights；权重源为 fair25d-only；scheduled offline-eval 默认只持续跟踪该窗口；证据可用则应用到 seat budget，证据不可用则等权保底并写 diagnostics
  - 隔离验证：`production_aligned_replay` 研究通道可用 `offline_eval_report_override_path` 将既有 offline_eval 证据复制到隔离 root 后再生成计划；验证 fair25d 时同时用 `offline_eval_horizon_override=25` 对齐消费口径；official 通道禁止这些 override
- MarketEnv->Trader 权重模式
  - 现状：不提供 SSOT 模式开关
  - 口径：正式默认 no-op，不再刷新/消费 MarketEnv policy 改 Team Gate 权重；显式研究 apply/shadow 仍可用 fair25d 或显式窗口做隔离对照；旧 5/20/60 只允许隔离 replay/compare 显式覆写

### B1 类：生产路径已收口，下一步重点减少裸实例化

- 当前已完成
  - 以上 `19` 个生产强相关字段已迁入 `config/config.json`
  - builder 已统一读取这些字段
  - `trader_rl_serving_mode` 已从正式配置面删除，避免交易计划主链继续承担中间 compare 职责
- 下一步重点
  - 继续减少正式路径中的裸 `TradingPlanGenerationConfig()`
  - 让生产链更多通过 builder 取值，避免"配置在 SSOT，消费者还在读代码默认"

### B2 类：先保留代码默认，但纳入专项文档治理

- `offline_eval_min_evidence_quality`
  - 原因：更像算法门槛，不建议立刻暴露成日常随手调参项
- `offline_eval_min_data_quality`
  - 原因：更像证据质量底线
- `offline_eval_min_plan_coverage`
  - 原因：更像评估可信度底线
- `offline_eval_max_low_quality_traders`
  - 原因：是团队证据容错策略，不宜先做成高频运营开关
- `offline_eval_weight_ema_alpha`
  - 原因：是平滑算法参数，过早进入 SSOT 容易把对照口径调乱
- `offline_eval_weight_max_delta_per_update`
  - 原因：是每次更新变化幅度限制，属于策略稳定性算法参数

- 当前固定治理口径
  - 这 `6` 个字段当前**不进入 UI 可编辑项**
  - 这 `6` 个字段当前**不进入 `config/config.json::trading_plan_generation.*`**
  - 这 `6` 个字段当前**只允许通过代码默认值或显式实验覆写**改变
- 为什么先不开放
  - 人话：这几项更像"算法内部的旋钮"，不是你日常想调仓位时应该碰的控制台按钮。
  - 如果过早开放，最常见后果不是"更灵活"，而是不同窗口、不同人、不同任务把证据门槛和平滑参数随手改来改去，最后离线对照结论不稳定，反而更难判断哪种策略真的更赚钱。
- 若未来确需迁入 SSOT，必须同时满足
  - 至少出现 **2 次以上** 明确业务场景，需要反复人工调这类阈值
  - 已有离线证据证明"开放该参数"能缩短验证周期，而不是只增加调参噪音
  - 必须按"成组迁移"处理，禁止单字段零散暴露
- 未来若迁移，推荐分组
  - `trading_plan_generation.offline_eval_quality_gate.*`
    - 包含：`offline_eval_min_evidence_quality / offline_eval_min_data_quality / offline_eval_min_plan_coverage / offline_eval_max_low_quality_traders`
  - `trading_plan_generation.offline_eval_weight_smoothing.*`
    - 包含：`offline_eval_weight_ema_alpha / offline_eval_weight_max_delta_per_update`

### C 类：保留代码默认或显式注入，不建议在本类再扩 SSOT

- `total_value_default`
  - 原因：更像 paper/测试兜底总资产，不应冒充正式账户资产入口
- `offline_eval_report_path`
  - 原因：是运行时产物路径，保留代码默认更稳；若未来要改，优先走统一 runtime path 治理
- `commission`
  - 原因：已借道 `config.backtest` SSOT 回填；不建议在 `trading_plan_generation.*` 再复制一份
- `slippage`
  - 原因：已借道 `config.backtest` SSOT 回填；避免两套手续费来源打架
- `cost_model_id`
  - 原因：更像成本模型语义标识，适合先保留代码默认并跟随成本模型契约治理

- 当前固定治理口径
  - `total_value_default`
    - 只允许作为 **paper/测试/缺省兜底**
    - 正式计划生成若缺少真实 `account_config`，应按主链契约 fail-fast，而不是偷偷拿这个值冒充真钱账户
  - `offline_eval_report_path`
    - 只允许作为 **运行时产物路径默认值**
    - 不进入 UI，不作为业务调参项
    - 若未来要治理，优先走 `runtime_data` 路径规范，而不是再扩一层交易计划业务配置
  - `commission / slippage`
    - 当前正式来源应继续以 `config.backtest` 为准
    - 允许显式传参做离线研究或特殊 compare
    - 禁止再在 `trading_plan_generation.*` 下复制第二份正式手续费配置
  - `cost_model_id`
    - 当前定位是"计划生成所用成本口径标签"
    - 允许保留代码默认
    - 若未来要扩展，优先跟随成本模型总契约治理，不单独在交易计划配置里扩散

## 4.1）剩余 11 字段的长期结论

- 我们想做什么
  - 把剩余 `11` 个字段未来该怎么管直接写死，避免以后新窗口、新人或新 AI 又把它们当作"想加就加到配置里"的普通参数。
- 为什么要做
  - 这些字段大多不是"今天想多买一点还是少买一点"的赚钱控制杆，而是证据质量、平滑算法、运行时路径和成本口径这类地基参数；如果随便开放，最容易造成"报告看起来更花，但真钱判断更乱"。
- 做完如何判断有没有用
  - 以后遇到新增参数时，只要能先套这份准入规则判断"该不该进 `TradingPlanGenerationConfig` / 该不该进 SSOT / 该不该进 UI"，就说明治理规则开始真正发挥作用了。

- 长期结论
  - `6` 个 B2 字段
    - 当前按"算法内部门槛"管理
    - 默认不进 SSOT
    - 默认不进 UI
  - `5` 个 C 字段
    - 当前按"兜底默认 / 运行时路径 / 其他 SSOT 来源 / 显式研究传参"管理
    - 默认不在 `trading_plan_generation.*` 扩第二份正式来源

## 4.2）未来新增参数准入规则（防再次散落）

- 新增参数前，必须先回答 5 个问题
  - 这个参数会不会直接影响"今天计划买多少、卖多少、看多少候选、用哪份证据"？
  - 这个参数是不是需要被运营/策略调优反复改，而不是只在开发调试时偶尔动一次？
  - 这个参数是不是已经在别的 SSOT 有正式来源？
  - 这个参数是不是其实属于 `position_sizing / exit_policy / rebalance_scheduler / trade_executability` 这些相邻子模块？
  - 这个参数如果暴露出来，会不会让离线对照口径更乱、而不是更容易判断哪种策略赚钱？

- 推荐落位规则（最省心）
  - **进 A 类 / 进 `config/config.json::trading_plan_generation.*`**
    - 条件：直接影响正式计划生成结果，且确实需要被反复稳定调优
    - 例子：仓位上限、总暴露、候选评估上限、offline-eval 主窗口
  - **进 B2 类 / 留代码默认**
    - 条件：更像算法质量门槛或平滑参数，日常不应频繁人工调
    - 例子：证据质量阈值、EMA 平滑参数
  - **进 C 类 / 走别处**
    - 条件：是运行时路径、成本模型标签、测试兜底值，或者已有其他正式来源
    - 例子：`offline_eval_report_path`、`commission`、`slippage`
  - **不进本类**
    - 条件：其实属于相邻模块自己的契约面
    - 例子：`position_sizing.*`、`exit_policy.*`、`rebalance_scheduler.*`

- 强约束
  - 禁止新增字段后"先加 dataclass，文档以后补"
  - 禁止为了图省事，把运行时路径、成本参数、研究开关都继续往 `TradingPlanGenerationConfig` 塞
  - 禁止把 B2/C 类字段直接做成 UI 可编辑项，除非先补契约文档、给出离线证据、并通过 Docker 验证

## 5）相邻但不属于本类字段面的 SSOT

- 下列配置虽然也属于 `trading_plan_generation.*`，但当前不属于 `TradingPlanGenerationConfig` 的 30 字段
  - `position_sizing.*`
  - `exit_policy.*`
  - `rebalance_scheduler.*`
  - `trade_executability_snapshot_gate.required_keys`
- 强约束
  - 后续禁止因为"都叫 trading_plan_generation"就把它们胡乱并回 dataclass
- 是否并回，必须以"是否需要稳定 public dataclass 契约"来判断

## 6）并入的速查卡与检查清单

- 已并入：
  - 速查卡（已并入）
  - 变更检查清单（已并入）
- 以后若要快速判断：
  - 参数该不该进 SSOT
  - 该不该进 UI
  - 该不该进 `TradingPlanGenerationConfig`
  - 改动前后最低限度要检查什么
  统一只看本文。

## 6）推荐治理顺序（最省心）

- 第一步：先固定字段归属
  - 本文档就是这一步
  - 先回答"这个字段以后该放哪"
- 第二步：已完成 B1 类字段迁移
  - `_try_build_trading_plan_generation_config_from_ssot()` 已扩展
  - 真正影响仓位、暴露、订单规模、证据窗口的参数已收口进 SSOT
- 第三步：逐步减少生产路径的裸 `TradingPlanGenerationConfig()`
  - 生产链优先改成统一走 builder
  - 测试/离线对照仍允许显式构造 dataclass
- 第四步：观察 B2 类是否真的需要开放到 SSOT
  - 没有明确业务收益前，不急着再开放一堆算法旋钮

## 7）不推荐方案（更复杂但短期收益低）

- 方案：立刻把 `TradingPlanGenerationConfig` 拆成多个 dataclass
- 当前不推荐原因
  - 公共导入面太稳定
  - 调整面会同时打到服务、工具、测试
  - 现在更大的问题不是"类名不好看"，而是"参数归属不清"

## 8）后续落地时的文件与职责

- `zservices/trading/trading_plan_generation_service.py`
  - 原有职责：交易计划生成稳定入口 + 最小稳定配置契约
  - 后续修改原因：扩展 builder 的 SSOT 覆盖范围，但不破坏 public surface
- `config/config.json`
  - 原有职责：项目主配置 SSOT
  - 后续修改原因：承接 B1 类正式生产调优参数
- `README.md`
  - 原有职责：项目总入口
  - 后续修改原因：给新人和后续 AI 一个明确的专项治理入口

## 9）验收口径

- 验收 1：任何人只看本文档，就能回答 30 个字段分别属于哪一类
- 验收 2：新增交易计划参数时，能先判断它应进 A/B1/B2/C 哪一类，而不是随手塞进 dataclass
- 验收 3：未来迁移 B1 类字段后，`config/config.json` 能更完整表达交易计划关键参数
- 验收 4：Docker 内交易计划关键测试继续通过，证明治理没有把正式赚钱主链改歪

## 10）当前结论（供后续引用）

- `TradingPlanGenerationConfig` 的问题存在
- "40+ 字段、全是硬编码"这个说法不准确
- 当前准确口径应写成：
  - 该 dataclass 当前有 `30` 个字段
  - 其中 `19` 个字段已接入 SSOT
  - 其中 `6` 个字段先保留代码默认并纳入专项文档治理
  - 其中 `5` 个字段应保留为代码默认或借道其他 SSOT/显式传参，不建议在本类再扩 SSOT
