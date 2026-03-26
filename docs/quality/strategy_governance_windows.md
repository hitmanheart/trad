# 文件路径：docs/quality/strategy_governance_windows.md
# 文件名：strategy_governance_windows.md
# 文件职责：定义“对照策略/候选改动”的晋升与淘汰窗口口径（治理建议 + SSOT 证据入口），避免拍脑袋；本文件不引入自动 enforce，仅指导 evidence→review→ack→paper/publish。

- 结论小结（面向真实赚钱，低复杂度）
  - 不使用“固定阈值拍脑袋”：优先采用 baseline no-regression（与 coverage/shadow gate 同套路），把“是否更好”落到可回放证据。
  - 主指标：C（风险调整后收益；当前系统以 `sharpe_ratio` 为主口径）。
  - 约束：稳定性（`max_drawdown` 不恶化、换手不过度、`empty_plan_days` 不回退；胜率可用 `daily_win_rate` 作为代理）。
  - 评审窗口采用“两层”：
    - 日级：固定 trading-days horizon（推荐 20）用于快速发现倒退与 no_signals/no_orders 风险（shadow gate）。
    - 周级：以每周最后一个交易日为 window_end（ISO week），用于“晋升/淘汰建议”的稳定性判断（避免单周偶然性）。

- 1) 适用范围与边界（强约束）
  - 适用：MoE 选股排序策略对照、TradingPolicy 调参候选、candidate_generation 治理候选等。
  - 不适用：任何“自动切换生产交易语义”的动作（生产切换必须发布级：代码+git）。
  - 本文件仅定义“建议与证据口径”，不要求系统自动 enforce；paper lane 的 apply 也必须先人工 ack。

- 2) 证据 SSOT（输入/输出）
  - 日级（快速门禁，发现倒退）
    - shadow window 产物：`runtime_data/shadow_runs/.../summary.json` + `offline_eval_shadow.json`
    - gate baseline：`docs/quality/shadow_baseline.json`（no-regression）
  - 周级（评审与晋升建议）
    - 离线评估：`runtime_data/trading_plan_offline_eval_last.json`（+ `runtime_data/trading_plan_offline_eval_history/*`）
    - 门禁对照：`runtime_data/trade_gate_offline_compare_last.json`（+ history）
    - 晋升证据：`runtime_data/promotion_evidence_last.json`（+ history）
    - 人工 ack：`runtime_data/manual_review_ack.json`（+ history；ack 仅记录，不得触发生产自动切换）

- 3) 窗口定义（Contract First）
  - horizon（trading days）：离线评估使用的交易日长度（例如 5/20/60）。
  - window_end：评估窗口的结束日期（YYYY-MM-DD，必须是交易日）。
  - 周级 window_end 口径：同一 ISO week 内，取该周“最后一个可用交易日”（参考 `tools/backfill_weekly_offline_eval_history.py::_pick_weekly_window_ends`）。

- 4) 推荐口径（最小可落地，不复杂）
  - 日级（shadow gate）
    - 默认 horizon：20 trading days
    - 目标：只做 no-regression（不比 baseline 更差），避免你需要给绝对阈值。
    - 失败含义：属于真实语义（可能是数据缺口/策略退化/门禁过严），禁止伪造指标。
  - 周级（晋升/淘汰建议）
    - 建议观察窗口：最近 6 个周窗口（约 6 周）作为“稳定性判断”的最小样本；不足则只给出“观察中”。
    - 晋升建议（不自动 apply）：
      - 连续周窗口内：C 指标不回退（或显著改善）
      - 且稳定性约束不恶化：max_drawdown 不更差、换手不过度、计划空产物不过多
    - 淘汰建议（不自动删除）：
      - 连续周窗口明显更差（或长期负贡献），进入“可删除候选”（到期人工清理，保持仓库干净）

- 5) 运行入口（facts-only，不触网）
  - 周末离线评估（与 scheduled 路径一致的一次性自检）：
    - `python tools/run_weekend_offline_eval_once.py`
  - 回填历史周窗口（开发/验证用，真实运行回测，不造假）：
    - `python tools/backfill_weekly_offline_eval_history.py --weeks 12`
  - trade gate 对照（preview recommendation vs 回测表现）：
    - `python tools/trade_gate/offline_compare.py --window-mode trading_days --window-days 20`
  - 日级 shadow no-regression gate：
    - 见 `docs/quality/quality_gates.md`（shadow gate 章节）

- 6) 停止条件（本文件的“完成”定义）
  - 文档口径与代码事实一致（证据 SSOT 路径存在且可生成）。
  - README 只保留“入口与关键口径”，细节下沉到 docs，避免脑裂与误操作。
