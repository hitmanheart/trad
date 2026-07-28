# 文件路径：docs/quality/fair_competition_team_arbitration.md
# 文件名：fair_competition_team_arbitration.md
# 文件职责：以“facts-only”的方式对齐当前系统的“多 Trader 公平竞争 → 投票权重 → Team 融合 → 执行约束（TradingPolicy）”口径，
#          避免误以为在重设计；并给出可回放证据路径（SSOT/产物）与周评审的最小操作入口。

## 结论小结（先看这段就够用）

- 当前系统已经落地“公平竞争 + 投票权重 + team 决策”的主干闭环：不是从零重设计。
- 最终决策口径（赚钱语义优先、且与现有实现一致）：
  - 决策模式：采用“混合融合（ensemble）+ 归一化投票份额（总和=1）”，不做“单一 Trader 接管”。
  - 权重证据优先级：先读生产 fair25d；生产样本不足时读研究链 current-incumbent fair25d；两边都不可用才退回四 trader 中性等权保底，避免生产 25d 计划不足时展示误导性强弱结论。
  - `equal_weight`（同 universe 等权组合）只作人工显式诊断参照，默认自动证据链不生成，也不作为资金/席位权重主信号。
  - 权重更新节奏：证据驱动刷新；周内不乱跳（平滑 + 单次变化上限），避免频繁调仓吞噬收益。
- “双重仲裁官”的现实对应：
  - 第一层：离线评估（offline_eval）产出/更新仲裁权重（投票权）。
  - 第二层：TradingPolicy（执行约束/换手抑制/风控）决定“能不能下单、怎么下单、是否需要减仓”，避免全仓乱换。
- MarketEnv / 历史 AutoGen 口径不破坏公平竞争：
  - MarketEnv 的 multiplier 默认已退役/no-op：不再影响生产权重；Team Gate 长窗研究也不再观察 shadow/apply 效果。
  - 历史 AutoGen champions 链路已退出当前正式主链，因此当前公平竞争只讨论 `trader` 自身信号 + 仲裁权重，不再存在“第二套冠军策略源”。

## 1) 你脑海里的“交易团队投票”在代码里的对应关系（facts-only）

- “各 trader 提案/讨论” = 各 trader 独立产出候选与信号（风格差异来自各自模型/规则/数据侧证据）。
- “投票权重” = 由离线评估 SSOT 驱动的仲裁权重（归一化后总和=1），用于 team 融合。
- “team 最终交易计划” = 将各 trader 的信号按仲裁权重融合，生成 default/team plan。
- “仲裁官/双层闸门”
  - 仲裁权重（听谁更多）：`zservices/trading/trading_plan_generation_service.py` 内 Phase B2。
  - 执行约束（能否交易/如何调仓）：default/team plan 会应用 TradingPolicy（抑制换手、避免机械清仓）。

### 研究评测与生产资金为什么故意不同

- **生产链**的目标是让下一阶段的团队账户争取更高的风险调整后收益。因此它读取已成熟的 fair25d 证据，按动态仲裁权重影响 Team Signals 融合和 seat budget，再配合平滑与单次变动上限，避免因短期波动频繁大幅换仓。
- **隔离研究 fair25d**的目标是回答“某一 trader/RL 模型本身是否比另一模型更强”，不是模拟生产账户的最终收益最大化。它固定使用 `evaluation_seat_allocation_mode=equal_seat`：隔离 20 万账户总风险预算为 90%，四个正式 seat 各占 22.5%，并同时固定 Team Signals 融合权重与 seat budget。
- 这样做是为了消除资金倾斜带来的混杂因素：若强 trader 因上一窗口表现获得更多资金，本窗口收益会同时反映“模型能力”和“资金更多”，无法公平比较 challenger 与 incumbent。固定等席位后，差异主要来自模型/信号、同源选股、执行和风控语义。
- 边界不可倒置：研究 `equal_seat` 不会读取、写入或覆盖正式仲裁权重 SSOT；生产动态权重也不得回填研究窗口。研究 fair25d 只有在证据完整时，才可作为**下一阶段**生产权重的二级输入。
- `equal_seat` 不等于同 universe 股票组合诊断的 `equal_weight`。前者固定四个 trader 的资金条件；后者只用于人工显式的股票组合诊断，默认不参与资金分配或模型晋级。
- 入口、字段和产物定位见 [`docs/howto/team_gate_replay.md`](../howto/team_gate_replay.md) 与 [`docs/howto/evaluation_entrypoints.md`](../howto/evaluation_entrypoints.md)。

## 2) 关键代码链路（当前结构 → 目标结构）

