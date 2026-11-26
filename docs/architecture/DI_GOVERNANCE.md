# DI 治理契约

## 目的

- 主 DI SSOT 始终是 `zinfra.di.container.Container`。
- 本文治理服务创建与生命周期边界，不替代 Import Linter 的依赖方向检查。
- 不以命中数量清零为目标；每个存量例外必须可分类、可说明、可回滚，并有退出条件。

## 生命周期边界

- 组合根：只有 `bootstrap_app_services.py` 可跨层注册应用服务；它只装配，不包含业务规则。
- 默认应用服务：通过类型接口从主容器解析，并由注册 scope 决定生命周期。
- 主容器在同一把可重入锁内判断循环依赖并创建服务。并发获取同一 singleton 时，先完成创建，再向后续调用返回同一实例。构造过程内的循环依赖仍明确报错。
- 版本化服务：调用方必须显式提供版本或路径，使用 provider/factory 创建 transient 实例；不得污染默认 singleton 的模型、配置或缓存。
- 技术对象工厂：`BaseFactory` / `SingletonFactory` 只管理技术对象，不成为业务服务的第二生命周期 SSOT。
- `ServiceGovernanceFactory` 只管理已登记的治理 adapter/registry；不得扩展为通用应用服务定位器。
- 治理 factory 的创建入口仅可在其自身内部组合已登记 adapter；生产调用方不得调用 `create_service()`、`get_service_instance()` 或任一 `create_*_adapter()`。默认应用服务仍只能由组合根注册到主 DI 后取得。
- `SingletonFactory` 子类不得直接构造或缓存交易、数据写入、训练、模型、门禁等应用服务。展示 factory 的 `VisualizationService` 是唯一受控例外，且只能服务 UI 展示；数据加载器按数据源键选择技术 client，不得演化为通用服务注册表。
- 退役迁移：`IUnifiedServiceFactory` 与 `FactoryRegistry` 不再作为公开接口或全局注册机制保留。应用服务迁移到主 DI 或精确 Protocol；治理编排通过构造参数接收 `ServiceGovernanceFactory`；技术对象由所属 factory 显式注入。不得以新的通用 factory 替代已退役接口。

## 禁止与例外

- 生产业务代码不得新增 `get_container()` / `.resolve()` / `.try_resolve()` 服务定位器。
- 生产业务代码不得新增未分类的长生命周期 `XxxService()` 直接构造。
- 合法例外仅限容器实现、组合根、已登记 factory 或显式短生命周期版本化 provider；每项必须在 DI 护栏中记录理由、责任边界和退出条件。
- 测试不纳入生产 locator/构造统计，但应优先显式注入 fake/stub。

## 迁移纪律

1. 先按组合根、factory、短生命周期、长生命周期、兼容层、待迁移项分类。
2. 迁移时保留调用方参数、返回值、JSON 字段与产物路径；仅替换内部装配方式。
3. 优先通过显式构造参数或 Protocol 注入依赖，不在领域模块内新增容器访问。
4. 每批只迁一个职责边界，完成 Docker/app 的目标测试、Ruff、Mypy 和 Import Linter 后再进入下一批。

## 应用装配契约（2026-07-15）

- `get_container()` 只取得进程级容器，不代表任何应用服务已经注册；调用方不得把它作为应用就绪证明。
- `ServiceBootstrap.register_all_services()` 是 UI、正式 scheduler 与需要应用级服务的 CLI 的完整装配入口。它在成功返回前完成基础设施、跨层生命周期服务、zservices adapter、指标计算器与默认 MarketEnv judge 的注册；失败时不得写入“已完成”状态。
- `zinfra.di.bootstrap.initialize_services()` / `get_initialized_container()` 的“初始化”语义必须等同于完整应用装配，不能只注册 Logger。API 的 `zapi.main` 是例外：它是只登记 Evolution Mongo adapter 的最小专属组合根，不应装配不需要的应用服务。
- 对同一 `Container` 重复调用完整装配必须是幂等的：已解析的核心 singleton 与已配置 compatibility facade 不得被替换。测试需要覆盖显式 override 的地方可以直接操作测试容器，但生产 bootstrap 不得依赖重复覆盖。
- `reset_container()` 清空容器及其已配置的 `UnifiedDataManagerFactory` provider；reset 后任何 compatibility facade 必须在新的组合根完成装配后才能再次使用，不能引用已清空容器。
- `ServiceBootstrap` 不得注册返回 `None` 的“待后续覆盖”占位服务。已存在真实 owner 的 key 必须只由该 owner 注册；尚无实现的历史 key 必须保持未注册，使消费者得到明确的 `DependencyResolutionError`，而不是静默拿到 `None`。
- 回滚仅撤销本节对应的 bootstrap、组合根与测试接线；不得触及数据、模型、订单、仓位、scheduler 状态或 `latest/history/manifest`。

