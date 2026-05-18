# fix-wenti-1：异常捕获与延迟导入治理方案

## 零、结论

- 原方案方向可借鉴，但不能原样执行。
- `except Exception` 治理应分批推进，优先处理“数值转换 / 枚举转换 / JSON 解析”等可确定异常类型的低风险点。
- 延迟导入不能一概视为循环依赖绕行；应先分类，再判断是否治理。
- 本方案只作为治理草案，不新增门禁、不新增流程、不改变正式交易行为。

## 一、当前基线（2026-05-18 复核）

### 1.1 `except Exception`

使用 `rg -n "except Exception\b" zservices zcore zinfra` 复核：

| 范围 | 数量 |
|------|------|
| `zservices/` | 1827 |
| `zinfra/` | 398 |
| `zcore/` | 145 |
| 合计 | 2370 |

说明：

- 当前 `ruff` 配置未启用 `BLE001`，因此不能用“ruff 中 broad exception 数量下降”作为验收口径。
- 本轮验收使用 `rg` 统计、精准测试和 Docker 内语法 / lint 检查。

### 1.2 延迟导入

当前 `import_module` / `importlib.import` 直接命中约 14 处，已知位置包括：

- `zcore/position_sizing/sizer_engines.py:31`
- `zcore/rules/governance/service_factory.py:379`
- `zinfra/persistence/unified_data_manager.py:133`
- `zcore/rules/governance/health_monitor.py:26,44`
- `zservices/jobs/__init__.py:18`
- `zservices/data/data_operation_service.py:162`
- `zservices/governance/adapters/data_operation_service_adapter.py:134`
- `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py:37,44,51,58`
- `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py:50`
- `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py:20`

## 二、修正原方案中的不准确点

### 2.1 Python 异常层级

- `except Exception` 不会捕获 `KeyboardInterrupt` 和 `SystemExit`，它们继承自 `BaseException`。
- `MemoryError`、`RecursionError`、`AttributeError`、`TypeError`、`ValueError` 等会被 `except Exception` 捕获。
- 真正风险是：预期外 bug 被当成普通容错吞掉，导致数据或诊断结果静默偏移。

### 2.2 延迟导入判断

- 原方案中“延迟导入不是循环依赖解决方案，都是隐藏循环依赖”的判断过强。
- 延迟导入至少应分为四类：
  - 插件式 / 动态加载：可保留，但需要模块存在、失败路径清晰。
  - 懒加载公开入口：可保留，但需要说明启动成本或 import surface 原因。
  - 架构违规 / 循环依赖绕行：应治理，但要先画出依赖链。
  - 历史兼容 / 疑似死分支：先查真实消费者，再决定删除、迁移或保留。
- `zcore/rules/governance/service_factory.py:379` 当前引用的 `zservices.data_download_adapter` 需要单独复核；不能直接当作健康插件加载正例。

## 三、治理原则

- 不做全局替换。
- 不先动调度顶层、I/O 边界、正式交易主链、模型训练主链。
- 对任务边界、调度边界、外部 I/O、隔离诊断入口，允许保留 `except Exception`，但应有明确日志或降级语义。
- 对纯数值转换、枚举转换、JSON 解析、路径解析等确定场景，应收窄异常类型。
- 每批治理必须小步可回滚，并在 Docker 内验证。

## 四、分批方案

### P0：低风险可确定异常收窄

范围：

- `float(...)` / `int(...)` 等数值转换：改为 `except (TypeError, ValueError)`。
- 枚举构造：改为 `except ValueError`。
- JSON 解析：改为 `except (json.JSONDecodeError, TypeError)`。

首批建议文件：

- `zcore/mapping/unified_mapper.py`
- `zservices/trading/held_action_replay_sandbox_service.py`

验收：

- Docker/app：`ruff` 精准检查通过。
- Docker/app：`py_compile` 精准检查通过。
- Docker/app：相关单测通过。
- `rg` 统计显示目标文件内 `except Exception` 数量下降。

### P1：建立 broad exception 分类清单

目标：

- 按“转换、解析、文件、网络、调度边界、模型训练边界、诊断边界”分类。
- 只输出临时命令行摘要或治理文档，不新增长期 schema / 门禁。

验收：

- 每个候选点有“保留 / 收窄 / 延后 / 单独复核”结论。

### P2：延迟导入分类复核

目标：

- 先判断每处属于插件加载、懒加载、循环依赖绕行还是历史死分支。
- 第一阶段不改 `trading_plan_generation_service_generate.py` 等正式计划生成主链。

