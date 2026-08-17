# 文件路径：docs/architecture/POSITION_GOVERNANCE.md
# 文件名：POSITION_GOVERNANCE.md
# 文件职责：定义项目当前正式仓位控制机制、参数分层、已知缺口与离线对照方法，避免把训练参数、风险护栏、账户预算与执行约束混为一谈。

# 仓位治理总图（Position Governance）

## 结论小结

- 目标：把项目里"今天到底是谁在管仓位"讲清楚，避免以后讨论"该不该提仓位"时，各自拿一层参数当全部真相。
- 为什么要做：仓位是最直接影响赚钱弹性和回撤速度的控制杆；如果把训练环境参数、风险硬闸、账户预算、执行层限制混着看，最容易出现"该重仓时不敢上、该保守时反而过重"的后果。
- 做完如何判断有没有用：以后任何人只看本文件，就应能回答 3 个问题--正式单票基线是谁、账户级预算是谁、最终订单为什么比原始目标更小。

- 当前正式结论：
  - `config/config.json::trading_plan_generation.max_position_size=0.3` 是当前 canonical 计划生成的**正式单票基线**。
  - `TradingPlanGenerationConfig.max_position_size=0.1` 只是 SSOT 缺失或读取失败时的代码 fallback，不是当前正式配置。
  - 但它**不是唯一**决定最终仓位的规则；正式主链至少还叠加了：
    - 总暴露控制；
    - PositionSizing 缩放；
    - 风险硬闸；
    - 席位/账户预算；
    - 订单执行可行性。
  - `config.risk_management.max_position_size=0.4` 属于**风险管理基线**，不等于"今天单票就能买到 40%"。
  - `zservices/training/*::_DEFAULT_SEAT_SYMBOL_COUNT=8` 属于**RL 训练环境参数**，不等于"正式交易今天一定持有 8 只票"。
  - `zcore/algorithms/constraint_handler.py` 的 `30% / 前5大 50%` 当前不能直接视为正式交易计划主链约束。

## 1）当前结构 -> 目标结构

- 当前结构
  - `TradingPlanGenerationConfig`
    - 负责计划生成基线：单票上限、总暴露目标、订单数上限等。
  - `effective_limits`
    - 负责把"计划基线"转成"当天有效总暴露/有效订单数"。
  - `position_sizing`
    - 负责波动率 cap 与 `kelly_cap_only / bayes_kelly` 缩放。
  - `RiskManager`
    - 负责基于回撤/日亏/连亏的风险硬闸。
  - `seat_state_snapshot / approved_buying_power`
    - 负责账户/席位级新增买入力约束。
  - `order_builder`
    - 负责现金、手数、手续费、价格缺失等执行层约束。

- 目标结构
  - 对外只保留一份"正式仓位治理地图"。
  - 任何参数调整前，都先判断它属于：
    - 计划生成基线；
    - 风险管理；
    - 账户预算；
    - 训练环境；
    - 执行层。
  - 默认导出链路应能稳定把 `seat_state_snapshot` 前置喂给 trader，而不是只在读板/回放里存在。

- 迁移动线
  - 第一步：先用本文档固定当前真实边界。
  - 第二步：补齐默认正式链路的 `seat_state_snapshot` 前置注入。
  - 第三步：再做多档位仓位对照实验。
  - 第四步：最后才决定是否提高单票上限。

## 2）正式仓位控制链（按先后层级）

### A. 计划生成基线层

- 入口：
  - `config/config.json::trading_plan_generation.*`
  - `zservices/trading/trading_plan_generation_service.py::TradingPlanGenerationConfig`
- 当前关键值：
  - 正式 SSOT：`max_position_size=0.3`
  - 代码 fallback：`max_position_size=0.1`
  - `target_gross_exposure=1.0`
  - `exposure_cap=0.9`
  - `max_orders_per_trader=3`
  - `max_orders_per_trader_cap=15`
- 人话：
  - 这层回答的是"默认想买到多重、总共想上多少仓、基础上允许几笔单"，是第一层，不是最后一层。

### B. 当天有效总暴露层

- 入口：
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_effective_limits.py`
- 当前口径：
  - 当天有效总暴露不是固定 100%；
  - 会被以下因素共同约束：
    - `target_gross_exposure`
    - `exposure_cap`
    - `market_env_cap_factor`
    - `TradingPolicy` 推导出的 `target_cash_ratio`
- 人话：
  - 就算计划基线写着"目标满仓"，当天盘面差、策略建议多留现金时，实际总仓位也会被压低。

### C. 团队/默认计划分配层

- 入口：
  - `zservices/trading/trading_plan_generation_service.py::_redistribute_target_positions`
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py`
- 当前口径：
  - 团队融合后，会把目标总暴露再分配到具体股票；
  - 分配时仍受 `max_position_size` 单票上限约束。