- 当前结构（已存在）
  - 选股快照（per trader）：`runtime_data/stock_selection_history/{YYYY-MM-DD}_stock_selection_by_trader.json`
  - Team 融合生成信号（Phase B3-2）：
    - 入口：`zservices/trading/trading_plan_generation_service.py:4187`
    - 行为：trader signals → arbitration weights → fused signals
  - 仲裁权重加载（Phase B2）：
    - 入口：`zservices/trading/trading_plan_generation_service.py:1330`
    - 关键语义：权重归一化（总和=1）：`zservices/trading/trading_plan_generation_service.py:1404`
    - 抖动抑制（赚钱语义优先：减少 churn/交易成本）：
      - EMA 平滑与单次变动上限：`zservices/trading/trading_plan_generation_service.py:1967`
  - TradingPolicy 只对 default/team plan 生效（避免全仓乱换）：
    - 入口：`zservices/trading/trading_plan_generation_service.py:4788`

- 目标结构（本阶段不重构，只补“口径可解释 + 可回放证据”）
  - 目标：让“公平竞争/投票/调仓抑制”在产物 diagnostics 中可直接看到、可周复盘。
  - 动线（最小入侵）：
    - 不改 team 融合算法与权重更新算法
    - 增加：治理视图（分档展示）+ 周评审一键报告（facts-only）+ 最小测试

## 3) 关键 SSOT / 产物对照（你用这些文件验收“是不是已落地”）

- 当日交易计划（最终 team plan 的证据）
  - `reports/trader_plans/{YYYY-MM-DD}/trading_plan_final.json`
  - 你关心的字段（示例路径）：
    - `diagnostics.arbitration_weights.weights`：各 trader 的归一化投票份额（总和=1）
    - `diagnostics.trading_policy`：TradingPolicy 的证据、参数与执行结果（facts-only）
- 离线评估证据（权重的主要证据源）
  - `runtime_data/trading_plan_offline_eval_last.json`（+ `runtime_data/trading_plan_offline_eval_history/*`）
- 研究链二级证据（生产 fair25d 不足时才允许读取）
  - `runtime_data/production_aligned_replay_runtime__research_current_incumbents_fair25d_*_200kacct.json`
  - 对应 replay last 与 `runtime_data/trading_plan_offline_eval_history/*_trading_plan_offline_eval.json`
  - 新证据通过统一契约校验后，调度只保留当前通道的 runtime / replay last / history；被替代通道立即删除，避免人工按文件名误读旧结果。
- 仲裁权重 SSOT（记录当前生效权重与 evidence_source，避免证据不足时误用旧收益）
  - `runtime_data/trading_plan_arbitration_weights_last.json`（+ history 目录）
- MarketEnv→Trader 校准策略
  - producer 已删除；历史 `runtime_data/market_env_trader_weight_policy_last.json`（+ history）若仍存在，只是本地陈旧遗留，不再维护、不再作为当前证据输入。

## 4) “两天策略变化大怎么调仓？”（现状回答，不发明新机制）

- 生产侧已具备“抑制剧烈变化”的两道护栏：
  - 护栏 A：仲裁权重更新是“平滑 + 单次变动上限”，防止权重一天内跳变过大。
  - 护栏 B：default/team plan 会应用 TradingPolicy（换手/预算/风控），避免机械清仓与全仓换股。
- 这意味着：
  - 不是“今天冠军接管 → 明天换另一套全仓”，而是“多 trader 融合 + 平滑迁移”。

## 5) MarketEnv 与历史 AutoGen：如何不破坏“公平竞争”

- MarketEnv
  - 现状：校准 policy producer 已删除；生产链和 Team Gate 长窗研究不读取该 policy 改权重。
  - 理由：固定 multiplier 容易抬权无证据 trader，降低整体可控性；当前统一用 fair25d offline_eval / arbitration weights 做资金和机会分配。
- 历史 AutoGen champions
  - 当前口径：该链路已从正式主链删除，不再给不同 trader_type 推送冠军策略。
  - 当前影响：公平竞争只比较 `trader RL` 自己的信号质量与离线证据，不再需要额外处理 AutoGen 的策略源干预。

## 6) 周评审（最小可执行入口，手动/调度都可）

  - 目标：每周用“历史证据（offline_eval_history）”复盘：
    - 谁在当前阶段表现更稳/更赚钱（C 为主 + 稳定性约束）
    - 权重是否需要调整（由证据驱动，而不是拍脑袋）
    - 是否出现“证据缺失/数据质量差/覆盖不足”导致生产 fair25d 不可用、研究链 fallback 或四 trader 中性等权保底
- 推荐执行（容器内，若你按 README 的方式运行服务）：
  - 一键生成本周治理产物（人工/研究复核）：`docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/weekly_governance_review.py"`
  - 自动运行：默认 cron 已停止；如需恢复，必须先确认仍有真实消费者和复核价值。
  - 产物（facts-only；MarketEnv policy 默认不再被生产链消费，其他治理产物不自动改生产语义）：
    - `runtime_data/governance/walk_forward_governance_report_last.json`（+ md + history）
    - MarketEnv→Trader policy：producer 已删除；不再生成/刷新。
    - `runtime_data/trading_policy_tuning_last.json`（+ history；不自动写入 `config/system/trading_policy_config.json`）
    - `runtime_data/weekly_governance_review_last.json`（+ history；周评审聚合回执/索引）
