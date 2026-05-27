# 文件路径：fix-mypy-1.md
# 文件名：fix-mypy-1.md
# 文件职责：记录 mypy 类型检查弱门禁问题的事实、影响、治理边界、批次计划与验证结果。

# mypy 类型检查治理方案

## 0. 文档边界

- 本文档是阶段治理记录，不是长期正式 SSOT。
- 本方案只治理类型检查门禁可信度，不改变交易计划、资金、订单、仓位、scheduler 主循环、模型 latest/history/manifest。
- 若后续要把 mypy 作为正式强门禁，必须先完成分模块收敛，并同步 README / CI / 相关质量契约。

## 1. 当前结论

- 问题存在：当前默认 `mypy --strict .` 会读取根目录 `mypy.ini`，但 `mypy.ini` 设置了 `ignore_errors = True`。
- 当前禁用的 `error_code` 数量是 14 个，不是 17 个：
  - `no-untyped-def`
  - `no-untyped-call`
  - `type-arg`
  - `no-any-return`
  - `attr-defined`
  - `var-annotated`
  - `assignment`
  - `index`
  - `arg-type`
  - `override`
  - `misc`
  - `call-arg`
  - `return-value`
  - `abstract`
- 因此，当前 mypy 只能视为迁移期弱门禁，不能视为全仓 strict 类型质量证明。

## 2. 已验证事实

- `README.md` 与 CI 原本都写成 `mypy --strict .`，容易让开发者误解为全仓 strict 已有效。
- 当前同时存在两份 mypy 配置：
  - `mypy.ini`：默认生效，当前是迁移期弱门禁。
  - `pyproject.toml [tool.mypy]`：默认不会被 `mypy --strict .` 读取，因为根目录 `mypy.ini` 优先级更高；但它仍会在显式 `--config-file pyproject.toml` 或未来删除 `mypy.ini` 后改变行为。
- 双源配置风险：
  - 开发者可能误读 `pyproject.toml [tool.mypy]` 为当前正式配置。
  - 批次 2 若直接用 `pyproject.toml` 做局部 strict，必须说明这是临时探测口径，不是默认 CI 口径。
  - 在两份配置未对齐前，不允许删除 `mypy.ini`，否则 `pyproject.toml [tool.mypy]` 会隐式激活，门禁行为突变。
- Docker/app 对比验证：
  - `mypy --strict --config-file mypy.ini tools/replay_model_gate_v3.py`：通过。
  - `mypy --strict --config-file pyproject.toml tools/replay_model_gate_v3.py`：报 29 个类型错误。
- 这说明当前根目录 `mypy.ini` 会让真实类型错误不阻断。

## 3. 影响

- 直接影响：
  - mypy 当前不能有效发现字段错接、`None` 误用、参数类型错、返回值错、`Any` 泄漏等问题。
  - README / CI 口径容易制造“strict 已通过”的错误安全感。
- 业务影响：
  - 不直接改变正式交易行为。
  - 间接增加诊断失真、测试假通过、接线问题延后暴露、运行期异常的风险。

## 4. 治理原则

- 不直接全仓切 strict，避免一次性引入大量噪音。
- 不为了通过 mypy 扭曲生产语义。
- 优先治理低风险区域：
  - `tools/checks`
  - `tools/diagnostics`
  - 只读 report / validation / preflight 工具
  - cache 读取和 facts-only 辅助模块
- 每批只选择少量文件，用 Docker/app 验证。
- 双源治理纪律：
  - 短期以 `mypy.ini` 作为默认生效配置。
  - `pyproject.toml [tool.mypy]` 只作为暴露真实类型问题的临时对照口径。
  - 批次 3 前必须决定 `pyproject.toml [tool.mypy]` 的去留：删除、迁入 `mypy.ini`，或明确标注为 placeholder；不能长期保留两套有效配置口径。
- 推荐的局部严格路径：
  - 优先在 `mypy.ini` 内用 per-module / per-file 白名单逐步恢复严格检查。
  - 不优先新增第二套 CI 命令，也不依赖 `pyproject.toml` 作为长期局部 strict 配置。
  - 这样默认 `mypy --strict .` 可以逐步对白名单文件变强，同时其他未治理文件仍保持迁移期弱门禁。

