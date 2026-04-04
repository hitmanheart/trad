# 文件路径：docs/architecture/CONFIG_CACHE_GOVERNANCE.md
# 文件名：CONFIG_CACHE_GOVERNANCE.md
# 文件职责：定义项目配置缓存的正式口径、例外白名单、reload 规则与 Phase 1 最小治理边界，避免未来新增散落配置缓存和错误热加载。

# 配置缓存治理（Config Cache Governance）

## 结论小结

- 目标：把“配置怎么缓存、谁可以 reload、哪些模块允许自带配置缓存”讲清楚，避免以后新增模块又各写一套 `_config_cache`。
- 为什么要做：如果配置缓存继续散落，最直接的后果不是“代码不好看”，而是交易计划、风控阈值、数据源参数可能在不同模块里拿到不同版本，最后影响回测可信度和实盘前判断质量。
- 做完如何判断有没有用：看 4 件事——主配置 getter 不再被误报为重复读盘、正式入口变少、私有配置缓存有白名单、`reload_config()` 的使用边界能说清楚。

## 1）当前事实（按代码与 Docker 事实）

- 主配置正式 SSOT（单一事实来源，人话：正式唯一口径）是：
  - `config/unified_config_v2.py`
- 当前 `get_system_config()` 的真实路径：
  - `get_system_config() -> get_unified_config().system`
- 当前 `get_unified_config()` 的真实语义：
  - 只有在 `self._config is None` 时才调用 `_load_config()`
  - 首次加载后返回进程内缓存对象
- 当前 `reload_config()` 的真实语义：
  - 显式清空 `_config / _config_data / _main_config_data / _main_config_path`
  - 然后重新 `_load_config()`
- 当前 Docker 验证结论：
  - 重复调用 `get_system_config()` 不会重复读取配置文件
  - `same_object=True`
  - `_load_json_config` 调用计数在首次加载后保持不变

## 2）问题判断

- 问题 1：`get_system_config()` 是否“每次都文件 I/O”
  - 结论：不是
  - 说明：当前主配置入口已经是“单例 + 懒加载 + 显式 reload”
- 问题 2：项目是否存在配置缓存治理问题
  - 结论：存在
  - 真问题不是 getter 没缓存，而是：
    - 配置入口并存
    - 少量模块自带私有 `_config_cache`
    - `reload_config()` 口径未形成统一治理文档
    - `get_raw_config_data()` 这类整包深拷贝接口仍保留给旧兼容链路
- 问题 3：是否应立即把配置正式接入统一缓存引擎
  - 结论：当前不建议
  - 原因：主配置本身已具备进程级缓存；现在更值得先治理“入口与边界”

## 3）当前结构 → 目标结构

- 当前结构
  - 主配置：`config/unified_config_v2.py`
  - 旁路配置管理器：
    - `config/time_window_config.py`
    - `zcore/mapping/config_manager.py`
    - `zinfra/config/app_config_manager.py`
  - 私有 `_config_cache` 例外：
    - `config/time_window_config.py`
- 目标结构
  - 主交易/风控/训练/数据下载主链优先只读 `config.unified_config_v2`
  - 私有配置缓存必须进入白名单
  - `reload_config()` 必须有明确的使用边界
  - `get_raw_config_data()` 只保留给旧兼容场景，不再作为新代码默认入口

## 4）正式口径（Phase 1 立即生效）

- 正式配置读取入口白名单
  - `config.unified_config_v2.get_*_config()`
  - `config.unified_config_v2.get_config_value()`
  - `config.unified_config_v2.get_raw_config_data()`（仅旧兼容）
  - `config.unified_config_v2.reload_config()`
- 正式读取原则
  - 新代码优先使用 typed getter（强类型 getter，人话：按固定字段拿配置）
  - 非必要不得直接 `open()` 读取主业务配置 JSON/YAML
  - 非必要不得新建模块级 `_config_cache`
- 正式热加载原则
  - 主配置热加载只认 `config.unified_config_v2.reload_config()`
  - 业务模块禁止为了“图方便”在运行路径里偷偷刷新主配置
- 整包配置原则
  - `get_raw_config_data()` 属于兼容桥，不属于推荐新入口
  - 新代码若只需要一个字段或一个 typed config，禁止为了省事整包复制

## 5）私有配置缓存白名单（Phase 1）

- 当前允许保留的 `_config_cache` 仅 1 处：
  - `config/time_window_config.py`
    - 原因：它是专用时间窗口配置管理器，自成单例与专用 JSON 载体
- Phase 1 规则
  - 不新增第二处私有 `_config_cache`
  - 若确需新增，必须先更新本文件与相关契约测试
- 对当前例外的判断
  - `time_window_config.py`
    - 可暂留
    - 后续应继续作为“专用配置管理器例外”管理
- 已完成收口
  - `zservices/services/background_service_manager.py`
    - 已移除私有 `_config_cache`
    - 当前改为直接读取 `config.unified_config_v2 -> background_services`

## 6）不建议做的事

- 不建议给 `get_system_config()` 再包一层全局缓存
- 不建议把“配置缓存”和“业务数据缓存”混成一套治理
- 不建议一口气删掉所有专用配置管理器
- 不建议把 `get_raw_config_data()` 继续当成新代码默认入口

## 7）推荐方案（最省心）

- 方案 A：Phase 1 先做“规则 + 文档 + 契约测试”守门
- 为什么推荐：
  - 改动最小
  - 风险最低
  - 能先阻止未来继续长出新的散落缓存
- 具体动作：
  - 把本文件纳入 README / 项目契约索引
  - 用契约测试锁住：
    - `get_system_config()` 的懒加载缓存语义
    - `get_raw_config_data()` 的防御性深拷贝语义
    - 私有 `_config_cache` 白名单

## 8）备选方案（更强但更复杂）

- 方案 B：建设配置快照中心
  - 统一版本号
  - 统一只读快照
  - 统一 reload 传播
- 不优先推荐原因：
  - 改动跨层
  - 需要补更多运行时契约
  - 当前收益不如“先收口入口和例外”直接

## 9）后续演进建议

- Phase 1
  - 文档与测试守门
  - 不大改生产代码
- Phase 2
  - 盘点旁路配置管理器的正式消费者
  - 决定哪些要并入主 SSOT，哪些保留专项例外
  - 当前已完成第一刀：
    - `zservices/services/background_service_manager.py` 已从私有 `_config_cache + legacy services` 收口到 `config.unified_config_v2 -> background_services`
- Phase 3
  - 如确有必要，再评估是否引入统一配置快照中心

## 10）可执行验收

- 验收 1：README 和 `docs/architecture/PROJECT_CONTRACTS.md` 能找到本文件入口
- 验收 2：契约测试能证明 `get_system_config()` 重复调用不重复加载
- 验收 3：契约测试能证明 `get_raw_config_data()` 返回防御性副本
- 验收 4：契约测试能锁住私有 `_config_cache` 白名单，防止未来新增散落缓存