验收：

- 有消费者、依赖链、失败语义和回滚方式说明。
- 只有确认是死分支或明确架构绕行时，才进入代码治理。

### P3：结构治理

目标：

- 对确认为循环依赖绕行的位置，再考虑提取轻量 contracts/types 或调整依赖方向。
- 不新增第二套主链，不绕过 DI，不改变正式 request 消费者。

验收：

- import 路径清晰。
- Docker/app 精准测试通过。
- 如影响契约，再同步 README 或 `docs/architecture/PROJECT_CONTRACTS.md`。

## 五、本轮第一批治理记录

### 5.1 第一批已选择范围

- `zcore/mapping/unified_mapper.py`：
  - `confidence = float(confidence_raw)` 收窄为 `except (TypeError, ValueError)`。
  - `UnifiedMarketState(unified_state)` 收窄为 `except ValueError`。
  - `float(value)` 概率转换收窄为 `except (TypeError, ValueError)`。
- `zservices/trading/held_action_replay_sandbox_service.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
  - `portfolio_value / cash` 转换收窄为 `except (TypeError, ValueError)`。
  - `shares` 转换收窄为 `except (TypeError, ValueError)`。

### 5.2 第二批已选择范围

- `zcore/utils/date_utils.py`：
  - `pd.to_datetime(...).to_pydatetime()` 日期解析收窄为 `except (TypeError, ValueError, OverflowError)`。
  - 文件名日期提取内部兜底收窄为 `except (TypeError, ValueError)`。
- `zservices/accounting/seat_ledger_service.py`：
  - `_to_float()` 收窄为 `except (TypeError, ValueError)`。
  - 顺手修正同文件已有 ruff 零行为问题：返回类型注解去字符串化、未使用循环变量改名、导入块空行格式。
- `zservices/accounting/account_snapshot_service.py`：
  - `_to_float()` 收窄为 `except (TypeError, ValueError)`。
  - `_try_parse_date()` 收窄为 `except ValueError`。

### 5.3 第三批已选择范围

- `zcore/evaluation/fitness_policy.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
- `zinfra/logging/log_config.py`：
  - 日志保留天数环境变量解析 `_retention()` 收窄为 `except (TypeError, ValueError)`。

### 5.4 第四批已选择范围

- `zservices/trading/trading_policy_service.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
  - `_safe_float_or_none()` 收窄为 `except (TypeError, ValueError)`。
- `zservices/trading/trader_universe_policy.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。

### 5.5 第五批已选择范围

- `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
- `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_inverse_vol_governance.py`：
  - `float(cfg.max_position_size) * float(cap)` 兜底收窄为 `except (TypeError, ValueError)`。
  - `float(cfg.target_gross_exposure) * float(cap)` 兜底收窄为 `except (TypeError, ValueError)`。
  - 顺手修正同文件已有 ruff 零行为问题：typing import 排序、TYPE_CHECKING 注解去字符串化。

### 5.6 第六批已选择范围

- `zservices/market_env/market_index_risk_facts_service.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
- `zservices/market_env/market_env_rootcause_report_service.py`：
  - `datetime.fromisoformat(...)` 收窄为 `except ValueError`。
  - `_to_float()` 收窄为 `except (TypeError, ValueError)`。
- `zservices/market_env/validation_archived_low_volatility_reviews.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
- `zservices/sector/sector_resonance_daily_service.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
- `zservices/sector/sector_validation_service.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
  - `pd.to_datetime(governed_candidate_start_compact)` 兜底收窄为 `except (TypeError, ValueError)`。

### 5.7 第七批已选择范围

- `zservices/trading/candidate_generation_service.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
  - `int(raw_limit)` 收窄为 `except (TypeError, ValueError)`。
- `zservices/trading/market_env_behavior_gate.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
  - `json.loads(raw)` 收窄为 `except (TypeError, json.JSONDecodeError)`。
- `zservices/trading/team_seat_budget_snapshot_service.py`：
  - `_to_float()` 收窄为 `except (TypeError, ValueError)`。
  - account config 中 `total_value / available_cash` 数值转换收窄为 `except (TypeError, ValueError)`。
  - `target_gross_exposure / exposure_cap / max_orders_per_trader / max_position_size` 转换兜底收窄为 `except (TypeError, ValueError)`。
  - 顺手修正同文件已有 ruff 零行为问题：返回类型注解去字符串化、冗余括号清理。

### 5.8 第八批已选择范围

- `zservices/trading/trading_plan_backfill_service.py`：
  - `_to_float()` 收窄为 `except (TypeError, ValueError)`。
  - 验证状态：ruff / py_compile 通过；专属旧测试当前失败在 `backfill_missing_trader_plans()` 缺少 `account_snapshot_root / start_date` 必填参数，与本次 `_to_float()` 改动无关。
- `zservices/preflight/paper_trading_feedback_service.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
  - `_safe_int()` 收窄为 `except (TypeError, ValueError)`。
  - `date.fromisoformat(we)` 收窄为 `except ValueError`。
