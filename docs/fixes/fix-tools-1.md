# 工具脚本梳理与整改记录（fix-tools-1）

## 范围与原则
- 按方案 B（长期、统一、干净）整理
## 本次追加调整（继续风险与待办）
- scripts/analysis/ 下所有检查类脚本合并入 tools/checks/，并删除该目录。
- 将数据/编码/验证类单脚本迁移到 tools/checks/：check_opponent_data.py、verify_*.py、track_legacy_code.py、scan_large_py.py、utf8_protection_template.py。
- 文档引用更新：README 中示例调用改为 tools/pytest/testing/smoke_daily_workflow.py。
- 仍未添加薄兼容层；仓库内引用已切换，外部引用为无（用户确认）。

## 余下待办（建议下一步）
- 复核 tools/checks/ 内同类脚本（syntax_check vs check_syntax 等）是否可合并/删除，避免多入口；建议逐脚本对比功能后选定唯一官方入口。
- 若有业务运行脚本仍具治理性质（如 cleanup_zombie_tasks.py、prevent_backup_files.py），可再评估是否迁入 tools/checks/ 或保留运维侧。
- 将迁移工具使用说明补入主 README 的
## 本次追加调整（去重与路径修复）
- 去重：删除冗余的基础检查脚本 check_syntax.py、check_encoding.py、check_all_encoding.py，保留官方入口 smart_syntax_check.py / quick_syntax_check.py / syntax_check.py 与 check_encoding_enhanced.py 等。
- 路径修复：所有引用统一为 	ools/checks/*，包括 dev_syntax_check.{sh,bat}、check_encoding_enhanced.py、syntax_check.py、	ools/dev/compileall_smart.sh。
- 文档/示例保持指向 	ools/* 路径。

## 剩余待办
- 进一步审阅 	ools/checks/ 余下脚本（如 check_indentation.py、check_layers.py 等）是否需要合并或标记官方入口。
- 同步其他文档（如 readme2/开发指南）若仍引用旧路径，后续一并更新。
- 如需运行验证，可再次执行：
  - docker compose exec app sh -lc ## 清理（本轮）
- 删除无引用且功能与官方入口重复的脚本：check_indentation.py、check_quotes.py、check_layers.py、check_signatures.py、audit_shakedown.sh。
- 官方入口保持：smart_syntax_check.py / quick_syntax_check.py / syntax_check.py / check_encoding_enhanced.py / check_dependencies.py / check_utf8_readonly.py。
## 官方入口与辅助清单（标注）
- 官方入口（继续保留）：smart_syntax_check.py / quick_syntax_check.py / syntax_check.py / check_encoding_enhanced.py / check_dependencies.py / check_utf8_readonly.py。
- 辅助脚本（保留但未设官方入口，供手工/专项使用）：
  - 代码/格式：check_file_encoding.py, scan_large_py.py, complexity_analyzer.py, utf8_protection_template.py, dev_syntax_check.{sh,bat}。
  - 业务数据校验：check_opponent_data.py, verify_* 系列。
  - 任务/流程：check_recent_tasks.py, check_task_detail.py, check_tests_changed.py, check_tushare_token.py, check_type_authority.py。
  - 追踪：track_legacy_code.py。
- 后续可根据使用频率再做裁剪或将辅助脚本并入官方入口。