## 已授权迁移边界

- 本轮已获准按批次跨层迁移；每批仍只收口一个生命周期职责，并保留独立回滚点。
- `bootstrap_app_services.py` 是本轮唯一跨层组合根：`register_di_lifecycle_services` 注册 settings、治理 factory、可视化 presentation factory、`IDataOperationService`、Notification 与 TradeGate provider；`register_zservices_adapters` 注册现存的 catalog/integrity/market-data/cache/evolution adapter key。不得在 `zservices`、`zcore` 或 `zui` 内重复注册。
- `ServiceBootstrap` 调用组合根失败时必须记录错误并重新抛出；不得保留 `None` 占位符后伪装为 DI 初始化成功。Web 入口已有恢复性异常处理，会将 `di_initialized` 置为失败。回滚仅恢复该异常传播，不改变已成功注册服务的生命周期。
- settings、治理 factory 与可视化 factory 的既有 `get_*` 仅作为 compatibility facade：只能返回由组合根显式配置的实例，不得自行调用容器、注册或覆盖实例。退出条件是所有生产消费者接受显式构造参数或 Protocol；验证为 DI 护栏与对应模块测试。
- `VisualizationServiceFactory` / `VisualizationManagerFactory` 是展示适配器 factory，允许保留其本地缓存，但不注册或拥有交易、数据、训练、模型或门禁应用服务；其容器外 direct construction 仅限测试。
- `DataOperationService` 通过 `IDataOperationService` 作为 singleton 注册。模块级 singleton 与治理 adapter 只可委托该实例，不能再次直接构造。回滚仅撤销 provider/facade 接线，不触及下载、缓存或落盘逻辑。
- TradeGate 使用带 `gate_version_id` 的 transient provider；每次决策显式传入版本，不缓存、不写 active 指针，且维持当前只读门禁事实输出。它不得注册为默认 singleton，也不得接入订单、仓位或资金裁决。

## 护栏收敛标准

- DI 护栏必须拒绝新增领域 locator、模块内自注册和未分类长生命周期构造；存量减少时更新清单而非维持历史计数。
- 直接服务构造护栏以 `(相对路径, 构造名)` 为基线主键，并单独记录每个主键的生命周期类别；分类总数只用于读板，不得允许“删除一个旧构造、在另一路径新增一个构造”相互抵消。
- 每个受控例外至少记录类别、责任边界、生产消费者、迁移批次和退出条件；短生命周期 provider 的版本/路径输入必须可从调用点追踪。

## 工厂所有权盘点（2026-07-15）

| 对象 | 当前生产入口 | 允许职责 | 禁止扩张与退出条件 |
| --- | --- | --- | --- |
| `ServiceGovernanceFactory` | 组合根以 singleton 注册；scheduler、数据操作服务和系统总览将其显式传给治理编排 | 已登记治理 adapter 的审计、健康检查、编排和关停 | P2 已删除 `create_service()`、`get_service_instance()` 和三个 `create_*_adapter()` 通用创建入口；不得被业务调用方用于创建/定位应用服务。 |
| `ServiceRegistryFacade` / `UnifiedServiceRegistry` | facade 按 `ServiceType` 将 registry 放入主容器；当前无生产构造者 | 运行时状态目录、健康状态和诊断枚举 | P3 已删除 `get_service_by_type()` / `get_service()` 与 `service_instance` 存储；仅保留 metadata、状态和健康摘要，不可作为应用服务 locator。 |
| `BaseFactory` / `SingletonFactory` | 页面、可视化与数据加载局部 factory | 按页面/展示/数据源键创建或缓存技术对象 | 不得成为跨域应用服务注册表。`FactoryRegistry` 已退役；跨域生命周期需求只能由主 DI 管理。 |
| `VisualizationServiceFactory` / `VisualizationManagerFactory` | 组合根注册的展示 factory | UI 展示对象的本地缓存 | 不得拥有交易、数据、训练、模型或门禁服务；UI 改为显式 factory 注入后可移除 compatibility facade。 |
| `DataLoaderFactory` | 持久化层的显式注入优先，遗留 getter 兜底 | 按数据源键选择技术 loader client | P4 已移除对 `SingletonFactory` 的继承；`get_loader()` 仍只使用 `_loaders` / `_loader_classes` / `_default_configs`。数据源选择、凭证、缓存键和失败降级不变；不得供领域服务定位。 |

盘点验证由 `tests/unit/test_di_discipline_guard.py` 的 AST 基线执行：新增治理 factory 生产调用或 `SingletonFactory` 子类中的服务直构造，必须先更新本表的责任边界、生产消费者和退出条件；不得仅扩大测试 allowlist。
- 当前批次的直接构造分类只用于迁移排序，不得以名称模式替代真实生命周期判断。

## 并行工厂与注册表收敛台账（2026-07-15）