- `zservices/preflight/stable_env_shadow_summary.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。

### 5.9 第九批已选择范围

- `zservices/trading/market_env_trader_weight_calibration_service.py`：
  - `_parse_day_prefix()` 中 `date.fromisoformat(...)` 收窄为 `except ValueError`。
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
  - `retention_days` 转换收窄为 `except (TypeError, ValueError)`。
  - 顺手修正同文件已有 ruff 零行为问题：导入块空行格式。
- `zservices/trading/production_aligned_replay_service.py`：
  - `int(item)` 解析收窄为 `except (TypeError, ValueError)`。
  - `_to_float()` 收窄为 `except (TypeError, ValueError)`。
- `zservices/trading/team_gate_long_window_compare_service.py`：
  - `_to_float()` 收窄为 `except (TypeError, ValueError)`。
  - `_compare_side_for_metric()` / `_delta_direction()` 数值转换收窄为 `except (TypeError, ValueError)`。
  - 订单摘要中的 `quantity / price` 转换收窄为 `except (TypeError, ValueError)`。
  - 局部 `float(cur)` 提取兜底收窄为 `except (TypeError, ValueError)`。

### 5.10 第十批已选择范围

- `zservices/preflight/fix_jiaqiang_stage1_rootcause_service.py`：
  - `_safe_iso_date()` 收窄为 `except ValueError`。
  - `sample_days` 解析收窄为 `except (TypeError, ValueError)`。
- `zservices/preflight/structure_intent_phase1a_probe_service.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
  - `_days_between_iso()` 收窄为 `except ValueError`。
  - ratio / confidence / stability / coverage 数值转换收窄为 `except (TypeError, ValueError)`。

### 5.11 第十一批已选择范围

- `zservices/training/held_action_shadow_shared.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
  - calibration 数值列表解析收窄为 `except (TypeError, ValueError)`。
  - 顺手修正同文件已有 ruff 零行为问题：导入块空行格式、`zip(..., strict=False)`。
- `zservices/training/stock_selection_quality_service.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
  - 顺手修正同文件已有 ruff 零行为问题：未使用循环变量改名、局部 import 排序。

### 5.12 为什么先做这些

- 都是确定的数值或枚举转换，不改变正常输入输出。
- 不涉及调度入口、模型训练、正式 latest/history/manifest、订单和仓位主裁决。
- 回滚简单，可用精准测试验证。

### 5.13 暂不治理范围

- 调度顶层 `except Exception`。
- 外部 I/O / 网络 / 文件边界。
- `rl_training_runtime.py` 等训练主链大文件。
- `trading_plan_generation_service_generate.py` 等正式计划生成延迟导入。
- `zcore/rules/governance/service_factory.py:379` 的疑似旧分支，后续单独复核。

## 六、后续建议

- 当前建议：P0 已连续完成 11 批，剩余命中开始集中在业务兜底、I/O、调度、训练、正式计划生成、门禁证据读取等边界；继续机械扫小工具函数的边际收益下降，误伤风险上升。
- 推荐方案：进入 P1 分类清单，先把剩余 `except Exception` 分成“保留 / 可收窄 / 单独复核 / 暂不碰”，再按分类做下一轮小批治理。
- 备选方案：继续 P0 小批量收窄确定异常，每批只改 1-3 个文件并跑精准 Docker 验证；适合只处理非常明确的转换点。
- 不建议：启用全局 `BLE001` 或一次性清理 2370 处，这会制造大量噪音和回归风险。

## 七、P1 分类清单（2026-05-18）

### 7.1 当前剩余基线

执行 `rg -n "except Exception\b" zservices zcore zinfra`：

| 范围 | 剩余数量 |
|------|----------|
| `zservices/` | 1770 |
| `zcore/` | 139 |
| `zinfra/` | 397 |
| 合计 | 2306 |

