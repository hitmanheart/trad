# docs 清理与归档计划（2025-12 草案）

> 目标：在不影响当前代码理解和系统运行的前提下，减少顶层文档噪音，让 `docs/` 更聚焦于“现行设计与契约”，其余历史过程文档统一归档。

## 一、整体原则

- **优先保留**：接口契约、架构说明、原则约束、关键分析文档；
- **统一归档**：阶段执行报告、完成总结、进度日志类文档；
- **谨慎删除**：仅在确认“完全被代码与其他文档覆盖，且不再需要调研参考”时考虑删除；
- **不再脑裂**：新文档若与现实现不一致，必须在文首标注“截至日期”，并在后续 fix 中同步更新。

建议新增归档目录（执行时再创建）：`docs/archive/2025-11-migration/`

---

## 二、推荐保留（现行参考文档）

这些文档与当前代码紧密相关，是理解系统现状的重要入口。

- 数据类型 / 下载契约：
  - `docs/data_types_interface_matrix.md`
  - `docs/data_download_api_integration.md`
  - `docs/fixes/fix-download-integrity-checks.md`
  - `docs/rfc/data_download_contract_specification_v2.md`
- 数据流与缺口检测分析：
  - `docs/analysis/all_data_types_flow_analysis_20251104.md`
  - `docs/analysis/gap_detection_mechanism_status_20251104.md`
  - `docs/analysis/download_implementation_analysis_20251104.md`（如有需要可边用边修）
- 原则与约束：
  - `docs/principles/code_modification_principles_20251104.md`
  - `docs/confession/unauthorized_development_analysis_20251104.md`
- 架构与治理：
  - `docs/architecture/CONTRACTS_ARCHITECTURE_ANALYSIS.md`
  - `docs/architecture/path_manager_analysis_20251104.md`
  - `docs/architecture/completeness_validation_vs_gap_detection_20251104.md`

> 后续动作：仅在相关代码发生较大调整时，对上述文档做“按需小修”，并在文首注明“截至日期 + 以代码为准”的提示。

---

## 三、候选归档文档（阶段报告 / 完成总结 / 进度日志）

这些文件主要记录当时某轮技术债修复或阶段任务的“过程与总结”，对理解历史有价值，但对当前现状参考价值有限，且容易造成噪音。

### 3.1 顶层进度 / 成果报告

建议统一移动到：`docs/archive/2025-11-migration/`

- 阶段/整体总结类：
  - `docs/ACTIONABLE_WORK_PLAN_20251105.md`
  - `docs/ALL_PHASES_FINAL_SUMMARY_20251105.md`
  - `docs/ARCHITECTURE_ANALYSIS_FINAL_20251105.md`
  - `docs/ARCHITECTURE_GOVERNANCE_FINAL_SUMMARY.md`
  - `docs/ARCHITECTURE_REFACTORING_SUMMARY.md`
  - `docs/COMPLETE_ACHIEVEMENT_REPORT_20251105.md`
  - `docs/COMPREHENSIVE_COMPLETION_REPORT_20251105.md`
  - `docs/FINAL_COMPLETE_REPORT_20251105.md`
  - `docs/FINAL_EXECUTION_SUMMARY_20251105.md`
  - `docs/PHASE1_4_COMPLETE_SUMMARY_FINAL_20251105.md`
  - `docs/PHASE123_EXECUTION_SUMMARY_20251105.md`
  - `docs/PHASE2_COMPLETE_REPORT_20251105.md`
  - `docs/PHASE3_COMPLETE_AND_SUMMARY_20251105.md`
  - `docs/PHASE3_FINAL_REPORT_20251105.md`
  - `docs/PHASE4_REALITY_CHECK_20251105.md`
  - `docs/PHASE5_1_COMPLETION_REPORT.md`
  - `docs/PHASE5_5_7_COMPLETION_REPORT.md`
  - `docs/PHASE5_COMPLETION_REPORT.md`
  - `docs/TECH_DEBT_FIX_FINAL_REPORT.md`
  - `docs/WORK_PLAN_EXECUTIVE_SUMMARY_20251105.md`
