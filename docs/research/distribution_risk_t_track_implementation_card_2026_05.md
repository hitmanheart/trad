# 文件路径：docs/research/distribution_risk_t_track_implementation_card_2026_05.md
# 文件名：distribution_risk_t_track_implementation_card_2026_05.md
# 文件职责：作为 `fix-yj-1 -> P2-T1 / P3-M1` 的独立实施卡，定义出货风险 `T轨` 的研究态、正式态、评估门槛与回退边界。

# 出货风险 T轨 实施卡（P2-T1 / P3-M1）

## 结论小结（北京时间 2026-05-31 01:36）

1. `T轨` 不是简单 UI 改动，而是“研究态盘前修订 -> 正式态盘前修订”的完整闭环，所以必须单独开卡。
2. 本卡统一承接 `P2-T1` 与 `P3-M1`，避免研究态和正式态拆成两套口径。
3. 通过标准必须先证明研究态有价值，再决定是否允许 `default = final`。

## 0. 文档关系

- 总方案：
  - `fix-yj-1.md`
- 对应工作项：
  - `P2-T1`
  - `P3-M1`
- 上游依赖：
  - `distribution_risk_daily_snapshot`
  - `distribution_risk_fact`

## 1. 目标

- 研究态：
  - 生成 `final_candidate`；
  - 记录和 `baseline` 的差异；
  - 评估盘前修订是否真的减少高风险票后续亏损或误伤。
- 正式态：
  - 只有在研究态达标后，才允许 `default = final`。

## 2. 为什么必须单独开卡

- 它会影响正式计划文件语义与 `default` 切换边界。
- 它横跨：
  - producer
  - 计划生成
  - `daily_signals`
  - UI 展示
  - 历史读法
- 这是典型“跨消费者 + 研究到正式晋级”的高风险项。

## 3. 实施边界

- 允许：
  - 研究态生成 `baseline / final / default` 三文件；
  - 做 diff、历史回放、门槛评估；
  - fail-closed 回退 `baseline`。
- 禁止：
  - 直接把研究态结果覆盖正式计划；
  - `09:00` 重跑全链；
  - 修改资金、订单、仓位主逻辑；
  - 把盘前修订变成盘中执行器。

## 4. 研究态最小交付

- 同日计划语义先按研究态跑通：
  - `baseline`
  - `final_candidate`
  - `default`
- 研究态固定边界：
  - `default` 在研究阶段仍保持指向 `baseline`
  - `final_candidate` 只用于研究对照、差异展示和历史评估
  - 不允许研究态直接把 `default` 切到 `final_candidate`
- `distribution_plan_adjustment` latest + history
- 明确记录：
  - 数据到齐状态
  - 修订命中股票
  - 动作差异
  - 原因摘要
  - fail-closed 原因
- `2026-05-30` 已落地的第一版最小闭环：
  - 已新增 `zservices/preflight/distribution_t_track_plan_adjustment_service.py`
  - 已新增 `zservices/preflight/distribution_risk_shared_loader.py`
  - 已支持：
    - `baseline` 缺失时 fail-closed
    - `default -> baseline` 回退保持
    - `default` 缺失但已存在时复制出 `trading_plan_baseline.json`
    - 龙虎榜 snapshot 就绪时生成 research-only `trading_plan_final.json`
    - 手动复核时可显式固定某一份历史 `distribution_risk_fact` 文件，避免同日 fact 后续重算造成重放漂移
    - 每次 adjustment history 会同步冻结一份实际使用的 `distribution_risk_fact` 副本，避免上游 history 清理后失去复核底稿
    - 手动复核入口可直接绑定某次 `distribution_plan_adjustment_history` 记录，优先复用其中冻结 fact 副本做重放
    - `runtime_data/distribution_plan_adjustment_last.json + history`
  - 当前第一版硬边界：
    - `default` 不切到 `final`
    - 不重跑正式全链
    - 对已持仓票只做目标仓位下调
    - 对高风险新买票只做移除/阻断
    - 对已调仓票暂不重建正式可执行卖单，只保留 research-only diff 事实
- `2026-05-31` 已补最小长窗评估证据：
  - 已新增 `zservices/preflight/distribution_t_track_long_window_eval_service.py`
  - 已支持：
    - 读取 `distribution_plan_adjustment_history`
    - 读取同窗 `baseline/final` 计划文件
    - 读取本地 `stock_daily`
    - 生成 `5日` 后验代理收益对照
    - 输出：
      - `runtime_data/research/distribution_t_track/distribution_t_track_long_window_eval_last.json`
      - `runtime_data/research/distribution_t_track/distribution_t_track_long_window_eval_history/*.json`
  - 当前第二版硬边界：
    - 仍然只做 research-only 长窗证据
    - 仍然不允许 `default = final`
    - 仍然不能冒充正式收益发布证据
  - 当前补充诊断：
    - `missing_future_return_window_count`
    - `missing_future_return_dates`
    - `available_trade_day_end`
  - 人话：
    - 可以直接看出“是没有修订动作”，还是“有修订动作，但本地未来日线还不够，所以暂时算不出 5日后验”
