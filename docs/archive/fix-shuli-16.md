# Archived: fix-shuli-16 · 配置合约修复规划（LegacyConfigAdapter & Docker 数据路径）

> 说明
> - 本文件为根目录 `fix-shuli-16.md` 的归档副本，仅保留历史调研与规划记录，不再作为当前迭代的执行蓝图。
> - 归档原因：
>   - `LegacyConfigAdapter` / Docker 数据路径相关的配置问题，已在后续 fix 文档（如 `fix-shuli-17.md`）和新的配置系统方案中重新梳理；
>   - 原 `fix-shuli-16` 标注为“规划级”且未直接落地代码，继续放在根目录容易造成并行 fix 的信息噪音。
> - 后续如需参考 LegacyConfigAdapter 或 Docker 数据路径合约的历史讨论，可在本归档文件中查阅原始内容。

（以下为原 `fix-shuli-16.md` 正文的拷贝，用于历史参考）

*** Original Content Below ***

# fix-shuli-16 · 配置合约修复规划（LegacyConfigAdapter & Docker 数据路径）

- 结论小结
  - 本文档仅做「规划级」设计，不直接修改代码，实现与否由 Owner 决定后再启动具体实施。
  - 包含两个独立但相关的配置合约问题：
    1. `LegacyConfigAdapter` 合约修复 + 下线路径评估；
    2. Docker 环境下数据路径合约（`/app/trad_data`）的修复规划。
  - 对于 `LegacyConfigAdapter`：建议先补齐当前测试合约，再在确认业务已全部迁移后，按严格流程下线；删除绝不能直接在当前状态进行。

---

## A. LegacyConfigAdapter 合约修复与下线评估

### A.1 背景与现状

- 组件位置与角色
  - 文件：`config/unified_config.py:458` 起
  - 内容：
    - 类 `LegacyConfigAdapter`：
      - 自称“遗留配置适配器 - 保持与旧代码的兼容性”；
      - 内部使用 `_unified_config`（`UnifiedConfigManager` 单例）从 `config/config.json` 读取配置。
    - 全局实例：`legacy_adapter = LegacyConfigAdapter()`；
    - 若干兼容函数：
      - `get_data_source_priority(data_type: str) -> list` → `legacy_adapter.get_data_source_priority(...)`；
      - `get_tushare_config() -> dict[str, Any]` → `legacy_adapter.get_tushare_config()`；
      - `get_cache_config() -> dict[str, Any]` → `legacy_adapter.get_cache_config()`。
  - README 角色描述：
    - 在配置系统重构章节中，多次提到 `LegacyConfigAdapter` 用于“向后兼容/旧代码无缝迁移”。

- 合约测试现状
  - 文件：`tests/contracts/test_unified_config_v2_contract.py`
  - `TestLegacyConfigAdapterContract` 的期望（节选）：
    - `test_legacy_adapter_initialization`：
      - `adapter = LegacyConfigAdapter()`；
      - 期望：`hasattr(adapter, "unified_manager")` 且类型是 `UnifiedConfigManagerV2`。
    - `test_legacy_data_source_priority`：
      - 期望 `adapter.get_data_source_priority()` 无参数、返回 `dict`。
    - `test_legacy_tushare_config`：
      - 期望 `adapter.get_tushare_config()` 返回 `dict`。
    - `test_legacy_cache_config`：
      - 期望 `adapter.get_cache_config()` 返回包含 `"redis"` 与 `"data_cache_path"` 的 `dict`。
  - 当前实现与合约不一致：
    - `LegacyConfigAdapter.__init__` 没有 `unified_manager` 属性，只持有 `self.unified_config = _unified_config`；
    - `get_data_source_priority(self, data_type: str)` 要求 `data_type` 参数，而测试假设无参版本返回整个 `dict`；
    - `get_cache_config` 当前只返回 `{ "redis": <redis_config>, "ttl_seconds": 3600 }`，没有 `data_cache_path` 字段，也没有使用 `UnifiedConfigManagerV2` 的更丰富配置。

- 结论：
  - `LegacyConfigAdapter` 是一个**正在被文档与测试依赖的兼容组件**，并非孤立废弃代码；
  - 目前它处于“半迁移”状态：接口形态介于旧系统与 `UnifiedConfigManagerV2` 之间，尚未与合约对齐。