## 5. 批次计划

### 批次 1：口径收敛

- 状态：已完成。
- 目标：
  - 明确当前 mypy 是迁移期弱门禁。
  - 避免 README / CI 继续暗示全仓 strict 已有效。
- 修改：
  - `README.md`
  - `.github/workflows/ci.yml`
  - `fix-mypy-1.md`
- 不改变：
  - CI 实际命令。
  - mypy 配置。
  - 交易系统运行行为。
- 当前口径锚点：
  - `README.md` 质量闸门段落已标注 `mypy（迁移期弱门禁）`。
  - `.github/workflows/ci.yml` step 名称已改为 `Type check (mypy migration gate)`。
  - 后续任何 mypy 说明不得再把当前默认命令包装成全仓 strict 类型质量证明。

### 批次 2：局部严格试点

- 状态：已完成（2026-05-27）。
- 目标：
  - 选择 1-3 个低风险工具文件，用严格配置发现并修复真实类型问题。
  - 形成可复制的局部收敛方式。
- 首批文件与结果：
  - `tools/replay_model_gate_v3.py`
    - 原因：已用 `pyproject.toml` 对照暴露 29 个真实类型问题；只读重判工具，不改变正式交易行为。
    - 处理：补充 `_as_dict()`、`_optional_float()` 等类型收窄辅助，消除可空 dict / 可空 float 的真实类型风险。
    - 相关测试：`tests/unit/tools/test_replay_model_gate_v3.py`、`tests/tools/test_replay_model_gate_v3.py`，两个同名测试文件需分开跑，避免 pytest import mismatch。
  - `tools/checks/check_index_minute_30m_backfill_plan.py`
    - 原因：只读 dry-run 工具，已有聚焦测试，和 30 分钟指数数据主链边界清楚。
    - 处理：无需代码修改，已能通过 strict。
    - 相关测试：`tests/tools/test_check_index_minute_30m_backfill_plan.py`。
- 严格口径：
  - 探测命令：`mypy --strict --config-file pyproject.toml <file>`，用于暴露当前真实类型问题。
  - 落地命令：已在 `mypy.ini` 增加局部严格白名单，并用 `mypy --strict --config-file mypy.ini tools/replay_model_gate_v3.py tools/checks/check_index_minute_30m_backfill_plan.py` 验收。
  - 不把 `pyproject.toml [tool.mypy]` 作为长期默认门禁。
- 验收：
  - Docker/app：ruff passed。
  - Docker/app：py_compile passed。
  - Docker/app：相关 pytest 7 passed。
  - Docker/app：局部 mypy strict 2 files passed。
  - Docker/app：git diff --check passed。
- 停止条件：
  - 类型修复需要改变运行时业务语义。
  - 类型修复开始触碰交易计划、资金、订单、仓位、scheduler 主循环、模型 latest/history/manifest。
  - 单个文件类型修复超过本批收益，应先记录阻断原因，换更小文件试点。

### 批次 3：逐步移除全局放松项

- 状态：局部白名单扩展中（2026-05-27）。
- 当前已扩展白名单：
  - `tools/checks/check_utf8_readonly.py`
    - 原因：只读编码检查工具，不依赖项目内部模块，已通过 strict。
  - `tools/checks/check_path_conventions.py`
    - 原因：只读路径约定检查工具，只扫描文本 / AST，不改变运行状态，已通过 strict。
  - `tools/checks/no_pyc_syntax_gate.py`
    - 原因：无产物语法闸门，只读 AST parse，不生成 `*.pyc`，已通过 strict。
- 暂未纳入：
  - `tools/checks/check_file_encoding.py`
    - 原因：仍有 `no-untyped-def` / `no-untyped-call` 类型债，本批不为凑数修改。