- `2026-05-31` 已补 history backfill / replay 串联服务：
  - 已新增 `zservices/preflight/distribution_t_track_backfill_service.py`
  - 已支持：
    - 批量串起 `snapshot -> fact -> adjustment`
    - 自动收口 `long_window_eval -> phase5_review -> formal_pre_review`
    - 对 `baseline_only` 窗口直接输出 `no_adjustment_reason_codes`
    - 复用 batch snapshot 读取，降低 replay/backfill 对 `structure_intent_report` 的重复扫描成本
    - 只写 research-only latest/history
  - 当前第三版硬边界：
    - 仍然不改正式 `default`
    - 仍然不改正式 scheduler / 资金 / 订单 / 仓位
    - 仍然只是研究样本补齐工具

## 5. 正式态前置门槛

- 最近 `6` 个月、至少 `120` 个交易日回放；
- 高风险票 `5日` 后验亏损有明显收敛；
- 总计划稳定性不显著恶化；
- `09:00` 数据未到齐场景已验证可稳定回退 `baseline`；
- UI 与 `daily_signals` 读 `default` 的路径无误。
- 当前代码事实：
  - `Phase 5` 读板已优先读取 `distribution_t_track_long_window_eval`；
  - `long_window_eval` 已显式区分：
    - `replayed_window_count`
    - `actionable_window_count`
  - `2026-05-31` 起已补最小 `formal pre-review` 只读产物：
    - `runtime_data/research/distribution_t_track/distribution_t_track_formal_pre_review_last.json`
    - 只读模拟 `formal_candidate / formal_active`
    - 只回答“当前是否具备进入 `formal_candidate` 的人工复核条件”
    - 不自动切 `default`
    - 不替代人工签出
    - 已接入人工审核中心 pending 提示，避免只在交易计划页里才能看到待签出状态
  - `2026-05-31` 已补 `TRADER_PLAN_EXPORT` 执行端 `formal_active` 护栏：
    - 请求 `formal_active` 时必须同时满足：
      - `distribution_t_track_formal_pre_review_last.review_status = ready_for_manual_formal_candidate_review`
      - `recommended_usage_boundary = formal_candidate`
      - `formal_candidate_ready = true`
      - `distribution_t_track_formal_active_manual_signoff_approved = true`
    - 任一条件缺失时自动降级为 `formal_candidate`，只生成 `final` 对照，不允许 `default = final`。
    - `09:00` 自动任务仍固定 `research_only`。
  - 当前仍不足以直接自动进入 `formal_active`，但已补执行端防误触发护栏。

## 6. 推荐实施顺序

1. 先只做 research-only `final_candidate`，且 `default` 继续保持 `baseline`。
2. 第一阶段默认先在 `watch_list` 范围内研究：
   - 当前持仓；
   - 当前候选池；
   - 必要人工观察票。
3. 再补差异历史与对照评估。
4. 先用 backfill / replay 补齐真实研究样本，优先提升 `actionable_window_count`。
5. 再扩长窗样本，逼近最近 `6` 个月 / 至少 `120` 个交易日回放。
6. 达标后再讨论正式 `default = final`。
7. 先生成 `formal pre-review` 只读结论，再决定是否进入人工 `formal_candidate` 签出。
8. 若未来允许 `formal_active`，必须带人工签出字段，且执行端会复核 pre-review ready 状态。
9. 正式化后补 fail-closed 与历史兼容测试。

## 7. 验证口径

- Docker/app：
  - `ruff check <files>`
  - `python -m py_compile <files>`
  - `pytest <targeted tests>`
  - `git diff --check -- <files>`
- 研究评估：
  - 近 `6` 个月回放
  - `baseline vs final_candidate` 对照
  - 修订命中票后验表现统计

## 8. 停止条件

- 若 `09:00` 数据到齐无法稳定判断；
- 若 diff 只能靠 UI 层临时拼接；
- 若正式化会要求重跑全链；
- 则停在 research-only，不进入正式态。

## 9. 完成后回写

- 回写 `fix-yj-1.md` 的：
  - `P2-T1`
  - `P3-M1`
  - `Phase 2`
  - `Phase 3`
  - `Phase 5`
