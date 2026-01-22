# 技术债清债治理说明（SSOT）

## 结论小结

- 本文件用于说明本仓库内 legacy / shim / 向后兼容 技术债的扫描口径与操作方式（以可复现工具输出为准）。
- 注意：本项目里 adapter 是常见架构命名；不能将所有 adapter 一概视为技术债。
- 目标：SSOT 收敛 + 删除迁移入口；以“删除才算完成”为度量。
- 配置管理 SSOT：`config.unified_config_v2`；仓库内不存在 `config/config_manager.py`，请勿以该路径记录/跟踪工作项。

## SSOT（事实来源）

- 扫描器（可复现）：tools/checks/track_debt_code.py
- 关键词扫描（运行态/不提交）：runtime_data/legacy_keyword_scan_last.json
- 导入面审计（运行态/不提交）：runtime_data/import_surface_audit_last.json

说明：过程文档 docs/legacy/fix-legacy-2.md 已清零删除（见 git log，最后一次变更：24f09c6af）；如需追溯过程，以 git log 为准。

## 已完成里程碑（示例，避免口径被忽视）

- 佣金口径 SSOT：用户明确口径为 万分之 1.2 = 0.00012（注意不是 0.0012）。
- 清债原则：优先删迁移入口与双入口；宁可显式 status=error/no_data，也不产出“看起来像真的结果”。

## 快速命令（容器内执行）

~~~bash
# 输出/刷新债务摘要（stdout）
python tools/checks/track_debt_code.py

# 生成关键词扫描（用于下一轮选题；默认不提交）
python tools/checks/track_debt_code.py --write-keyword-scan-json runtime_data/legacy_keyword_scan_last.json

# 生成 docs 侧的快照文件（建议作为本地产物；不要为了“进度”强行入库）
python tools/checks/track_debt_code.py --write-progress-json docs/legacy_code_progress.json
~~~

## 解读建议（避免“假治理”）

- keyword scan 只是候选集，不等同于“必须删除的文件列表”。
- 推荐清理优先级：dual_entry > silent_fallback > compat_shim > docs_only > unknown。
- 任何删除必须先做证据闭环：引用点扫描 + 最小验证命令 + 明确移除窗口（未闭环则先保持 monitoring-only）。
