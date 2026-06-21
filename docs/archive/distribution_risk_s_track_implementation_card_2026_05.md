# 文件路径：docs/archive/distribution_risk_s_track_implementation_card_2026_05.md
# 文件名：distribution_risk_s_track_implementation_card_2026_05.md
# 文件职责：归档 `fix-yj-1 -> P2-S1` 的 S轨 research-only 历史实施卡；仅保留历史追溯，不再作为当前实施入口。

# 出货风险 S轨 历史实施卡（P2-S1，已退役归档）

## 归档说明（北京时间 2026-06-21 17:20）

1. `S轨` 已完成安全退役：实现文件与专属测试已删除，Phase 5 不再读取 `distribution_s_track_*` 产物。
2. 当前只保留 `summary.optional_retired_candidate_tracks=["s_track"]` 作为历史标记；不得把本卡解读为当前 selector 降权、正式调仓或训练接线入口。
3. 历史 runtime latest/history 可用于追溯旧研究结论，但不得接入正式交易、训练、资金、订单、仓位或调度主链。

## 结论小结（北京时间 2026-05-31 10:39）

1. `S轨` 必须单独开卡，因为它会触碰 selector 候选质量研究，不能和 `T轨/R轨/D轨` 混推。
2. 本卡先只做研究态降权，不允许直接进正式选股链。
3. 只有当候选质量改善有独立统计支持时，才有资格讨论正式接线。

## 当前状态

- 状态：`已退役归档`
- `2026-05-31` 已落地最小 research-only compare：
  - `zservices/preflight/distribution_s_track_selector_compare_service.py`
  - latest/history：
    - `runtime_data/research/distribution_s_track/distribution_s_track_selector_compare_last.json`
    - `runtime_data/research/distribution_s_track/distribution_s_track_selector_compare_history/*.json`
  - 当前最小动作：
    - 读取 `distribution_risk_fact + stock_selection_history + 本地 stock_daily`
    - 对 `high / critical` 风险候选做只读剔除对照
    - 新增 research-only soft downweight 视图：
      - `critical -> 0.0`
      - `high -> 0.5`
      - `medium -> 0.75`
      - `low / unknown -> 1.0`
    - 保留旧剔除字段，同时新增 `downweighted_future_return_5d_mean` 与 `delta_downweighted_vs_baseline_future_return_5d_mean`
    - 计算 `open->open` 可执行口径 `5日` 后验收益均值
- `2026-05-31` 已补长窗 backfill 聚合：
  - `zservices/preflight/distribution_s_track_backfill_service.py`
  - latest/history：
    - `runtime_data/research/distribution_s_track/distribution_s_track_backfill_last.json`
    - `runtime_data/research/distribution_s_track/distribution_s_track_backfill_history/*.json`
  - 已支持：
    - 批量串起 `distribution_risk_daily_snapshot -> distribution_risk_fact -> distribution_s_track_selector_compare`
    - 生成 `120` 窗级别的 research-only 汇总
    - 汇总 soft downweight 长窗指标：
      - `downweighted_actionable_window_count`
      - `downweighted_improved_window_count`
      - `downweighted_future_return_5d_mean`
      - `delta_downweighted_vs_baseline_future_return_5d_mean`
    - 刷新 `Phase 5` 时优先读取 `S轨` 长窗 backfill 证据，而不是退回单日 compare
    - `Phase 5` 已优先使用 soft downweight 指标作为 `S轨` 主读法；缺失时才回退旧的 `high/critical` 剔除指标
  - 当前真实长窗读板摘要：
    - `replayed_window_count = 120`
    - `actionable_window_count = 56`
    - `improved_window_count = 38`
    - `improved_window_rate = 0.6786`
    - `delta_future_return_5d_mean = 0.0001114`
- 当前仍未做：
  - 正式 selector 接线

## 0. 文档关系

- 总方案：
  - `docs/archive/fix-yj-1-summary-archive.md`
- 对应工作项：
  - `P2-S1`
- 上游依赖：
  - `distribution_risk_daily_snapshot`
  - `distribution_risk_fact`

## 1. 目标

- 研究“高出货风险票降权后，selector 候选质量是否更好”。
- 不研究盘前计划修订。
- 不研究 RL 输入。

## 2. 实施边界

- 允许：
  - 研究态候选降权；
  - 离线 compare；
  - 候选命中质量统计。
- 禁止：
  - 正式 selector 直接降权；
  - 绕过既有 stock pool / selector 主链；
  - 用 `T轨` 结果替代 `S轨` 结论。

## 3. 最小研究设计

- 输入：
  - `distribution_risk_fact`
  - 既有 selector 候选结果
- 研究动作：
  - 保留 `high / critical` 风险候选只读剔除对照
  - 新增 soft downweight 对照：按风险层给候选后验收益加权，只写研究产物，不改变 selector 输出
- 第一阶段范围：
  - 先限于已有候选池命中的 `watch_list` 范围样本；
  - 不额外扩成全市场扫描研究。
- 输出：
  - 候选变化清单
  - 命中股票后续 `5日` 质量对照
  - 被剔除票的后验表现统计

## 4. 评估门槛

- 高出货风险票误入比例下降；
- 候选 `5日` 表现改善达到预设阈值；
- 不因为过度剔除导致候选池明显变薄。

## 5. 验证口径

- Docker/app：
  - `ruff check <files>`
  - `python -m py_compile <files>`
  - `pytest <targeted tests>`
  - `git diff --check -- <files>`
- 研究对照：
  - 原 selector 候选 vs 降权候选
  - 近 `6-12` 个月样本对照

## 6. 停止条件

- 若风险事实与 selector 候选时间轴对不齐；
- 若只有少量命中样本，无法形成稳定统计；
- 则停在研究层，不进入正式 selector。

## 7. 完成后回写

- 回写 `docs/archive/fix-yj-1-summary-archive.md` 的：
  - `P2-S1`
  - `Phase 2`
  - `Phase 5`