- TODO / 评估类列表（已过期）：
  - `docs/todo_evaluation_20251105.md`
  - `docs/todo_corrected_evaluation_20251105.md`
  - `docs/todo_final_evaluation_20251105.md`
  - `docs/todo_implementation_plan_20251105.md`

### 3.2 archive 子目录内的历史总结

这些文件本身已在 `docs/archive/` 下，可以进一步集中到时间分区：

- `docs/archive/FINAL_TECH_DEBT_FIX_SUMMARY_AND_NEXT_STEPS_20251105.md`
- `docs/archive/README_TECH_DEBT_FIX_20251105.md`
- `docs/archive/SUMMARY_AND_NEXT_STEPS_20251105.md`
- `docs/archive/TECH_DEBT_FIX_COMPLETE_20251105.md`

> 执行建议：
> - 将上述文件统一移动到 `docs/archive/2025-11-migration/`；
> - 如后续几个月内没有再需要翻看，可视情况进一步删除。

### 3.3 执行日志 / 文本 log

这类文件更多是“当时运行过程记录”，对理解当前架构帮助有限：

- `docs/batch_1_completion_report_20251105.md`
- `docs/batch_2a_completion_report_20251105.md`
- `docs/batch_2bc_execution_log.txt`
- `docs/phase2_execution_log.txt`
- `docs/phase3_batch_processing_plan.txt`

建议统一移动到：`docs/archive/2025-11-migration/logs/`

---

## 四、候选归档：特定清理任务与 legacy 迁移说明

这些文档主要描述某一轮“清理/迁移”的方案与结果，现在已由代码/测试体现。

- 清理类：
  - `docs/cleanup/stock_technical_cleanup_plan_20251104.md`
  - `docs/cleanup/stock_technical_cleanup_补充_20251104.md`
  - `docs/cleanup/stock_technical_cleanup_complete_20251104.md`
- legacy 迁移脚本说明（示例，不完整列表）：
  - `docs/legacy/*` 中与已完成迁移直接相关、且不会再复用的说明文档。

建议统一移动到：`docs/archive/2025-11-migration/cleanup_and_legacy/`

> 注意：迁移脚本本身（例如 `legacy/tools/*.py`）是否删除，需要结合仓库中是否仍有引用单独评估；这里仅建议先归档说明文档。

---

## 五、研究 / 调研 / 回顾类文档

这些文档包含大量历史调研/事故分析，对避免重蹈覆辙有价值，但不再是“现行规范”，使用时需要结合代码确认。

建议 **保留目录结构**，但在 `docs/README` 或主 README 中说明它们是“历史资料”，例如：

- `docs/research/*`
- `docs/postmortem/*`
- `docs/tech_debt_*.md`
- `docs/evaluation/*`
- `docs/optimization/*`
- `docs/dev/*`（CI 优化、SB3 清理等）
- 大部分 `docs/rfc/*`（除 data_download_contract_spec v2 等仍作为协议参考的）

> 执行建议：暂不移动/删除，只在 README 中标注用途；后续如某些研究明确过时再做二次清理。

---

## 六、执行步骤建议

1. **创建归档目录**
   - `docs/archive/2025-11-migration/`
   - `docs/archive/2025-11-migration/logs/`
   - `docs/archive/2025-11-migration/cleanup_and_legacy/`

2. **批量移动候选归档文档**
   - 使用 `git mv` 或文件管理器按上文列表移动文件；
   - 不立即删除，观察一段时间（例如 1 个月），确认确实不再访问后再考虑物理删除。

3. **在 README 中标注文档分层规则**
   - 清楚区分：
     - “现行规范与契约”（analysis/architecture/fixes/principles/数据层文档）；
     - “历史报告与阶段总结”（archive/2025-11-migration 等）；
     - “调研/研究/回顾”（research/postmortem/dev/tech_debt 等）。

4. **后续小步修订**
   - 在实际开发中，遇到需要依赖的文档时，顺手检查其是否与当前实现一致；
   - 如不一致，在文档上修正或加“截至日期 + 以代码为准”的提示，避免成为新的误导源。