- 人话：
  - 这层回答的是"总共想投出去的钱，最后怎么分到每只票"。

### D. PositionSizing 缩放层

- 入口：
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py`
- 当前口径：
  - 当前正式默认配置：
    - `config/config.json::trading_plan_generation.position_sizing.mode_requested=market_regime_position_overlay_v1`
  - 当前正式主路径：
    - `market_regime_position_overlay_v1`
    - 人话：先按市场风险四档 cap 做 split-only 安全上限，不默认走 `auto/Bayes`
  - `auto` 仍是受支持的显式请求模式：
    - 会根据 `runtime_data/position_sizing_mode_policy_last.json` 的证据决定走：
      - `kelly_cap_only`
      - `bayes_kelly`
    - 若校准/后验证据不够，会显式降级到更保守路径。
  - 但当前读法必须区分：
    - `auto/Bayes` 代表"系统具备这条受治理能力"
    - 不代表"当前正式默认已经切回 auto/Bayes"
  - 当前并不只是"0.7~1.0 shrink"：
    - 可能因波动率 cap 收缩；
    - 可能因 bucket/posterior 再收缩；
    - 极强后验下也允许受控小幅放大。
- 人话：
  - 这层回答的是"同样 10% 基线，这只票今天到底该买满、少买一点"；当前正式默认先走市场风险上限主路径，`auto/Bayes` 仍属于需要显式请求或未来重新签出的受治理模式。

### E. 风险硬闸层

- 入口：
  - `strategies/risk/risk_manager.py::RiskManager.get_hard_risk_limits`
- 当前口径：
  - 读取 `config.risk_management.*`
  - 重点字段包括：
    - `max_peak_drawdown`
    - `max_daily_drawdown`
    - `max_daily_loss`
    - `max_position_size`
    - `max_consecutive_losses`
  - 输出：
    - `status`
    - `effective_position_limit`
    - `trade_permissions`
    - `risk_score`
  - Phase A 起：
    - `daily_loss / daily_drawdown` 超线：`status=risk_blocked`，但 `trade_permissions.allow_reduce_sell=true`
    - 仅 `peak_drawdown` 超线：`status=risk_capped`，进入保守恢复，不再永久全冻结
- 人话：
  - 这层不是"平时默认买 40%"，而是"当回撤/亏损危险时，把你今天还能加多少仓直接压下来"；同时要保留"该减仓时还能卖"的保命能力。

### F. 席位/账户预算层

- 入口：
  - `zservices/trading/team_account_exposure_service.py`
  - `zservices/trading/team_seat_budget_snapshot_service.py`
  - `strategies/ai_traders/trader_runtime_support.py::apply_buy_side_seat_state`
- 当前口径：
  - 系统已经支持：
    - `approved_buying_power`
    - `deployable_cash`
    - `reserved_cash`
    - `committed_capital`
    - `constraints_applied`
  - trader 在收到 `plan_inputs.default.portfolio_context.seat_state_snapshot` 后，会把买入动作改成：
    - `blocked`
    - `limited_buy`
    - `active_buy`
- 关键现状：
  - `team_seat_budget` 当前本身仍是 `preview` / `facts-only`；
  - 默认导出链路还需要继续确认并补强"生成信号前就稳定喂入 `seat_state_snapshot`"。
- 人话：
  - 这层回答的是"这个席位今天到底还有没有新增子弹、就算看好也最多还能加多少"。

### G. 执行可行性层

- 入口：
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py`
  - `backtest/engine/real_daily_backtest.py`
- 当前口径：
  - 订单层还会继续检查：
    - 现金是否够；
    - 手续费后是否够；
    - A 股一手约束；
    - 价格是否存在；
    - 可交易性快照是否齐全。
- 人话：
  - 就算上游目标仓位算出来了，最后能不能真的落成订单，还要过这一层。

## 3）哪些值容易被误读

- `config/config.json::trading_plan_generation.max_position_size=0.3`
  - 正确理解：当前正式计划生成的单票基线；最终目标仓位仍受后续各层共同约束。
  - 常见误读：它就是今天唯一单票上限，或把代码 fallback `0.1` 误当成当前正式值。

- `risk_management.max_position_size=0.4`
  - 正确理解：风险层基准阈值，用于算 `effective_position_limit`。
  - 常见误读：今天系统默认允许单票买到 40%。

