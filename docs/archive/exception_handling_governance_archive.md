# 异常捕获治理归档索引

## 0. 文档定位

- 本文由根目录 `fix-wenti-1.md` 压缩、改名、归档而来。
- 本文是历史治理索引，不是项目契约，不作为新开发任务来源。
- 稳定契约仍以：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/EXCEPTION_HANDLING_GOVERNANCE.md`
- 本治理路径固定归类为 `readonly_or_zero_behavior`：只做只读、诊断、转换、格式化、best-effort 边界收窄，不改变交易行为。

## 1. 停止结论

- `except Exception` 压数主线暂时停止。
- 原因：
  - 已从 P1 分类基线 `2306` 降到当前 `471`。
  - 低风险和中风险高收益点已经明显变稀。
  - 继续机械压数容易误碰 scheduler、training、下载、交易计划、订单/仓位、模型产物边界。
- 后续策略：
  - 不再以压数量为目标。
  - 只在具体开发、测试失败、诊断失真、真实故障定位时顺手治理相关点。
  - 2026-05-21 追加口径：只治理能证明会隐藏真实风险的点，不为减少数量而改动主链兜底。

## 2. 当前最终统计

- 最新 Docker/app 统计（2026-05-21，真实风险点治理后）：

| 范围 | 剩余数量 |
|------|----------|
| `zservices/` | 374 |
| `zcore/` | 38 |
| `zinfra/` | 45 |
| 合计 | 457 |

- 阶段结果：
  - 相对 P1 分类基线 `2306`，累计减少 `1849`。
  - `zservices < 800` 已达成。
  - 合计 `<500` 已达成。
  - 当前剩余多数不应作为压数主战场。

## 3. 可顺手治理范围

- 纯数值转换：`TypeError / ValueError / OverflowError`。
- 日期解析：`ValueError / TypeError`。
- JSON 解析：`json.JSONDecodeError / TypeError / ValueError`。
- 文件读写辅助：`OSError / UnicodeDecodeError / json.JSONDecodeError`。
- 字典 / 列表读取：`KeyError / IndexError / TypeError / AttributeError`。
- pandas / numpy 辅助转换：`TypeError / ValueError / AttributeError`，必要时保留宽兜底。
- 只读诊断、报告、统计、格式化、facts-only 汇总。
- best-effort 输出、缓存读取、runtime-only 回执、治理证据写入。

## 4. 不建议机械收窄范围

- 正式交易主链、资金、订单、仓位、Team Gate 正式裁决。
- scheduler 主循环、长跑任务边界、线程 / 异步生命周期。
- training 主流程、模型训练、模型 serving。
- 模型产物 `latest/history/manifest`。
- 数据下载主链、真实数据加载主链、持久化主链、数据库 / MongoDB 驱动边界。
- 初始化 / 启动 / 停止 / restart 生命周期。
- 外部 SDK、外部插件、用户 patch/mock、用户注入回调。
- rollback 实际恢复、删除、替换、验证、清理等行为边界。
- 统一异常处理器、装饰器目标函数捕获、用户 recovery 回调隔离。

## 5. 已确认保留的典型宽兜底

- `get_config_manager()` patch 可抛基础 `Exception`，visualization factory 边界保留。
- 外部图表插件 `render_evolution_timeline` 可抛基础 `Exception`，保留。
- `chart_data.write_image` 可抛基础 `Exception`，保留。
- `stock_basic_info_service.py` unified cache 读取内层可抛基础 `Exception`，测试确认保留。
- `unified_symbol_service.py` factory / health_check mock 可抛基础 `Exception`，测试确认保留。
- offline compare batch `continue_on_error` 单窗口失败隔离保留。
- `trading_plan_backfill_service.py` `generate_trading_plan_for_date()` 单日补链失败隔离保留。
- `rollback_manager.py` 实际恢复 / 删除 / 替换 / 验证 / 清理类兜底保留。
- `market_env/training_runtime.py` 训练外层失败、CUDA seed best-effort、正式 manifest / daily facts 相关兜底保留。
- `atomic_file_writer.py` 真实原子写入、提交、备份恢复主链保留宽兜底。
- `error_handler.py` 装饰器目标函数捕获、retry 目标函数捕获、用户注册 recovery 回调隔离保留宽兜底。
- `lgbm_training_runtime.py` 多处宽兜底经测试确认参与训练测试成功路径，未按压数机械收窄。
- `technical_indicator_calculator.py` 底层指标库主计算错误包装保留。
- `trading_policy_service.py` 中 `stop_loss` 与 `cash_deployment` 影响正式行为预算，保留。
- `account_snapshot_service.py` 的 `PaperTrading*` 导入边界已收窄到 `ImportError`；账户快照文件头要求关键异常 fail-fast，不能把非导入类初始化/接线错误伪装成普通 `import_error`。

## 6. 剩余分类

- 可顺手治理：约 `20-40` 个。
  - 只读报告、metadata / JSON 读取、状态摘要、facts-only 诊断、UI / 展示辅助。
- 必须专项治理：约 `20-40` 个。
  - market_env 模型管理、rollback、下载诊断修复、scheduler 子流程、训练 / serving runtime 局部 helper。
- 建议保留 / 暂缓：约 `390+` 个。
  - 主链隔离、生命周期保护、外部依赖兜底、回调隔离、模型产物安全、正式行为预算或统一异常处理职责。

## 7. 最终执行口径

- 后续不再打开“批量压数”任务。
- 若具体开发中碰到相关点，每次仍需：
  - 先 `rg -n "except Exception" <候选文件>` 复核最新行号。
  - 读上下文，不只看文件名。
  - 每批只改 1-3 个文件。
  - 手工改文件用 `apply_patch`。
  - Docker/app 验证 `ruff`、`py_compile`、相关 pytest、`git diff --check`。
- 正式验证口径：
  - `docker compose exec -T app sh -lc "cd /app && <cmd>"`

## 8. 历史里程碑摘要

| 阶段 | 摘要 |
|------|------|
| P0-P1 | 建立不机械清零原则，只治理可证明低风险点。 |
| 1-204 批 | 完成大量只读诊断、JSON、数值、缓存、UI、zinfra 工具层治理。 |
| 205-249 批 | 完成低风险候选池扩展，合计降至 `<1000`。 |
| 492-571 批 | 完成低风险候选 100 项主体治理，停止硬凑训练/下载/生命周期点。 |
| 572-651 批 | 完成中风险高收益池 10 批，主要治理 RL runtime 诊断与下载诊断报告点。 |
| 652-708 批 | 完成剩余 SSOT dataset、governance、scheduler facts-only 证据入口治理。 |

## 9. 归档说明

- 原根目录 `fix-wenti-1.md` 已不适合作为候选开发工作台。
- 本归档只保留后续有用信息：
  - 停止结论。
  - 当前最终统计。
  - 可顺手治理范围。
  - 不建议机械收窄范围。
  - 已确认保留的典型宽兜底。
  - 后续验证口径。
- 旧逐批流水、过期行号、重复验证命令已删除。