| 对象 | 注册/缓存对象与关闭路径 | 已核验生产消费者 | 结论与迁移批次 |
| --- | --- | --- | --- |
| `zinfra.di.Container` | 类型或 key -> scoped provider/instance；由应用组合根注册 | 正式 scheduler、数据、训练、UI 与 API 的默认应用服务 | 唯一应用服务生命周期 SSOT，保留。 |
| `ServiceGovernanceFactory` | `ServiceRegistry` 保存 `ServiceGovernanceBase` adapter；`shutdown()` 逐项 shutdown 后清空 | scheduler 与 `DataOperationService` 创建 `ServiceOrchestrator`，系统总览仅展示状态 | P2 已完成：factory 是治理运行时目录，不再具备通用创建能力；生产代码无已删除 API 调用。 |
| `ServiceRegistryFacade` / `UnifiedServiceRegistry` | 容器 string key -> 每个 `ServiceType` 的 metadata/state registration；`clear_all()` 清空 registration/health checker | 无生产构造者；当前仅接口、实现与测试覆盖 | P3 已完成：registration 不保存服务实例，facade 不提供按名取回能力，仅是运行时状态目录。 |
| `BaseFactory` / `SingletonFactory` | 局部 `_registry` / `_instances`；由所属 factory 清理 | `PageFactory`、可视化 factory、`DataLoaderFactory` | 不是应用服务 SSOT。P4 只审计子类的技术对象边界，不迁移局部展示 factory。 |
| `DataLoaderFactory` | 私有 `_loaders`、`_loader_classes`、`_default_configs`；`clear_all_loaders()` 清空 loader 缓存 | `UnifiedDataManager` 配置路径按数据源名取得 loader | P4 已移除未使用的父类 `_registry` / `_instances` 容量，保留现有本地 client 缓存语义。 |

收敛顺序固定为：P2 治理 factory 创建职责（已完成），P3 registry locator 语义（已完成），P4 技术 factory 与 `DataLoaderFactory`（已完成），P5 AST/契约防回流（已完成）。全局状态护栏对组合根配置的 compatibility provider 按路径、名称和声明次数精确登记；它们不得解析 Container 或构造应用服务。每批回滚仅撤销该批代码、测试与本表状态，不触及交易、数据、训练、模型、订单、仓位、scheduler 或 `latest/history/manifest` 产物。

## 剩余直接构造盘点

