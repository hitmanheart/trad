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
- 第一批 tests-only 清理（2026-04-26，北京时间）：`zcore/domain/environment_data_partitioner.py` 与 `zservices/data/core/metadata_fallback_logger.py` 已按“无生产消费者 + 替代入口清楚 + Docker 子集验证通过”完成退役；后续扫描不应再把这两条作为待办。
- Top10 清理第一至第三批（2026-04-26，北京时间）：日志旧导入面 `zservices/monitoring/logging/*`、无实际业务消费者的 `zinfra/persistence/services/base_data_download_service.py`、旧通用训练服务链 `zservices/training/training_service.py` + `zcore/training/model_selector.py` 已退役；正式日志入口为 `zinfra.logging.log_config`，正式下载入口为 `zservices.data.unified_download_service.UnifiedDataDownloadService`，正式训练入口以 RL/LGBM runtime 与 shadow training service 为准。

## 正式冻结清单（命中关键词但当前不删）

- 我们想做什么
  - 把“会被 legacy / shim / deprecated / research-only 关键词扫到，但当前不能删”的对象列成冻结清单。
- 为什么要做
  - 对炒股赚钱来说，误删正式护栏或研究证据入口，比多留一行旧命名更危险；误删后可能让训练、选股、回放或字段研究失去保护，导致收益证据失真。
- 做完如何判断有没有用
  - 下一轮 keyword scan 命中这些对象时，先按本清单标记为 `freeze` 或 `monitoring-only`，不得直接进入删除候选；若要改变状态，必须先重新做生产/测试/文档消费者审计并给出 Docker 验证命令。

| 对象 | 当前分类 | 当前用途 | 生产消费者 | 测试/文档消费者 | 替代正式入口 | 当前动作 | 停止条件 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `strategies/ai_traders/ai_base_trader.py::BaseEnvTrader` | 历史兼容基类 / 边界护栏 | 仅允许作为 `legacy_compatibility_base` 与兼容预测结构留痕；不承担正式训练协调职责 | `strategies.__init__` 仍保留懒加载导出；非正式历史残留类/本地契约可引用 | README、`PROJECT_CONTRACTS.md`、RL 边界测试、trader runtime contract 测试 | 正式训练入口：`zservices/training/rl_training_runtime.py`；正式 trader 运行契约：`strategies/ai_traders/trader_runtime_contracts.py` 与 `trader_runtime_support.py` | 保留并冻结；不得恢复训练协调壳 | 若要删除，必须先移除公开导出与边界测试，并证明不会改变 4 trader 正式 runtime 口径 |
| `zcore/interfaces/i_indicator_calculator.py` | 迁移 shim | 保持历史 `zcore.interfaces.i_indicator_calculator` import surface；转发到 kernel canonical | 历史导入面与接口 surface 消费 | `PROJECT_CONTRACTS.md`、`share/README-share-layer.md`、indicator surface/contract 测试 | `zcore.kernel.interfaces.indicator_calculator`，以及正式服务消费侧的 `share.interfaces.IIndicatorCalculator` | 保留并冻结；不得扩张新业务逻辑 | 若要删除，必须先迁移所有测试和历史导入面，并补跑 indicator contract/surface 测试 |
| `zservices/training/sector_moneyflow_feature_research_service.py` | research-only 正式研究入口 | 评估板块资金流候选字段和已退役旧弱字段，只生成 research-only 证据 | `tools/build_sector_moneyflow_feature_research.py` | README、`PROJECT_CONTRACTS.md`、`STOCK_SELECTION_QUALITY_ICIR_ARCHIVE.md`、工具/服务单测 | 正式 LGBM/RL 主链不消费该服务；字段是否进入正式主链仍看 LGBM 训练与正式证据链 | 保留为 research-only，不进入删除池 | 若字段研究入口退役，必须先改 README / tools 索引 / PROJECT_CONTRACTS，并迁移或删除对应测试 |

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
