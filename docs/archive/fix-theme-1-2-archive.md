# 文件路径：docs/archive/fix-theme-1-2-archive.md
# 文件名：fix-theme-1-2-archive.md
# 文件职责：归档 `fix-theme-1` 与 `fix-theme-2` 的关键信息，保留后续可执行最小口径。

# fix-theme-1/2 归档执行摘要（收口版）

## 0. 文档定位

- 本文档是 `fix-theme-1.md` 与 `fix-theme-2.md` 的合并归档版。
- 只保留后续工作真正需要的信息：边界、现状、证据、重启条件、最小执行命令。
- 若与 `DESIGN.md`、`AGENTS.md`、`docs/architecture/PROJECT_CONTRACTS.md` 冲突，以后者为准。

## 1. 已完成事项（事实）

- `fix-theme-1` 已完成：
  - 5A：`trading_plan_brief.theme_structure_brief` 只读交付。
  - 5B：research-only 预约卡与诊断链路建立。
  - `anchored / anchored_extended` 已冻结，不再推进。
- `fix-theme-2` 已完成：
  - 建立 P0 与评估框架（仅研究用途）。
  - 建立阻断对稳定性与分级报告（research-only）。
  - 已收口为“冻结正式接线、保留只读研究”。

## 2. 当前边界（强约束）

- 允许：
  - research-only / readonly 的诊断、复盘、briefing 展示。
  - 持续生成 readiness 与阻断报告，用于证据积累。
- 禁止：
  - 正式 selector registry 接线。
  - TradingPolicy / PositionSizing / Team Gate / 订单 / 仓位 / 资金链接线。
  - RL observation/reward/action/training label/serving。
  - 模型 latest/history/manifest 与 scheduler 主循环行为变更。

## 3. 当前核心证据（为何冻结）

- P0 最新结论：`phase5b_readiness.ready=false`，`reason=insufficient_index_passes`。
- 多指数 `passed=0/4`。
- 关键阻断对：
  - `diffusion_attempt_vs_risk_off_broad_decline`：持续样本稀缺。
  - `localized_resilience_vs_mixed_rotation`：持续 direction_against。
  - `emotional_repair_vs_risk_off_broad_decline`：持续 direction_against。
- 当前判断：数据仍属中置信结构读法，不满足高置信正式消费条件。

## 4. 研究产物与字段口径

- 主要产物：
  - `runtime_data/tmp/theme_structure_research_readout_last.json`
  - `runtime_data/tmp/theme_structure_forward_validation_last.json`
  - `runtime_data/tmp/theme_structure_blocking_samples_export*.json`
  - `runtime_data/tmp/theme_structure_blocking_pair_stability_report.json`
  - `runtime_data/tmp/theme_structure_pair_tiering_policy_report.json`
- 字段读取口径：
  - `acceptance_5d`：读取 `theme_structure_forward_validation_last.json`
  - `phase5b_readiness`：读取 `theme_structure_blocking_samples_export*.json`

## 5. 后续仅保留的执行动作

- 动作 A：只读监控（可持续）
  - 更新/查看 `phase5b_readiness` 与阻断对分级。
- 动作 B：只读展示（可持续）
  - briefing/UI 显示研究状态与风险提示，必须标记 `research_only=true`。
- 动作 C：不推进正式化（默认）
  - 不进入正式消费者接线专项。

## 6. 重启正式化的硬条件（全部满足才可重启）

- 连续窗口 `phase5b_readiness.ready=true`。
- 关键阻断对不再落入 `suspend_for_formal_candidate`。
- 另起“正式接线专项”，先补契约、回滚与 Docker/app 验证清单。

## 7. 最小命令（Docker/app）

- readiness 快速判读：
  - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_theme_structure_forward_validation.py --index-symbols 000300.SH,000905.SH,000852.SH,399006.SZ --print-phase5b-readiness-only --no-write"`
- 阻断样本导出：
  - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_theme_structure_forward_validation.py --index-symbols 000300.SH,000905.SH,000852.SH,399006.SZ --blocking-samples-export-json runtime_data/tmp/theme_structure_blocking_samples_export_diagnostic.json --no-write"`

## 8. 一句话结论

- 该专题当前保留研究价值，冻结正式接线价值；继续只读监控，等待证据再决策。