- 组合根/基础设施：`AuditService`、`UnifiedDataAccessService` 与 zservices adapter 注册器；由组合根或 zinfra bootstrap 持有，禁止在领域调用方复制构造。
- 版本化或显式短生命周期：离线 compare、replay、diagnostic 与 TradeGate factory；调用方必须保留版本/窗口输入，禁止提升为默认 singleton。
- 展示兼容：`VisualizationService` 只经已配置的 presentation factory 缓存；退出条件是展示消费者直接接收 factory/provider。
- 已收口的 DataOperation 治理 adapter：`DataOperationServiceAdapter` 的唯一生产者是由组合根配置的 `ServiceGovernanceFactory`，它只接收 `IDataOperationService` singleton provider；测试必须传入显式 fake provider。adapter 不得回退为直接构造 `DataOperationService`。回滚仅恢复这一 adapter 的 provider 接线，不触及下载、缓存或落盘逻辑。
- 已收口的 DataOperation UI 消费者：数据管理页通过 `zui.services.data_management_operations.get_data_operation_service()` 获取组合根配置的 `IDataOperationService` singleton；旧 `DataOperationService(*args, **kwargs)` 仅保留 import compatibility，参数仍按历史语义忽略。该路径只在用户明确触发下载时使用；回滚仅恢复 UI facade 名称，不触及下载执行、缓存或落盘。
- Notification 生命周期（本批）：`NotificationService` 由 `bootstrap_app_services.py` 注册为 singleton；`get_notification_service()` 仅是已配置 provider 的兼容 facade，不得自行缓存或构造。当前生产代码没有该 facade 的调用者，owner 是 `zservices`；风险仅是未完成组合根启动的遗留外部脚本会得到明确失败。回滚只撤销本服务的注册和 facade 接线，不影响交易、数据或运行产物。退出条件是遗留 import surface 停用或所有未来消费者改为显式注入。
- UnifiedSymbol 生命周期（P4.1/P5）：`IUnifiedSymbolService` 由 `bootstrap_app_services.py` 注册为 singleton；`get_unified_symbol_service()` 仅返回组合根配置的 provider，不得缓存、构造或访问容器。`DataOperationService` 与 scheduler 正式选股均通过该 facade 取得同一实例，保持股票池读取、符号过滤和返回值不变。Team Gate compare 已改为在公开入口接收显式 provider；未传入时只委托已配置 facade，CLI 必须先调用完整应用装配，禁止恢复领域内直接构造。回滚仅撤销 provider 参数与 CLI 装配接线，不触及股票池、下载任务、元数据或行情文件。
- Gap/Status 生命周期（P4.2）：`GapAnalysisService`、`UnifiedDataStatusService` 均由 `bootstrap_app_services.py` 注册为 singleton；`ServiceBootstrap` 不再为历史 `IGapAnalysisService` 写入 `None` 占位符，避免与组合根重复所有权。该历史接口声明了当前实现没有的抽象方法，不能作为实际注册契约；两个 `get_*` 仅返回组合根配置的 provider，状态服务显式接收 Gap provider。消费者包括 DataOperation 的分析/状态路径和 UI 缓存刷新，均为只读分析或状态查询，不改变下载 Web、scheduler、任务状态或数据写入。回滚只撤销这两个注册/facade 接线，并恢复原有占位符；不触及 metadata、raw 数据、任务或模型产物。
- DataDownloadWeb 生命周期（P4.3）：`DataDownloadWebService` 由 `bootstrap_app_services.py` 注册为 singleton；`get_web_service()` 仅返回组合根 provider。UI 初始下载和 scheduler 的日更/交易日历刷新统一取得该实例，保持原有下载方法、任务 metadata、异常重试和所有落盘路径不变。scheduler 仅通过本地 provider helper 取得服务，测试必须 patch 该 helper，不再 patch 具体构造器。该服务是正式数据写入适配器，但本批不执行下载/调度；回滚只撤销 provider/facade/消费者接线，不触及 raw、metadata、任务、latest/history/manifest。
- DataBaseline 生命周期（P4.4）：`DataBaselineService` 由 `bootstrap_app_services.py` 注册为 singleton；同一实例显式注入 `GapAnalysisService`。`get_data_baseline_service()`/`resolve_data_baseline_service()` 只委托组合根 provider，保留显式参数与 owner 属性优先级；`set_data_baseline_service()` 仅保留为测试注入 hook。该服务只读取股票池、交易日与本地缓存，不触发下载或落盘。回滚仅撤销 baseline 注册、facade 与 Gap 构造参数接线。
- 下载核心 Gap 生命周期（P4.5）：`UnifiedDataDownloadCore` 是一次下载/修复动作内的短生命周期核心，必须在构造时显式接收组合根拥有的 `GapAnalysisService`，不得在 `_initialize_impl()` 内构造。`UnifiedDataDownloadService` 保留可选参数兼容面：未注入时仅通过已配置 Gap facade 取同一 singleton；Web 修复、scheduler、download job 均显式传入 facade。独立诊断 CLI 在其入口注册 lifecycle services 后再取得 facade。该批不注册下载 core、不改变下载方法、原始数据/metadata 写入路径、任务状态或重试；不执行下载。回滚只撤销 core 参数和五个入口的 provider 接线。退出条件是 `UnifiedDataDownloadService` 的遗留 UI/脚本消费者全部显式注入 Gap。
- 统一账户快照生命周期（P6）：组合根只拥有默认 `runtime_data/accounting` 的 `AccountSnapshotService` singleton；该服务是 `account_epoch + account_events -> account_snapshot（内嵌 seats）` 的唯一 reducer，默认 scheduler 计划导出、账户重置和账户健康检查复用已配置 facade。调用方提供显式 epoch/events/snapshot 路径时，只允许在解析后不指向正式 accounting 的隔离根内局部构造，用于回放、比较和测试；不得复用正式 singleton，也不得另建 seat ledger producer 或用 paper/旧 snapshot 作为账户 fallback。
- 交易日历生命周期（P7）：`TradingCalendarService` 由组合根注册为 singleton；`get_calendar_service()` 仅委托已配置 provider，不得以模块级 `cache` 自行构造。消费者覆盖下载、缺口分析、scheduler、计划、训练评估和 UI 的交易日读取，均保持原有本地日历 SSOT、缓存键和空结果/降级语义。未启动组合根的遗留脚本将明确失败，必须在入口 bootstrap；回滚仅撤销注册/facade 接线，不改变交易日历文件或下载行为。
- 默认下载门面生命周期（P8）：`UnifiedDataDownloadService` 由 `bootstrap_app_services.py` 以门面的既有默认扩展开关注册为 singleton；`DataDownloadFacade()` 只能消费组合根已配置的 provider，不得自行构造下载服务。Web、治理 adapter、DataOperation 与无参数 factory 均复用该实例，保持下载 API、重试、任务 metadata 与所有落盘路径不变。带显式扩展配置的调用必须由 `unified_data_downloader_factory` 创建 isolated transient，并显式传入 facade；不得污染默认下载服务。未 bootstrap 的遗留入口将得到明确失败。回滚只撤销 provider/facade/工厂接线，不触及下载、raw、metadata 或任务状态。
- Scheduler task-state 生命周期（P9）：`SchedulerTaskStateService` 绑定单个 `DataUpdateScheduler` 的锁、队列和启动标识，必须由 scheduler 构造参数传入的 per-scheduler factory 创建，不能登记为跨应用 singleton。默认 factory 仅维持无参 scheduler 的兼容；测试与隔离入口可显式传入 factory。保持任务队列、历史、回调和 workflow 语义不变；本批不启动 scheduler、不处理请求 inbox、也不写入任务历史。回滚只恢复 scheduler 内的默认 factory 接线。
- Catalog/Integrity adapter 生命周期（P10）：组合根创建 `CatalogService` 与 `DataIntegrityService` 并显式传给对应 zservices adapter；adapter 不得在构造时自行创建底层服务。两个 adapter 仍随各自 container key 使用 singleton scope，且不改变目录扫描、完整性检查、错误降级或报告字段。Catalog 底层导入不可用时组合根保留现有 `None` 注册降级；本批不扫描目录、不执行完整性检查。回滚只恢复组合根到 adapter 的构造参数接线。
- UI shared-resource 生命周期（P11）：`zui.services.shared_resources` 的 Catalog、Gap 与默认下载服务只能从 DI container 或对应 compatibility facade 取得，不得因 UI cache miss 新建第二实例。`CatalogUIDataService` 继续是 `streamlit` cache 内的展示读模型，显式接收 Catalog 服务且不主动扫描目录。未完成组合根初始化时应明确失败；本批不渲染 UI、不执行下载或目录扫描。回滚只恢复 UI provider 接线。
- Catalog 主读口按 `CatalogSnapshot` 的 `total_files`、`total_size`、`created_at` 和条目 `modified_time` 生成既有 UI 摘要。底层目录服务兼容回退仍读旧快照的摘要和 `mtime`。两者沿用同一展示字段，只有显式刷新才允许扫描。
- `zservices.adapters` 的公开导入名按需加载各自的实现模块。组合根解析目录服务时，独立的验证缓存适配器导入失败不会触发目录服务的兼容回退。
- `ZServicesRegistration` shim（deprecated/retained）：正式 bootstrap 直接调用 `bootstrap_app_services.register_zservices_adapters`。旧 `zservices/bootstrap/service_registration.py` 仅作兼容转发。Docker 隔离验证正式装配无需旧入口。仓外调用核实后，可同步收口旧路径和专项 inventory 条目。
- P12a locator 收敛：`StockSelector`、`MarketStateProvider` 与 `DataLoaderImpl` 不得自行解析 Container。正式 scheduler 选股显式传入既有 `market_env_judge`；Team Gate compare 与未注入的兼容入口保持 `None -> neutral/no_data`，不得隐式回填默认模型。`DataLoaderImpl` 未注入 cache manager 时保持无缓存降级，不得自行注册或解析。`zapi/endpoints/evolution.py` 的 DB adapter provider 在 `zapi.main` 调用注册函数时配置；endpoint 只消费该 provider，未配置时明确返回 500。回滚仅恢复 API provider 接线，不修改交易、数据或模型产物。
- P13 运行时 locator 收敛：`BackgroundServiceManager` 与 `UnifiedQueueProcessor` 的唯一应用所有者是组合根。组合根只登记 lazy singleton；Web UI 在完成 bootstrap 后显式解析并传入启动逻辑。两个 zservices 模块中的兼容 resolver 只允许优先返回显式参数、owner 属性或组合根已配置 provider，禁止自行读取容器、注册或构造。Web UI 的后台服务只读 facade 由 `web_ui.initialize_web_di()` 显式配置，不再调用 zservices resolver；队列处理器由组合根以独立 `EventQueue` 创建，只有 Web UI 启动 worker，scheduler 不启动该 worker。退出条件是外部兼容 import surface 停用；回滚仅撤销这两个 provider/facade 接线，不影响 scheduler request、数据文件、模型或交易产物。
- P14 基础设施依赖收敛：`UnifiedDataManager` 的指标计算器与 `DataIntegrityService` 的 Gap 分析器必须由组合根在构造时提供。缺失注入时保留当前 `None -> 返回原始数据/无 Gap 分析` 的降级语义，但不得在运行时访问容器。`UnifiedDataManagerFactory` 由组合根注册为 singleton，兼容 facade 只读取已配置 provider，未 bootstrap 必须明确失败，禁止自行注册或覆盖默认 factory；其 owner 是组合根，正式消费者为 `UnifiedDataManager`、股票池与 Team Gate compare，退出条件是这些消费者均改为构造参数注入。`web_performance.di_lifecycle` 同样只使用组合根配置的 container provider；动态 key 的注册仍是展示/性能技术对象兼容机制，不得扩张为业务服务注册表，退出条件是各 getter 接收显式技术对象 factory。目录为 `zinfra` 不构成 locator 合法理由。
- 训练 sidecar replay 生命周期：`rl_training_runtime_eval_flow_helpers.py` 当前只有两个独立组合入口需要取得默认容器：selector snapshot 重建和 replay sidecar bootstrap。同一次 replay bootstrap 必须复用已解析容器完成必要的 lifecycle 注册，不得重复调用 locator。该路径只配置既有服务，不改变训练目标、评估口径、模型产物或正式账户；退出条件是两个入口都由 scheduler / training runtime 显式注入 composition provider。
- B5 UI 孤岛退役后，AST 直接服务构造基线已同步降低为 composition root 15、factory internal 5、presentation adapter 2、short-lived candidate 4、long-lived candidate 8。基线下降只反映已删除的无消费者 UI status/cache 对象；不得为了维持旧计数恢复构造或添加白名单。