---

### A.2 合约修复目标（不含删除）

- 合约对齐目标（短期）
  - `LegacyConfigAdapter` 应成为 `UnifiedConfigManagerV2` 的薄适配层，满足测试合约：
    1. `adapter.unified_manager` 存在且是 `UnifiedConfigManagerV2` 类型；
    2. `adapter.get_data_source_priority()`（无参数）返回 `dict[str, list[str]]`，等价于 `get_data_source_config().source_priority`；
    3. `adapter.get_tushare_config()` 返回 `dict`，来自 `UnifiedConfigManagerV2.get_data_source_config().tushare`；
    4. `adapter.get_cache_config()` 返回：
       - `"redis"`：从 `UnifiedConfigManagerV2.get_redis_config()` 映射出的字典；
       - `"data_cache_path"`：从 `UnifiedConfig` 中的 `data_cache_path` 字段获取；
       - 可用性与当前合约测试中的键名一致。

- 行为约束
  - 不改变旧调用者对兼容函数的语义：
    - `config.unified_config.get_data_source_priority(data_type)` 仍维持原有返回类型与默认行为（list）；
    - 新增无参 `adapter.get_data_source_priority()` 只用于测试与极少数业务场景（如果有）。
  - 不改变 `UnifiedConfigManagerV2` 的行为（所有引用仍以 `config/unified_config_v2.py` 为准）。

---

### A.3 LegacyConfigAdapter 修复工作步骤（合约对齐，不下线）

> 以下步骤为规划，是否执行由 Owner 决定。一旦执行，应在新的小节中记录“实际实施情况”和测试结果。

1. Step A3.1 — 调研调用方与依赖面
   - 代码搜索：
     - `rg "LegacyConfigAdapter" -n .`
     - `rg "get_data_source_priority\\(" -n config`
     - `rg "get_tushare_config\\(" -n config`
     - `rg "get_cache_config\\(" -n config`
   - 目标：
     - 确认是否存在**直接 import `LegacyConfigAdapter`** 的业务代码；
     - 确认兼容函数在业务层的使用方式（有无依赖“无参返回 dict”的路径）。

2. Step A3.2 — 设计适配层与测试对齐
   - 不改变 `LegacyConfigAdapter` 在 config 包中的对外名称（保持 import 不变）；
   - 将其内部实现调整为：
     - `__init__` 中增加 `self.unified_manager: UnifiedConfigManagerV2`；
     - 新增无参的 `get_data_source_priority(self) -> dict[str, list[str]]`：
       - 内部调用 v2 的 `get_data_source_config()`；
       - 返回结构与合约测试期望一致；
     - 保留原有带 `data_type` 参数的版本（可通过重载或在实现中区分调用方）。

3. Step A3.3 — 实施与验证（未来执行）
   - 修改 `config/unified_config.py` 中 `LegacyConfigAdapter` 的实现；
   - 在 Docker 中运行：
     - `pytest tests/contracts/test_unified_config_v2_contract.py::TestLegacyConfigAdapterContract -q`；
     - 以及所有与配置相关的回归测试。

4. Step A3.4 — 下线评估（后续阶段）
   - 在所有代码迁移完成后，评估是否可以：
     - 将 `LegacyConfigAdapter` 标记为 deprecated；
     - 或在新的大版本中彻底删除，并在 README 中明确迁移指引。

---

## B. Docker 环境数据路径合约（`/app/trad_data`）修复规划

> 本章节仅规划，不实施。等待 Owner 确认优先级后再启动。

### B.1 背景与现状

- 相关测试
  - 文件：`tests/config/test_path_service_and_manager_contracts.py`
  - 失败用例：`test_docker_environment_data_root_uses_app_trad_data`
  - 测试意图（从命名推断）：
    - 在 Docker 环境下，`data_root` 应为 `/app/trad_data`，即：
      - `PathConfig` / `PathService` / `PathManager` 在检测到 Docker 环境时，统一将数据根指向 `/app/trad_data`。

