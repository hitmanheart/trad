# 文件路径：docs/research/distribution_risk_d_track_implementation_card_2026_05.md
# 文件名：distribution_risk_d_track_implementation_card_2026_05.md
# 文件职责：作为 `fix-yj-1 -> P2-D1` 的独立实施卡，定义出货风险在下游 held / exit / 风险解释方向的研究边界、评估方式与正式冻结边界。

# 出货风险 D轨 实施卡（P2-D1）

## 结论小结（北京时间 2026-05-31 00:39）

1. `D轨` 必须单独开卡，因为它面向 held / exit / 风险解释等下游策略，容易和正式执行链混淆。
2. 本卡第一阶段只做研究态风险证据增强，不直接接入正式执行链。
3. 若研究证据不强，允许长期停留在解释层，不强推生产。

## 历史状态（北京时间 2026-05-31 06:36）

> 2026-06-21 更新：`D轨` 已退役归档，不再进入 Phase 5 活跃门槛、RL research 主页面、人工审核待办、trading_plan_brief、review_case_pack 或 promotion review。D轨 producer / backfill / formal pre-review 实现与专属测试已删除；本文仅保留历史实现来路，不能作为当前活跃推进入口解读。下文“已新增 / 已接入”均为历史记录，不代表当前仓库仍有可调用入口。

1. 最小 research-only held/exit compare 已落地。
2. 已补 `D轨` 长窗 backfill runner，能按历史持仓日批量回放 `5日` 后验对照。
3. `Phase 5` 已支持 `D轨` 优先读取 backfill 长窗证据，而不是只盯最新一次 compare。
4. `2026-05-31` 已补 research-only 历史样本扩窗：
   - `D轨 backfill` 现在会优先读取正式 `runtime_data/accounting/account_snapshot_history`；
   - 并在 research-only 下安全合并 `runtime_data/reset_archives/*/runtime_data__accounting/account_snapshot_history`；
   - 同日样本按日期去重，正式账本优先，不覆盖正式账本。
5. `2026-05-31` 真实样本根因已查明：
   - 原先 `D轨` 只把 `held + high/critical` 视作 `exit/reduce candidate`；
   - 但当前 `27` 个历史持仓窗口里，持仓票风险几乎都落在 `medium / low`，没有 `high/critical` 持仓；
   - 因此旧口径会把真实有风险的持仓全部压成 `observe`，导致 `actionable_window_count=0`；
   - 已按 research-only 口径分层为：
     - `critical -> held_exit_candidate`
     - `high -> held_reduce_candidate`
     - `medium + confidence_score >= 0.5 -> held_reduce_candidate`
     - `medium + risk_score >= 45 且 confidence_score >= 0.35 -> held_reduce_candidate`
     - 其余弱证据 `medium -> observe`
   - 该修订只服务 `D轨` 研究解释层收口，不改正式执行链。
6. 最新真实回放结果：
   - `replayed_window_count = 120`
   - `actionable_window_count = 59`
   - `improved_window_count = 42`
   - `held_reduce_candidate_count = 125`
   - `delta_future_return_5d_mean = -0.02647647444386239`
   - `phase5_promotion_view = positive_research_signal_with_long_window_support`
7. `2026-05-31` 已补 `medium` 持仓解释层收口：
   - `distribution_d_track_exit_compare` 已升级为 `v2`；
   - 每个 `medium` 持仓行新增 `medium_held_research_hint`；
   - summary 新增：
     - `medium_held_reduce_hint_count`
     - `medium_held_observe_only_count`
   - 既有 history 只读抽样显示：
     - `medium_held_total = 124`
     - `medium_reduce_hint_count = 111`
     - `medium_observe_only_count = 13`
     - `medium_reduce_hint_return_mean = -0.003828003075356263`
     - `medium_observe_only_return_mean = 0.011035833483703258`
   - 人话：`medium` 不再被一刀切当作减仓候选；低置信、低风险分的 `medium` 先停留在观察。