## 当前 AST 生命周期台账（2026-07-14）

以下清单由 `tests/unit/test_di_discipline_guard.py` 相同的 AST 规则复扫得到。范围是生产路径中的 `XxxService()` 直接构造；不以名称推断为结论，迁移前仍须复核构造副作用和实际入口。

| 类别 | 精确位置与构造 | 生产者 -> 消费者 | 生命周期、风险与处理 |
| --- | --- | --- | --- |
| 组合根 | `bootstrap_app_services.py:81 AuditService` | 组合根 -> 治理服务 | 默认 singleton；保留。回滚仅撤销注册。 |
| 组合根 | `bootstrap_app_services.py:95 DataOperationService` | 组合根 -> IDataOperationService 消费者 | 默认 singleton；已收口。 |
| 组合根 | `bootstrap_app_services.py:101 NotificationService` | 组合根 -> 兼容 facade（当前无生产调用者） | 默认 singleton；本批已收口。 |
| 组合根 | `bootstrap_app_services.py` `UnifiedSymbolService` | 组合根 -> IDataOperation/UI/job facade | 默认 singleton；P4.1 已收口。 |
| 组合根 | `bootstrap_app_services.py` `GapAnalysisService` | 组合根 -> IDataOperation/状态服务 facade | 默认 singleton；P4.2 已收口。历史 `IGapAnalysisService` 不再注册。 |
| 组合根 | `bootstrap_app_services.py` `UnifiedDataStatusService` | 组合根 -> DataOperation/UI refresh facade | 默认 singleton；P4.2 已收口。 |
| 组合根 | `bootstrap_app_services.py` `DataDownloadWebService` | 组合根 -> UI/scheduler 下载适配器 | 默认 singleton；P4.3 已收口。 |
| 组合根 | `bootstrap_app_services.py` `DataBaselineService` | 组合根 -> GapAnalysisService | 默认 singleton；P4.4 已收口。 |
| 组合根 | `bootstrap_app_services.py:193 MarketEnvJudgeService` | 组合根 -> scheduler/交易计划 | 默认 active singleton；保留。 |
| 组合根 | `bootstrap_app_services.py:281 CatalogService` | 组合根 -> catalog 协议消费者 | 迁移期 singleton；退出条件是 catalog adapter 完成显式 provider 注入。 |
| 组合根 | `bootstrap_app_services.py:313 EvolutionMonitorService` | 组合根 -> evolution monitor 消费者 | 迁移期 singleton；退出条件是旧 zservices 注册器完全移除。 |
| 容器内部 | `zinfra/di/service_bootstrap.py:225 AuditService` | zinfra bootstrap -> 容器注册 | 基础设施 bootstrap；不属于领域服务重复所有权。 |
| 显式版本 factory | `zservices/market_env/market_env_judge_service.py:871 MarketEnvJudgeService` | versioned factory -> shadow/replay | transient，版本输入可追踪；保留。 |
| 显式版本 factory | `zservices/trading/trade_gate_service.py:140 TradeGateService` | TradeGate factory -> 只读 gate 消费者 | transient，`gate_version_id` 可追踪；保留。 |
| 技术 factory | `zservices/validation/validation_service_factory.py:130 UnifiedDataValidationService` | validation factory -> 校验调用方 | factory 内部技术对象；保留。 |
| 展示 factory | `zservices/visualization/visualization_service_factory.py:202 VisualizationService` | presentation factory -> UI | presentation 缓存；退出条件为 UI 显式接收 factory。 |
| 显式短生命周期 | `zservices/trading/max_position_size_offline_compare_service.py:507 AccountSnapshotService` | offline compare -> 报告 | compare transient；保留。 |
| 显式短生命周期 | `zservices/trading/phase0_offline_compare_service.py:265 AccountSnapshotService` | offline compare -> 报告 | compare transient；保留。 |
| 显式短生命周期 | `zservices/trading/position_sizing_mode_offline_compare_service.py:273 AccountSnapshotService` | offline compare -> 报告 | compare transient；保留。 |
| 显式短生命周期 | `zservices/trading/production_aligned_replay_account_timeline.py` `AccountSnapshotService` | formal-current research replay -> 隔离账户根 | 只使用调用方提供且解析后不指向正式 accounting 的 `account_root`，由隔离 epoch/events 确定性推导含 `seats` 的 T+1 快照；不得复用正式 singleton 或读取正式 current。 |
| P4.2 已收口 | `zui/components/data_status_display.py` | UI display -> UnifiedDataStatusService facade | 默认展示路径复用组合根 singleton；不再直接构造。 |
| P4.3 已收口 | `zui/pages/data_management_page_modules/download_business_logic.py` | UI 页面 -> DataDownloadWebService facade | 复用组合根 singleton；下载业务语义不变。 |
| D 已收口 | `zui/pages/data_management_page_modules/download_business_logic.py` | UI 页面 -> `IDataOperationService` facade | 只复用组合根 singleton；兼容 shim 待旧 import 消失后移除。 |
| 展示适配 | `zui/services/shared_resources.py:115 CatalogUIDataService` | UI shared resources -> catalog 读模型 | 展示候选；保持只读。 |
| P11 已收口 | `zui/services/shared_resources.py` | UI shared resources -> Catalog/Gap/default download | 只取组合根 provider；不得创建第二实例。 |
| 展示适配 | `zui/services/unified_status_query_service.py:531 UnifiedStatusQueryService` | UI 查询 -> 状态展示 | 展示候选；保持只读。 |
| 受控 selector 内部缓存 | `strategies/stock_selector.py:179 LocalDailyBasicFundamentalService` | StockSelector -> 本地 daily_basic 只读快照 | selector-owned 缓存，不是跨调用方应用 singleton；保留显式构造。 |
| 受控诊断 | `zcore/introspection/system_introspector.py:28 UnifiedDataAccessService` | SystemIntrospector -> 诊断输出 | 诊断工具私有对象；退出条件是 introspector 接收 provider。 |
| A 已收口 | `zcore/rules/governance/service_base.py:123 _NullAuditService` | 显式未注入降级 -> 治理基类 | 非应用服务；保留明确 warning，禁止 locator 回退。 |
| P6 默认路径已收口 | `zservices/accounting/*` | 默认账户 SSOT -> 统一 snapshot facade | 组合根只持有唯一 snapshot reducer singleton；带显式隔离账户根的调用保持 transient，禁止新增第二 reducer 或独立 seat ledger 主链。 |
| P10 已收口 | `bootstrap_app_services.py` `CatalogService` | catalog adapter -> catalog 协议消费者 | 组合根创建并显式注入；导入不可用时保持 `None` 降级。 |
| P10 已收口 | `bootstrap_app_services.py` `DataIntegrityService` | integrity adapter -> integrity 协议消费者 | 组合根创建并显式注入；不改变检查或报告语义。 |
| 组合根 | `bootstrap_app_services.py:313 EvolutionMonitorService` | adapter factory -> UI monitor | 默认 singleton；已从 zservices 注册器收口。 |
| P4.5 已收口 | `zservices/data/core/unified_download_core.py` | 短生命周期下载 core -> Gap singleton | 仅构造参数注入；不得在 core 内直接构造。 |
| P4.4 已收口 | `zservices/data/data_baseline_service.py` | module facade -> GapAnalysisService 消费者 | 仅委托组合根 provider；测试 hook 不构造实例。 |
| 受控短生命周期 | `zservices/data/data_download_web_service.py:439 UnifiedDataStatusService` | 下载 Web metadata 摘要 -> 状态 | 仅本次只读 metadata 摘要，显式 `gap_analysis_service=None`，不构造/解析 Gap；下载主链迁移另批处理。 |
| P4.3 已收口 | `zservices/data/data_download_web_service.py` | module facade -> UI/scheduler | 仅委托组合根 provider；没有模块级缓存。 |
| P4.1 已收口 | `zservices/data/data_operation_service.py` | DataOperationService -> IUnifiedSymbolService facade | 复用组合根 singleton；不再直接构造。 |
| P8 已收口 | `bootstrap_app_services.py` `UnifiedDataDownloadService` | 默认下载 facade -> Web/governance/DataOperation | 组合根 singleton；带显式扩展配置的 factory 调用保持 isolated transient。 |
| P4.2 已收口 | `zservices/data/gap_analysis_service.py` | module facade -> gap 消费者 | 仅委托组合根 provider；Core/UI 的直构造另批迁移。 |
| P4.2 已收口 | `zservices/data/unified_data_status_service.py` | module facade -> DataOperation/UI refresh 消费者 | 仅委托组合根 provider；下载 Web/UI display 直构造另批迁移。 |
| P4.1 已收口 | `zservices/data/unified_symbol_service.py` | module facade -> UI/job/DataOperation 消费者 | 只委托组合根 provider；scheduler 直接构造仍待 P5。 |
| P9 已收口 | `zservices/jobs/data_update_scheduler/scheduler_core_mixin.py` `SchedulerTaskStateService` | scheduler factory -> scheduler task state | per-scheduler factory 显式注入；不得注册为应用 singleton。 |
| P4.3 已收口 | `zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py` | scheduler handler -> 下载/交易日历刷新 | 复用组合根 singleton；保留原任务状态和重试语义。 |
| P5 已收口 | `zservices/jobs/data_update_scheduler/scheduler_stock_selection.py` | scheduler -> IUnifiedSymbolService facade | 复用组合根 singleton；保留原有初始化防御。 |
| P6 默认路径已收口 | `zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py` | scheduler -> 交易计划导出 | 默认账户快照复用组合根 facade；显式路径保持隔离 transient。 |
| 受控短生命周期 | `zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py:1695 EvolutionMonitorService` | offline eval -> 监控诊断 | 单次离线评估；退出条件是显式 factory。 |
| P7 已收口 | `zservices/trading/calendar_service.py` | calendar facade -> 28 个跨域消费者 | 组合根 singleton；模块级缓存不再拥有实例。 |
| 已收口短生命周期 | `zservices/trading/stock_selection_snapshot_replay_service.py` | PIT 选股快照重放 -> 隔离 snapshot 根 | 公开入口显式接收 provider；复用组合根与正式 selector 契约，不编排 Team Gate 或资金行为。 |
| 展示适配 | `zservices/visualization/visualization_manager.py:314 VisualizationService` | manager -> 展示 | presentation 私有缓存；退出条件为 factory 注入。 |
| 展示适配 | `zservices/visualization/visualization_service.py:703 VisualizationService` | visualization facade -> 展示 | presentation 兼容面；已受 factory 约束。 |