- 路径系统实现概览
  - `config/path_config.py`：
    - 定义 `Environment` 与 `PathType`，为 Docker/Development/Testing/Production 定义路径映射；
    - 对 Docker：`PathType.DATA` 的 `base_path` 为 `/app/trad_data`。
  - `config/path_service.py`：
    - 提供别名：`"data_root"` / `"unified_data"` / `"processed_data"` 等；
    - 通过 `get_path(PathType.DATA, ...)` 返回具体路径。
  - `config/path_manager.py`：
    - 内部使用 `get_path_service()` 统一获取路径；
    - 也有自己的环境检测逻辑（基于 env、`/.dockerenv`、pytest 标志等）。

- 初步判断
  - 测试失败的原因可能是：
    - 测试构造的“Docker 环境”与实际环境检测逻辑不完全匹配（例如少设置了某个 env）；
    - `PathManager` 与 `PathConfig` / `PathService` 在 Docker 判定上有偏差；
    - 或者路径映射逻辑在某处没有完全对齐测试期望。

---

### B.2 合约修复目标

- 在测试约定的 Docker 环境条件下：
  - `PathConfig` / `PathService` / `PathManager` 能够一致地返回 `/app/trad_data` 作为数据根目录；
  - 合约测试 `test_docker_environment_data_root_uses_app_trad_data` 通过。

- 同时确保：
  - 对开发环境/测试环境路径行为不产生回归；
  - 文档（`config/README.md` / README 路径部分）与实际行为一致。

---

### B.3 工作步骤规划

1. Step B3.1 — 精读测试与实现
   - 阅读：
     - `tests/config/test_path_service_and_manager_contracts.py` 中 Docker 环境相关的测试逻辑与环境构造方式（如何设置 env / monkeypatch）。
     - `config/path_config.py` 的环境枚举与 Docker 映射；
     - `config/path_service.py` 的别名映射；
     - `config/path_manager.py` 的环境检测逻辑（尤其是 `_detect_docker_environment` 和 `get_data_dir` 相关实现）。

2. Step B3.2 — 还原实际失败条件
   - 在 Docker 容器内，用最小命令重现该单个测试：
     - `docker compose exec app sh -lc "pytest tests/config/test_path_service_and_manager_contracts.py::test_docker_environment_data_root_uses_app_trad_data -vv"`
   - 打印/临时日志（可用 logger 或临时 debug 输出）：
     - 确认测试执行时：
       - 哪些环境变量被设置；
       - `PathConfig.environment` / `PathManager.in_docker` 的实际值；
       - `PathService.get_path("data_root")` 的返回。

3. Step B3.3 — 设计修复策略
   - 需要在以下选项中作出选择（由 Owner 决策）：
     1. 以当前测试期望为准：
        - 调整 Docker 环境检测逻辑，让在该测试构造的环境下，一定识别为 Docker，并返回 `/app/trad_data`。
     2. 以现有路径设计为准：
        - 如果测试构造的环境实际上更接近“本地开发/CI 环境”，可能需要调整测试合约，使其匹配设计意图；
        - 这种情况须在本文件中记录“设计与测试差异”的分析结论。
   - 无论选择哪条路径，都要确保：
     - `PathConfig` 与 `PathManager` 对 Docker 判定一致，不出现“一处认为是 Docker，一处认为是 dev”的情况。

4. Step B3.4 — 实施与测试（未来执行时）
   - 根据决策修改代码或测试：
     - 如果改代码：
       - 更新环境检测逻辑 / 路径映射逻辑；
       - 增加必要注释说明。
     - 如果改测试：
       - 明确新的合约条件（例如需要显式设置 `DOCKER_CONTAINER=1` 才认为是 Docker）并写入测试注释。
   - 在 Docker 容器中执行：
     - 目标单测；
     - `tests/config/test_path_service_and_manager_contracts.py` 全集；
     - 必要的路径相关回归测试。

---

## 结语（当前状态）

- 本 `fix-shuli-16.md` 仅做规划与影响评估：
  - A 节为 `LegacyConfigAdapter` 的合约修复与下线路径分析；
  - B 节为 Docker 数据路径合约问题的调研与修复方案草案。
- 目前尚未对代码做任何修改，也未更新测试或 README 描述。
- 当 Owner 决定「启动 A 合约修复」或「启动 B 路径修复」时，可在本文件对应章节下新增“小节：实施记录”，按 AGENT Step 1–7 执行并记录实际改动与测试结果。
