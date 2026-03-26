<!--
文件路径：docs/howto/rl_d2_1_backfill_checklist.md
文件名：rl_d2_1_backfill_checklist.md
文件职责：整理历史 `my/fix-rl-2.md` 中 D2-1 稳定性补票窗口、优先级、基准 run_id 与执行约束
-->

# D2-1 稳定性补票清单

## 目标

- 我们想做什么：把 `D2-1` 后续还值得补的稳定性窗口，整理成清晰清单。
- 为什么做：这样后面补回归护栏时，不会因为临时翻历史 run 而选错窗口、混错 `selection_symbols.json`，从而误判 RL 是否真的稳定，影响真钱判断。
- 做完如何判断有没有用：只要打开这份清单，就知道“先补哪天、补什么、复用哪组 run_id、哪些窗口不能混搭”。

## 当前状态总表

- `2026-03-13`
  - 状态：`✅ 硬证据 + ✅ same-seed repeat + ✅ selection reuse`
  - canonical 样板：
    - baseline：`227de7cf1483`
    - same-seed repeat：`71ebf74c26ce`
    - selection reuse：`673f141cc639`
  - 结论：当前最完整的默认连续动作 canonical 样板窗口
- `2026-03-11`
  - 状态：`✅ 硬证据 + ✅ same-seed repeat + ⏳ selection reuse 待补`
  - 当前建议：下一轮若补 `D2-1`，优先补这一天的 `selection reuse`
- `2026-03-10`
  - 状态：`✅ 硬证据 + ✅ same-seed repeat + ✅ selection reuse`
  - 已知 selection reuse batch：`0ec0d0ac6e49`
- `2026-03-06`
  - 状态：`✅ 硬证据 + ⏳ same-seed repeat 待补 + ⏳ selection reuse 待补`
  - 推荐基准组（固定这组，禁止混搭）：
    - `stable`：`rl_stable_20260314_085234_45`
    - `trend`：`rl_trend_20260314_090644_45`
    - `opportunistic`：`rl_opportunistic_20260314_092244_45`
    - `explorer`：`rl_explorer_20260314_094055_45`
- `2026-03-12`
  - 状态：`🟨 准硬证据`
  - 边界：可证明链路没坏，但不宜作为发布级硬证据窗口

## 推荐顺序

- 第 1 步：优先补新的可用 3 月硬证据窗口
- 第 2 步：补 `2026-03-11` 的 `selection reuse`
- 第 3 步：补 `2026-03-06` 的 `same-seed repeat / selection reuse`

## 为什么这样排

- `2026-03-13` 已经够厚，当前主要矛盾不再是“主链会不会漂”。
- `2026-03-11` 只差一刀 `selection reuse`，最容易补成完整样板。
- `2026-03-06` 还有历史多组 run 并存的问题，必须最后做，而且必须固定同一组 run_id。

## 执行约束

- 正式命令环境：
  - `docker compose exec -T scheduler_iofast sh -lc "<cmd>"`
- 正式核对环境：
  - `docker compose exec -T app sh -lc "<cmd>"`
- 最少核对字段：
  - `profitability`
  - `net_return_fee_min0`
  - `net_return_fee_min5`
  - `sharpe_like`
  - `max_drawdown`
  - `eval_episodes`
  - `quality_gate`
  - `evidence_gate`

## 风险提醒

- `2026-03-06` 不能混不同 suffix 的 `selection_symbols.json`
- 不要为了补 `D2-1` 而抢掉 `D2-action` 主线时间
- 任何补票结果都只能说明“底盘稳不稳”，不能单独包装成“RL 已经成熟会赚钱”