- `_DEFAULT_SEAT_SYMBOL_COUNT=8`
  - 正确理解：RL 训练环境观测槽位参数。
  - 常见误读：正式计划必须持有 8 只票。

- `constraint_handler.py` 中的 `0.30 / 0.50`
  - 正确理解：历史/其他链路的约束处理器口径。
  - 常见误读：当前正式交易计划主链已经按它直接控仓。

## 4）当前确认存在的缺口

- 缺口 1：仓位概念多层并存，容易误判
  - 后果：讨论"该不该提仓位"时，大家可能分别在说不同层。

- 缺口 2：账户级预算约束能力已经有，但默认正式链路是否稳定吃满，仍需继续收口
  - 后果：你以为系统已经有"账户级防冲动重仓"，实际某些默认路径里可能还没完全前置生效。

- 缺口 3：live 主链里缺少一个清晰、单独命名的"集中度护栏总开关"
  - 后果：后续若直接提高单票上限，回撤和拥挤风险可能先于收益改善。

- 缺口 4：历史上把 `status != ok` 直接等价成"所有交易都冻结"
  - 后果：系统会把"禁止新买"和"允许卖出保命"混为一谈，回撤后容易长期锁死。

## 4.1）Phase A 正式收口

- 统一消费口径
  - `trading_plan_generation_service_generate.py`
  - `trading_plan_generation_service_order_builder.py`
  - `team_seat_budget_snapshot_service.py`
  - 以上模块今后都不应再用 `status != ok` 直接推导"全部冻结"，而应优先消费：
    - `trade_permissions.allow_new_buy`
    - `trade_permissions.allow_reduce_sell`
    - `trade_permissions.permission_mode`

- 当前推荐解释
  - `sell_only`
    - 人话：不准继续买，但允许卖出保命。
  - `capped_reentry`
    - 人话：账户还处在大回撤恢复期，不是彻底解封，只能用更小仓位试探恢复。

## 4.2）Phase B 最小恢复治理

- 当前结构
  - `RiskManager`
    - 先给出"硬风控事实"：
      - `risk_blocked`
      - `risk_capped`
      - `trade_permissions`
  - `trading_plan_generation_service_generate.py`
    - 再根据当天证据，决定 `risk_capped` 是：
      - 继续 `sell_only`
      - 进入 `capped_reentry_l1`
      - 进入 `capped_reentry_l2`

- 目标结构
  - 风险硬闸仍然保命优先；
  - 恢复节奏只在计划生成层做一层最小叠加；
  - 不把恢复逻辑分散到订单层、预算层各写一遍。

- 迁移动线
  - 第一步：保留 `risk_blocked` 不放开；
  - 第二步：只对 `risk_capped` 做恢复分层；
  - 第三步：把恢复证据落进计划诊断与回放证据链；
  - 第四步：再观察是否需要更长周期的恢复节奏优化。

- 当前正式语义
  - `risk_blocked`
    - 保持 `sell_only`
    - 人话：日内风险已经太大，只能卖出保命，不能恢复买入。
  - `risk_capped + 证据弱`
    - `permission_mode=sell_only`
    - 人话：根因还是历史峰值回撤恢复期，但今天大盘/账户还没明显止跌，不允许试探恢复。
  - `risk_capped + 证据一般`
    - `permission_mode=capped_reentry_l1`
    - 单票有效上限不高于正式基线的 25%
    - 人话：只允许先拿很小仓位试水。
  - `risk_capped + 证据较强`
    - `permission_mode=capped_reentry_l2`
    - 单票有效上限不高于正式基线的 50%
    - 人话：允许更大一点的恢复，但仍比正常期保守。

- 当前不建议做的事
  - 不建议把恢复节奏直接交给 RL 决定
    - 原因：这属于系统性风险治理，黑盒误判的代价太高。
  - 不建议引入多周级复杂状态机
    - 原因：现阶段更需要最小可验证闭环，而不是重设计。

## 5）当前不建议直接做的事

- 不建议把代码 fallback `0.10` 当成正式 SSOT，或再次把正式 `max_position_size=0.30` 无证据上调。
  - 原因：`0.10` 只是配置缺失时的保守 fallback；正式值为 `config/config.json::trading_plan_generation.max_position_size=0.30`，最终目标仍会被市场风险 cap、总暴露、账户预算和执行约束继续限制。

- 不建议把训练参数当 live 风控参数
  - 原因：训练时"看 8 只票"不等于实盘就该持有 8 只票。

- 不建议把历史约束文件直接当正式主链依据
  - 原因：会把历史设计、实验约束、当前生产语义混在一起。

