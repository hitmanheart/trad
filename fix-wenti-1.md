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

### 5.1 已选择范围

- `zcore/mapping/unified_mapper.py`：
  - `confidence = float(confidence_raw)` 收窄为 `except (TypeError, ValueError)`。
  - `UnifiedMarketState(unified_state)` 收窄为 `except ValueError`。
  - `float(value)` 概率转换收窄为 `except (TypeError, ValueError)`。
- `zservices/trading/held_action_replay_sandbox_service.py`：
  - `_safe_float()` 收窄为 `except (TypeError, ValueError)`。
  - `portfolio_value / cash` 转换收窄为 `except (TypeError, ValueError)`。
  - `shares` 转换收窄为 `except (TypeError, ValueError)`。

### 5.2 为什么先做这些

- 都是确定的数值或枚举转换，不改变正常输入输出。
- 不涉及调度入口、模型训练、正式 latest/history/manifest、订单和仓位主裁决。
- 回滚简单，可用精准测试验证。

### 5.3 暂不治理范围

- 调度顶层 `except Exception`。
- 外部 I/O / 网络 / 文件边界。
- `rl_training_runtime.py` 等训练主链大文件。
- `trading_plan_generation_service_generate.py` 等正式计划生成延迟导入。
- `zcore/rules/governance/service_factory.py:379` 的疑似旧分支，后续单独复核。

## 六、后续建议

- 推荐方案：继续按 P0 小批量收窄确定异常，每批只改 1-3 个文件并跑精准 Docker 验证。
- 备选方案：先生成 P1 分类清单，再集中治理；好处是全局视野更强，代价是短期可验证代码变化更少。
- 不建议：启用全局 `BLE001` 或一次性清理 2370 处，这会制造大量噪音和回归风险。
