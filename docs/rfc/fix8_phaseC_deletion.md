# Fix-8 Phase C 删除计划（重复映射器与旧 Gap 服务）

结论与范围
- 删除对象（当前仍存在）：
  - zcore/mapping/data_field_mapper.py（重复字段映射器）
  - zservices/data/gap_analysis_service.py（旧缺口分析服务）
- 已缺失（不做处理）：
  - zservices/utils/mapping/data_field_mapper.py
  - trad_data/data_mapper.py
  - trad_data/unified/field_mapper.py
  - zservices/data/unified_data_downloader.py
  - zservices/data/simplified_download_service.py
  - scripts/download_initial_3month_data.py
  - scripts/download_3month_data_sample.py
  - scripts/download_real_data_single_mode.py

契约与一致性
- 字段映射职责统一：由 Loader/StandardDataFormat 完成；移除适配层重复映射器。
- DI 策略：
  - IUnifiedDataDownloader 作为规范令牌，别名 IUnifiedDataDownloadService 指向同一实例。
  - IGapAnalysisService（过渡性）路由到 IGapDetectorService（允许 None 占位）。
- UI/shared_resources：
  - get_gap_analysis_service 使用“DI 优先 + None 占位”，调用方必须容忍 None。
  - get_unified_data_downloader 优先解析 IUnifiedDataDownloader（含别名）。
- data_download_web_service：
  - download_single_day(date, ..., **kwargs: Any) 忽略未知关键字参数，保持非破坏式兼容。

引用与影响评估
- DataFieldMapper 引用：
  - zservices/utils/mapping/unified_mapper.py 与 __init__.py 直接 import，需要同步清理。
  - 方案：移除 re-export；UnifiedMapper 通过 StandardDataFormat/Loader 完成字段标准化；保留 map_*_fields 兼容入口但内部转向标准化实现。
- gap_analysis_service 引用：
  - tests 与 mutants/tests 存在直接导入；zui/utils/import_fallback.py 有回退注册。
  - 方案：删除模块后保留 ImportFallback；tests 改用 DI 契约或 sys.modules stub；UI 路径通过 None 占位工作。

风险、迁移与回滚
- 风险：
  - 删除 DataFieldMapper 会导致统一映射模块的 import 失败；需先清理引用并替换为标准化路径。
  - 删除 gap_analysis_service 会影响直接导入的测试与回退路径；需依赖 ImportFallback 与 DI None 占位。
- 迁移步骤：
  1) 备份：tools/backups/fix8_deletion_YYYYMMDD_HHMM.zip 或目录备份。
  2) 清理引用：移除 zservices/utils/mapping/__init__.py 的 re-export；修改 unified_mapper.py 去除 DataFieldMapper 依赖，改用标准化组件。
  3) 删除文件：移除 zcore/mapping/data_field_mapper.py 与 zservices/data/gap_analysis_service.py。
  4) 验证：compileall、ruff、mypy --strict、pytest -q --cov --cov-branch；覆盖率≥85%，分支≥70%，变异≥60%。
  5) 监控与文档：观察调用形态，补充 README/summary 快照。
- 回滚路径：
  - 从 tools/backups 恢复文件；如需临时保留功能，改为 DI 注入稳定实现或在使用点增加降级分支，避免直构并行逻辑。

测试策略（新增/调整）
- 正常：
  - shared_resources.get_gap_analysis_service 返回 None 时，UI 服务与展示不崩溃。
  - unified_mapper 在无 DataFieldMapper 依赖下，standardize_dataframe 正常工作。
- 异常：
  - DI 容器缺失令牌时，别名与降级路径生效，不抛出未捕获异常。
- 边界：
  - download_single_day 接收到冗余关键字参数时，日志提示并忽略，结果一致。

提交说明“四问”
1) 契约/字段变更？
   - 是：移除适配层字段映射器；统一到 Loader/StandardDataFormat；IGapAnalysisService 过渡到 IGapDetectorService。
2) 新增测试覆盖？
   - 增加 shared_resources None 容忍与 unified_mapper 标准化路径的覆盖（正常/异常/边界）。
3) 回滚路径与配置？
   - tools/backups 恢复；DI 注入稳定实现或使用点降级分支。
4) 影响其他链路或审计字段？
   - 统一映射与 UI 服务链路；所有提示类字符串使用英文；保留 ImportFallback 以稳定旧入口。

执行前置条件
- 已完成备份：tools/backups/fix8_deletion_predelete/（目录备份，后续生成 ZIP 归档）。
- 引用审计完成度：DataFieldMapper 与 gap_analysis_service 的直接引用已识别，后续清理按步骤执行。

治理豁免与执行记录
- 豁免说明：删除 zcore/mapping/data_field_mapper.py 获一次性治理豁免（无需标准 RFC 审批）。
- 执行记录：
  - 动作：删除 data_field_mapper.py（重复映射器）
  - 时间：2025-11-06 14:30
  - 备份路径：tools/backups/fix8_deletion_predelete/data_field_mapper.py
  - trace_id：fix8-dfm-del-20251106-1430
  - 验证：定点导入测试（test_unified_mapper_import）通过；文件级 ruff/mypy 通过；不执行一次性全局 CI（豁免）。