- 不建议把 MarketEnv 低置信直接升级为空仓或总暴露硬门。
  - 当前事实：MarketEnv `behavior_gate.allowed=false / reason=market_env_low_confidence_noop` 仍是诊断态，不改变行为；正式市场风险 overlay 另读指数风险事实并已在 `2026-08-14` 给出 `extreme_risk / cap=0.15`。
  - 原因：低置信既可能出现在继续下跌前，也可能出现在反弹早期；当前没有跨窗口证据证明硬性空仓能提高收益风险比。

- 不建议新增一条粗暴总暴露硬门来替代机会识别。
  - 已有只读同源对照（`2026-07-16`、25 个交易日，目标总暴露 `1.0` 对 `0.8`）中，收益由约 `-4.02%` 变为约 `-5.56%`，最大回撤只改善约 `0.22` 个百分点，且现金/投入路径没有稳定改善。
  - 该证据只支持继续观察“减少坏入场”，不支持把总暴露阈值固化为正式行为，也不支持宣称 selector 或 RL 因此变强。

## 6）推荐改进方案

### 推荐方案（最省心）

- 保持当前正式风险链不变，先做两件事：
  - 继续验证默认正式导出链路的 `seat_state_snapshot` 前置注入是否稳定；
  - 对市场风险 cap、总暴露、买入资格分别做单变量离线对照，不把三者混成一个“市场差就空仓”的规则。
- 好处：
  - 先确认已有护栏真正被消费，再决定是否需要新的行为；避免用未经证明的硬门错过反弹。
- 代价：
  - 在证据不足时仍会保留少量受控交易，不会立刻变成全仓或全空。

### 备选方案（更强但更复杂）

- 做统一 `Position Governance` 总控层，把以下概念全部显式 SSOT 化：
  - 单票上限；
  - 总暴露；
  - 同票拥挤；
  - 行业/题材拥挤；
  - 前 N 大集中度；
  - 席位新增买入力。
- 好处：
  - 后续任何仓位治理都更透明。
- 代价：
  - 实施成本更高，不适合现在立刻大改。

## 7）四档离线对照怎么做

- 当前正式推荐：**不是先做真钱，不是先做纸面交易，而是先做"同一份计划输入、同一份本地数据、同一份回测引擎"的离线对照。**

### 7.1 这是不是纸面交易

- 不是把"未来真钱结果"直接拿来试。
- 更准确说法：
  - 它是**基于已落盘 trading plan SSOT 的离线回放/离线评估**；
  - 执行口径用的是 `backtest/engine/real_daily_backtest.py`；
  - 语义是 **T+1 开盘执行**，不是随手写个玩具模拟器。
- 人话：
  - 这更像"用正式回测口径回放过去一段时间，如果当时把仓位改大/改小，结果会怎样"。

### 7.2 项目里有没有成熟回测机制

- 有，而且当前已经收口到统一评估主链：
  - 执行口径：`backtest/engine/real_daily_backtest.py`
  - 统一入口：`strategies/ai_traders/unified_training_evaluator.py`
  - 交易计划离线评估：`zservices/trading/trading_plan_offline_evaluation_service.py`
  - 仓位模式对照：`zservices/trading/position_sizing_mode_offline_compare_service.py`
- 人话：
  - 不是"顺手写个脚本跑一下"，而是已经有正式入口、正式产物路径、正式回放语义。

### 7.3 仓位对照怎么做

- 当前项目已有正式模式对照工具，原本用于 `kelly_cap_only vs bayes_kelly`；新对照必须一次只改变一个职责内变量：
  - 市场风险 cap：`off` 与当前正式 `market_regime_position_overlay_v1`；
  - 总暴露预算：只显式改变 `target_gross_exposure_off/on`，两侧 PositionSizing 和 RebalanceScheduler 必须完全相同；
  - 不把固定“每周一次买入”、任意仓位倍率或 MarketEnv 低置信空仓混入同一实验。
  - `tools/submit_position_sizing_mode_offline_compare_request.py`
  - `zservices/trading/position_sizing_mode_offline_compare_service.py`
- 若要做"单票上限四档位"对照，推荐沿用同一套路，不新造第二套脚本：
  - 固定同一批 `window_end`
  - 固定同一批 snapshot
  - 固定同一回测 horizon（默认 `60` 交易日）
  - 只改变 `TradingPlanGenerationConfig.max_position_size`
- 推荐档位：
  - `0.10`
  - `0.15`
  - `0.20`
  - `0.25`