8. 当前结论已从“证据偏薄”推进到：
   - `D轨` 已具备长窗 research-only 正向证据；
   - 但仍只支持解释层 / 候选层继续研究；
   - 还不支持直接进入正式 held / exit 执行链。
9. `2026-05-31` 起已补 `D轨 formal pre-review`：
   - 已新增 `zservices/preflight/distribution_d_track_formal_pre_review_service.py`
   - 输出：
     - `runtime_data/research/distribution_d_track/distribution_d_track_formal_pre_review_last.json`
     - `runtime_data/research/distribution_d_track/distribution_d_track_formal_pre_review_history/*.json`
   - 当前最小动作：
     - 复用 `distribution_d_track_exit_compare + distribution_d_track_backfill + distribution_phase5_gate_review`
     - 只回答“当前是否已具备进入人工正式复核的条件”
     - 仍不允许直接接 held / exit 正式执行链
   - 当前固定边界：
     - 只做 pre-review
     - 不自动生成正式减仓/退出
     - 不替代人工签出
     - 不得单独得出正式执行放行结论
   - `2026-05-31` 已继续接入：
     - `runtime_data/trading_plan_brief_last.json.distribution_d_track_formal_pre_review`
     - `runtime_data/review/review_case_pack_last.json.governance_summary.distribution_d_track_formal_pre_review`
     - `runtime_data/review/review_case_pack_last.json.governance_summary.analysis_appendix_references[*].key=distribution_d_track_formal_pre_review`
     - 人工审核中心 pending 提示
   - 当前作用：
     - `D轨 formal pre-review` 不再只停留在 `RL研究专项`
     - 正式复盘 / 简报链也能看到同一张只读 pre-review 卡

## 0. 文档关系

- 总方案：
  - `docs/archive/fix-yj-1-summary-archive.md`
- 对应工作项：
  - `P2-D1`
- 上游依赖：
  - `distribution_risk_daily_snapshot`
  - `distribution_risk_fact`

## 1. 目标

- 研究出货风险对下游策略的真实帮助：
  - held 风险解释
  - exit 候选提示
  - 复盘读板增强
- 第一阶段不改正式订单、仓位、资金行为。

## 2. 实施边界

- 允许：
  - 风险解释增强；
  - held / exit 候选研究；
  - 只读历史对照。
- 禁止：
  - 直接改正式卖出执行；
  - 直接触发自动清仓；
  - 把解释层提示包装成正式交易裁决。

## 3. 最小研究设计

- 输入：
  - `distribution_risk_fact`
  - 既有 held / exit 相关读板或历史产物
- 第一阶段范围：
  - 先围绕 `watch_list` 命中票做解释增强与 exit 候选研究；
  - 不扩成全市场逐票解释工程。
- 输出：
  - 命中票风险解释摘要
  - exit 候选排序对照
  - 命中后续亏损收敛或解释增益统计

## 4. 评估门槛

- 风险解释明显更贴近后验事实；
- 或命中票后续亏损收敛有统计支持；
- 否则停留在只读解释层。

## 5. 验证口径

- Docker/app：
  - `ruff check <files>`
  - `python -m py_compile <files>`
  - `pytest <targeted tests>`
  - `git diff --check -- <files>`
- 研究验证：
  - 命中票历史回看
  - 风险解释前后对照

## 6. 停止条件

- 若研究只能依赖盘中执行；
- 若无法证明解释增益或亏损收敛；
- 则不进入正式执行链。

## 6A. 下一步重点

- 先看 `distribution_d_track_formal_pre_review.review_status` 是否已进入人工正式复核就绪；
- 即便进入人工复核，也只能讨论“解释层 / advisory 输入是否值得受控试点”，不能直接接正式 held / exit；
- 若未来要让 `D轨` 真正影响正式动作，必须另立执行链契约、人工签出、回滚路径和 Docker 验收。

## 7. 完成后回写

- 回写 `docs/archive/fix-yj-1-summary-archive.md` 的：
  - `P2-D1`
  - `Phase 2`
  - `Phase 5`