`P1` 至 `P6` 是后续迁移顺序，不表示可在未完成前一批验证时并行修改。除明确标为短生命周期、展示、adapter、诊断、基础设施或已收口项外，均不得新增直接构造；每批回滚只撤销该批 provider/facade/注册接线，不修改数据、模型或交易产物。

## 初始基线与护栏

- `tests/unit/test_di_discipline_guard.py` 是生产代码 DI AST 基线：只允许 5 个路径、6 次 `get_container()` 调用，范围仅为 `bootstrap_app_services.py`、`web_ui.py`、`zapi/main.py` 三个组合入口和 `zinfra/di` 的两个容器内部实现。
- 基线不等于业务依赖注入完成证明；任何 UI、zservices、zcore、普通 zinfra 模块新增 container locator 均为违规。compatibility facade 只能读取组合入口配置的 provider。
- 任何新增路径、调用次数或直接服务构造分类变化，必须同步本契约的理由、owner 与退出条件；不得以更新测试常量替代生命周期分析。
- `runtime_compat` 只能是迁移状态，不能以层目录、延迟导入或现有测试通过作为长期豁免理由。每个条目必须在本节或对应生命周期条目中有 owner、消费者、降级语义、回滚面与可执行退出批次。
- 当前重点迁移对象：`ServiceGovernanceBase`、`MarketEnvJudgeService` 的默认/版本化构造边界，以及 `ServiceGovernanceFactory` 的治理 registry 边界。