- 推荐观察指标：
  - `total_return`
  - `max_drawdown`
  - `sharpe_ratio`
  - `trade_count`
  - `turnover_cost_ratio`
  - `plan_coverage_ratio`
  - `same_symbol / industry / theme crowding`
- 人话：
  - 不是问"仓位大一点会不会更爽"，而是看"多赚的收益，值不值得换来更大的回撤和更高的折腾成本"。

### 7.4 回测时间范围和股票范围有没有规划

- 当前项目里已经有可复用窗口文件：
  - `runtime_data/window_ends_position_sizing_last12.txt`
  - `runtime_data/window_ends_position_sizing_52.txt`
- 建议分两层：
  - **第一层（快验）**：最近 `12` 个 `window_end`
  - **第二层（稳验）**：最近 `52` 个 `window_end`
- 股票范围建议：
  - 不手工另选股票；
  - 直接复用每个 `window_end` 当时已落盘的：
    - `runtime_data/stock_selection_history/{window_end}_stock_selection_by_trader.json`
    - `reports/trader_plans/*`
- 人话：
  - 这样最公平，因为比较的是"同一天本来系统就想交易的那批票"，而不是事后挑一组更漂亮的股票。

### 7.5 这种回测耗时长吗

- 取决于你跑几层：
  - 单窗口：通常可接受；
  - 12 窗口 × 4 档位：中等耗时；
  - 52 窗口 × 4 档位：会明显更久。
- 耗时主要来自：
  - 生成多套计划；
  - 做多窗口 offline_eval；
  - 读取本地行情与交易日历；
  - 输出 history / batch 报告。

### 7.6 有没有低风险加速方案

- 有，推荐按下面顺序跑：

- **加速方案 1：先跑 12 窗口，再决定要不要上 52**
  - 收益：先拿方向性结论，避免一开始就烧很久。

- **加速方案 2：固定 `scheduler_iofast` 容器**
  - 收益：重 I/O 更稳，和当前项目长跑口径一致。

- **加速方案 3：开启 `resume`**
  - 现成支持：
    - `--resume`
    - `--continue-on-error`
  - 收益：
    - 断点续跑；
    - 某个窗口报错也不影响整批作业；
    - 相同参数会按 fingerprint 跳过已完成窗口。

- **加速方案 4：复用 offline_eval cache**
  - 正式长跑默认快层根路径：
    - `POSITION_SIZING_MODE_OFFLINE_COMPARE_OFF_EVAL_CACHE_ROOT=/tmp/position_sizing_mode_offline_compare/off_eval_cache`
  - 慢层回退目录（仅未显式配置时）：
    - `runtime_data/position_sizing_mode_offline_compare_off_eval_cache`
  - 收益：
    - 相同输入不重复做同一份离线评估。

- **加速方案 5：第一轮先不开 52 窗口，不上更多花哨维度**
  - 第一轮只比较：
    - 单票上限档位
    - 固定 `apply_mode=enforce`
    - 固定 horizon=`60`
    - 固定已有 snapshot/window_end
  - 收益：
    - 先拿到"方向正确还是错误"的结论，不把实验空间做爆。

## 8）建议的实施顺序

- 第 1 步：确认默认正式链路在生成最终信号前稳定注入当前 live `seat_state_snapshot`；该快照只负责账户/席位可用资金事实，不替代市场机会判断。
- 第 2 步：保持正式 `max_position_size=0.30` 和现有 `market_regime_position_overlay_v1` 不变，先读取每个交易日实际风险桶、有效单票 cap、总暴露、现金和买入结果。
- 第 3 步：若仍需研究，只允许一次改变一个职责内变量：市场风险 cap、总暴露预算或买入资格；复用现有隔离 offline compare，固定 selector、RL serving、账户、费用、T+1 和窗口输入。
- 第 4 步：只有跨不重叠窗口同时改善收益/回撤/尾部损失，并能解释反弹漏失与执行路径，才提出正式行为变更；证据不足时保持当前正式链，不把 MarketEnv 低置信直接变成空仓规则。

## 9）验收口径

- 文档验收：
  - 新人读完本文档，能回答"单票基线是谁、风险硬闸是谁、账户预算是谁、训练参数是谁"。

- 评估验收：
  - 四档结果必须给出：
    - 回测窗口；
    - 扣费后收益；
    - 最大回撤；
    - 交易次数；
    - 换手/成本；
    - 拥挤/预算变化。

- 决策验收：
  - 只有当更高仓位档位在多窗口下仍体现"收益改善 > 回撤与折腾成本恶化"时，才考虑正式提仓位。
