# docs/quality/quality_gates.md

- 文件路径：docs/quality/quality_gates.md
- 文件名：README.md
- 文件职责：记录“质量门禁（Quality Gates）”的 SSOT（如覆盖率 baseline），避免拍脑袋阈值导致 CI 不可用。

## 覆盖率门禁（Coverage Gate）

- 背景：当前仓库覆盖率基线不高，但我们仍然需要一个“可落地”的质量门禁，避免覆盖率倒退。
- 做法：CI 读取 `reports/coverage/coverage.xml` 的 `line-rate/branch-rate`，并与 `docs/quality/coverage_baseline.json` 做对比：
  - 只允许“不低于 baseline”（no-regression）
  - 同时有一个保底下限（min_floor），防止意外大幅下降

## Shadow 离线评估门禁（Shadow Offline-Eval Gate）

- 背景：为了避免“上线后才发现 no_signals/no_orders 或指标倒退”，我们需要一个不依赖拍脑袋阈值的门禁口径。
- 做法：对一段固定的 shadow window 回放产物做 no-regression 对比：
  - 输入：`runtime_data/shadow_runs/.../summary.json` + `offline_eval_shadow.json`
  - SSOT baseline：`docs/quality/shadow_baseline.json`
  - 主指标：C（风险调整后收益，这里以 `sharpe_ratio` 为准）
  - 约束：稳定性/胜率代理（`empty_plan_days` + `max_drawdown` + `daily_win_rate`）
- CLI：
  - 生成/更新 baseline（仅在明确“提高门槛”时做）：`python tools/diagnostics/shadow_quality_gate.py --mode init-baseline --summary <...> --offline-eval <...>`
  - 检查是否回退：`python tools/diagnostics/shadow_quality_gate.py --mode check --baseline docs/quality/shadow_baseline.json --summary <...> --offline-eval <...>`

## 晋升/淘汰治理窗口（建议，不自动 enforce）

- 背景：README 中的“晋升/淘汰窗口”属于治理流程建议；为避免拍脑袋与误读为系统自动 enforce，我们把口径固化到 docs。
- 入口：`docs/quality/strategy_governance_windows.md`
- 原则：证据优先（offline_eval / promotion_evidence / trade_gate），人工审核/ack 优先，paper-only apply 不等于生产切换。

## 多 Trader 公平竞争/投票权重口径（facts-only）

- 背景：用户心智常把系统理解成“交易团队投票/仲裁官”。为避免误以为在重设计，我们把“当前已落地的代码事实 → 产物字段 → SSOT”对齐固化。
- 入口：`docs/quality/fair_competition_team_arbitration.md`
- 要点：混合融合（ensemble）+ 归一化投票份额（总和=1）+ 权重平滑 + TradingPolicy 抑制换手（赚钱语义优先）。
- 周评审一键产物（facts-only，monitoring-only，不自动改生产）：`docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/weekly_governance_review.py"`
- 新人/新 AI 入口（避免再造回测工具）：`docs/howto/team_gate_replay.md`
- 评估/回测/治理入口索引（防脑裂 SSOT）：`docs/howto/evaluation_entrypoints.md`

## 如何提高覆盖率

- 原则：优先补“赚钱关键链路”与“易回归链路”的测试（数据→评估→计划→执行），而不是为了数字写无意义用例。
- 提升方式：
  - 先新增/补齐 contracts + unit（接口/契约先行）
  - 再补关键路径 e2e（最小可验证闭环）
  - 每次显著提升后，更新 baseline 文件（作为下一阶段的新门槛）