## 当前治理顺序

1. 建立 AST 基线与防回流护栏。
2. 移除 `ServiceGovernanceBase` 的隐式审计服务定位。
3. 收口 `ServiceGovernanceFactory` 的 registry 边界与审计透传。
4. 区分 `MarketEnvJudgeService` 默认 singleton 与版本化 transient provider。
5. 复扫存量例外，缩小 allowlist，不新增第二 DI 容器或第二服务主链。

## MarketEnvJudge 生命周期

- `IMarketEnvJudge` 是默认 active 模型的 singleton，只能由 `bootstrap_app_services.py` 注册并从外部组合根显式注入默认消费者。
- `IMarketEnvJudgeFactory` 是带 `model_version` 或模型路径的 transient provider；每次调用创建独立服务，不缓存、不写 active pointer，也不读取主容器。
- shadow 验证、daily-facts 刷新、RL replay 必须使用 versioned provider；它们可在单次运行内由调用方按版本缓存，但不得共享默认 singleton。
- 交易计划与 RL 默认特征路径只能接收注入的 `IMarketEnvJudge`。在其正式组合根完成接线前，禁止用 `get_container()` 或新的兼容 locator 替代直接构造。
- 正式 scheduler 必须由组合根构造并持有默认 `IMarketEnvJudge`，再将其传给交易计划 runtime 与 RL 训练运行时。未注入的非正式入口只能报告 `market_env_judge_not_injected`，不得自行创建默认实例。
- `MarketEnvJudgeFactory` 内的一处构造是受控版本化 provider，不属于长生命周期服务例外。

## 回滚

- 每个迁移批次只回退该批的 facade/注入/注册与测试变更。
- 回滚不得覆盖运行产物、模型指针、数据、订单、仓位或调度状态。