说明：

- 初始复核基线为 2370，本轮连续治理后减少 64 处。
- 剩余项不应继续按“看到 `Exception` 就替换”的方式处理。

### 7.2 Top 命中文件初分

| 文件 | 数量 | P1 分类 | 建议 |
|------|------|---------|------|
| `zservices/training/rl_training_runtime.py` | 83 | 暂不碰 | 训练主链大文件，涉及模型、产物、调度、fallback，需单独模型治理任务。 |
| `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py` | 61 | 暂不碰 / 单独复核 | LGBM 数据集主链，涉及训练数据和特征供应，不能按 P0 批量改。 |
| `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py` | 57 | 暂不碰 | 正式计划生成主链，涉及订单、仓位、诊断、正式消费者。 |
| `zservices/training/lgbm_training_runtime.py` | 48 | 暂不碰 | 训练运行时，涉及模型训练和产物留痕。 |
| `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py` | 44 | 单独复核 | 已治理顶部 `_safe_float()`；剩余多在订单构建业务兜底，需按订单语义逐段看。 |
| `zservices/data/data_download_web_service.py` | 42 | 保留为主 / 可局部收窄 | 多为下载、日历、状态记录、审计 best-effort；少数日期/数字解析可后续单独收窄。 |
| `zservices/trading/trading_plan_offline_evaluation_service.py` | 40 | 单独复核 | 离线评估主链，涉及收益、回撤、评估报告口径。 |
| `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py` | 32 | 单独复核 | Team / arbitration 权重相关，可能影响裁决诊断与权重读法。 |
| `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py` | 32 | 单独复核 | Team signals 正式/诊断边界混合，需按消费者查。 |
| `zservices/jobs/data_update_scheduler/...offline_eval...` | 29 | 保留为主 | 调度长跑/任务边界，顶层兜底通常合理。 |
| `zservices/trading/trading_plan_generation_service.py` | 28 | 暂不碰 | 正式计划生成入口，thin wrapper + 兼容 surface 多。 |
| `zinfra/web_performance/unified_cache_engine/unified_cache_engine.py` | 23 | 保留为主 | 基础设施引擎生命周期边界，需独立 zinfra 任务。 |
| `zservices/accounting/account_snapshot_service.py` | 22 | 单独复核 | 账务事件处理边界，涉及 T+1、seat ledger、快照修复。 |
| `zservices/data/core/unified_download_core.py` | 22 | 保留为主 / 单独复核 | 数据下载核心，I/O 和格式兼容多。 |
| `zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py` | 22 | 保留为主 | 调度导出边界，不能按 P0 改。 |
| `zservices/preflight/weekly_governance_review_service.py` | 21 | 单独复核 | 周度治理读板，很多是证据读取容错。 |
| `zinfra/persistence/enhanced_data_manager_impl.py` | 20 | 保留为主 / 单独复核 | persistence 边界，需看 I/O 和缓存语义。 |
| `zservices/trading/promotion_evidence_service.py` | 20 | 暂不碰 | 发布/晋级证据大文件，涉及门禁语义。 |
| `zservices/trading/team_gate_long_window_compare_service.py` | 20 | 单独复核 | 已治理明显转换点；剩余多为长窗口回放和研究流程兜底。 |

### 7.3 分类定义

- 保留：调度顶层、任务边界、I/O best-effort、服务生命周期、插件/动态加载、审计/日志失败兜底。
- 可收窄：局部 `float/int/date/json` 转换，且异常后只返回默认值或跳过坏行，不影响正式业务分支。
- 单独复核：订单、仓位、评估、Team Gate、accounting、计划生成子模块等业务语义较强的位置。
- 暂不碰：训练主链、模型产物、正式计划生成入口、发布/晋级门禁证据主文件。

### 7.4 下一轮推荐动作

- 推荐动作 A：从 `data_download_web_service.py` 里只挑日期/数字解析点做 P0 小批治理，不碰下载任务边界和 best-effort 审计。
- 推荐动作 B：对 `account_snapshot_service.py` 做单独复核，先标出哪些是事件解析、哪些是账务快照容错，避免误改 T+1 / seat ledger 语义。
- 推荐动作 C：对 `order_builder.py` 做订单语义专项复核，只处理明显的 `float/int` 转换，保留订单构建失败兜底。

## 八、P1 推荐动作 A-C 落地记录（2026-05-18）