- 2026-05-27 扩展 5 批：
  - 扩展 A：只读类型权威/依赖检查。
    - `tools/checks/check_type_authority.py`
    - `tools/checks/check_dependencies.py`
    - 结果：2 个文件均已通过 `pyproject.toml` strict 探测，并纳入 `mypy.ini` 局部严格白名单。
  - 扩展 B：随机性使用只读报告与闸门。
    - `tools/checks/random_usage_report.py`
    - `tools/checks/random_usage_gate.py`
    - 结果：2 个文件均已通过 `pyproject.toml` strict 探测，并纳入 `mypy.ini` 局部严格白名单。
  - 扩展 C：只读扫描类工具。
    - `tools/checks/scan_large_py.py`
    - `tools/checks/scan_suspect_tests.py`
    - `tools/checks/scan_broken_init_imports.py`
    - 结果：3 个文件均已通过 `pyproject.toml` strict 探测，并纳入 `mypy.ini` 局部严格白名单。
  - 扩展 D：数据状态只读诊断。
    - `tools/diagnostics/unified_metadata_recent_consistency_check.py`
    - `tools/diagnostics/mode_b_data_types_check.py`
    - `tools/diagnostics/datatype_fix_check.py`
    - 结果：3 个文件均已通过 `pyproject.toml` strict 探测，并纳入 `mypy.ini` 局部严格白名单。
  - 扩展 E：兼容面只读诊断。
    - `tools/diagnostics/compat_surface_inventory.py`
    - 结果：1 个文件已通过 `pyproject.toml` strict 探测，并纳入 `mypy.ini` 局部严格白名单。
  - 本轮未纳入：
    - `tools/checks/check_tushare_token.py`
    - `tools/diagnostics/tushare_connection_check.py`
    - 原因：两个文件虽通过 mypy strict，但在当前 ruff 命令下命中既有 `E402`；本批不扩大到导入顺序调整。
- 本轮扩展原则：
  - 只纳入 strict 已通过的文件。
  - 不为凑数修改仍有类型债的文件。
  - 不碰正式交易计划、资金、订单、仓位、scheduler 主循环、模型 latest/history/manifest。
- 目标：
  - 在已有局部试点稳定后，再逐项评估是否移除 `ignore_errors=True` 或恢复部分 `error_code`。
- error_code 恢复优先级：
  - 第一波：`return-value`、`call-arg`、`arg-type`、`attr-defined`、`override`、`abstract`。
    - 价值：优先抓真实运行期风险，例如传参错误、返回值错、字段错接、继承签名漂移、抽象类误实例化。
  - 第二波：`assignment`、`index`、`misc`。
    - 价值：继续收敛赋值、索引和复杂类型错误，但噪音可能更高。
  - 第三波：`no-untyped-def`、`no-untyped-call`、`type-arg`、`var-annotated`、`no-any-return`。
    - 价值：补类型完整性，但大概率带来大量注解债，最后治理。
- tests 策略：
  - 批次 3 不优先全量恢复测试目录的 `no-untyped-def`。
  - 测试文件是否长期豁免缺注解，需单独评估；不得让测试注解债阻塞源代码真实类型 bug 收敛。
- 双源收口：
  - 在 `mypy.ini` 与 `pyproject.toml [tool.mypy]` 未明确对齐前，不允许删除 `mypy.ini`。
  - 批次 3 必须同步决定 `pyproject.toml [tool.mypy]` 的处理方式，避免配置口径漂移。
- 停止条件：
  - 类型修复开始触碰正式交易行为。
  - 为了过 mypy 需要大范围重构。
  - 噪音超过本批收益。
  - 双源配置未对齐，却需要删除或替换 `mypy.ini`。

## 6. 不采纳或暂缓建议

- 已采纳 `mypy.ini` 局部严格白名单：
  - 原因：两个首批文件已通过 strict 验证，可以让默认 mypy 口径对这些文件真实生效。
  - 边界：只覆盖 `tools/replay_model_gate_v3.py` 与 `tools/checks/check_index_minute_30m_backfill_plan.py`，不扩大到全 `tools/` 或正式交易主链。
- 暂不增加“禁止重新 disable error_code”的 CI 硬门禁：
  - 原因：当前仍处迁移期，过早增加硬门禁可能把局部治理升级成全局流程负担。
  - 后续只有在某个 error_code 已恢复并稳定后，才考虑针对该 code 增加轻量防回退检查。
- 暂不优先治理 `strategies/ai_traders`：
  - 原因：训练层注解漂移和依赖边界更复杂，不适合作为 mypy 局部严格第一批。