### 8.1 第十二批：P1-A `data_download_web_service.py`

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：
  - `ZSERVICES_CYQ_HISTORY_BOOTSTRAP_YEARS` 环境变量解析：`float(...)` 失败收窄为 `TypeError / ValueError`。
  - 日期字符串解析：`datetime.strptime(..., "%Y-%m-%d")` 失败收窄为 `ValueError`。
  - 缺口计数字段：`int(...)` 失败收窄为 `TypeError / ValueError`。
- 保留范围：
  - 下载核心调用、metadata 读取、文件存在性判断、fallback evidence、alert 写入、任务状态更新仍保留业务边界兜底。
- 验证：
  - Docker/app：ruff passed。
  - Docker/app：py_compile passed。
  - Docker/app：data download 直接相关测试 16 passed。

### 8.2 第十三批：P1-B `account_snapshot_service.py`

- 范围：`zservices/accounting/account_snapshot_service.py`。
- 治理内容：
  - 事件时间 `datetime.fromisoformat(...)` 解析失败收窄为 `ValueError`。
  - paper trading snapshot 中 `cash / portfolio_value / positions` 数值转换失败收窄为 `TypeError / ValueError`。
  - `day_start / intraday_peak / peak` 历史快照数值转换失败收窄为 `TypeError / ValueError`。
  - 本地收盘价、持仓股数等纯数值转换失败收窄为 `TypeError / ValueError`。
- 保留范围：
  - JSON / 文件 I/O、ledger 事件加载、SeatLedgerService 构建、PaperTrading import、UnifiedDataManager 获取和行情读取边界仍保留 `Exception` 兜底。
- 验证：
  - Docker/app：ruff passed。
  - Docker/app：py_compile passed。
  - Docker/app：`tests/unit/zservices/accounting/test_account_snapshot_service.py` 6 passed。

### 8.3 第十四批：P1-C `trading_plan_generation_service_order_builder.py`

- 范围：`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py`。
- 治理内容：
  - 诊断摘要 `_as_int / _as_float` 收窄为 `TypeError / ValueError`。
  - `as_of_date / exec_time` 日期解析收窄为 `ValueError`。
  - 持仓、价格、目标仓位、调度 decision value、lot size、cash、min trade value 等纯数值转换收窄为 `TypeError / ValueError`。
  - `_is_sell_target()` 目标股数计算收窄为 `TypeError / ValueError / ZeroDivisionError`。
- 保留范围：
  - PaperTrading / SignalConverter / RebalanceScheduler import 边界、调度器调用、订单对象写入、主订单循环、summary 写入和对象方法读取仍保留业务兜底。
  - 不改变“未出现在信号里的持仓默认不自动卖出”的当前订单契约。
- 验证：
  - Docker/app：ruff passed。
  - Docker/app：py_compile passed。
  - Docker/app：order builder 直接专项测试 9 passed。
  - 旧测试口径已修订：`tests/zservices/trading/test_trading_plan_rebalance_orders.py` 不再断言“未入选持仓自动卖出”，改为覆盖“显式 sell-to-zero 可卖出并释放现金”和“未入选持仓不自动卖出”。
  - 契约同步：`docs/architecture/PROJECT_CONTRACTS.md` 已对齐 README / 代码事实，固定为持仓卖出必须来自显式 sell/reduce 意图；`order_builder.py` 函数注释同步改为同一口径。
  - Docker/app：rebalance/order builder 相关测试 12 passed。

### 8.4 A-C 后剩余统计

执行 `rg -n "except Exception\b" zservices zcore zinfra`：

| 范围 | 剩余数量 |
|------|----------|
| `zservices/` | 1728 |
| `zcore/` | 139 |
| `zinfra/` | 397 |
| 合计 | 2264 |

目标文件剩余：

| 文件 | 剩余数量 | 判断 |
|------|----------|------|
| `zservices/data/data_download_web_service.py` | 38 | 主要是下载 / 文件 / 审计 / 状态边界，继续治理需逐段复核。 |
| `zservices/accounting/account_snapshot_service.py` | 7 | 主要是 JSON、ledger、seat ledger、import、data manager 边界，当前建议保留。 |
| `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py` | 21 | 主要是 import、调度器、订单对象、主订单循环和诊断写入边界，当前建议保留。 |

说明：

- P1 A-C 后，`except Exception` 从 2306 降到 2264，本批减少 42 处。
- 本批只治理解析 / 转换点，没有新增模块、字段、schema、调度入口、模型产物或正式 latest/history/manifest。
