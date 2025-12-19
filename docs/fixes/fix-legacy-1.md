# fix-legacy-1：legacy/adapter/兼容/废弃 代码调研与治理建议

## 结论小结

- 结论：仓库内大量出现 legacy/adapter/compat/兼容/废弃 关键词，其中一部分是“迁移期兼容层”（应保留并收敛到统一出口），另一部分是“导入面不稳定/重复接口/无引用的遗留脚手架”（应清理或合并）。
- 当前最高收益低风险项：先修复“导出面/导入路径”导致的 pytest 收集期 ImportError，再做分阶段清理；避免跨层重构，优先以 share.types/share.interfaces 作为稳定契约面。
- 已落地的最小修复（本次变更）：
  - share.types 补齐 IntegrityLevel/IntegrityStatus/DataFrequency/MarketType 顶层导出，避免接口层与实现层导入失败。
  - share.interfaces 收敛为“统一导出面”，补齐 CatalogEntry/CatalogSnapshot/IServiceRegistry/IDataIntegrityService/... 等关键符号，并对少量历史误用（例如从 share.interfaces 导入 ValidationLevel）提供兼容 re-export。
  - config.unified_config_v2 补齐 LegacyConfigAdapter，满足迁移契约测试。
  - zinfra.persistence.unified_data_manager 修复缓存元数据加载/保存逻辑，避免把 CacheCompatibilityAdapter 覆盖成 dict（破坏契约）。
- 本轮新增的“导入面/签名契约修复”：
  - zservices.visualization.visualization_manager 修复初始化签名与基类 UnifiedManager 的契约不一致（禁止把 config_manager 透传给基类），并补齐 manager 必需方法（get_visualization_service/get_service_status/_update_performance_metrics/_update_component_status 等），使 safe pytest 能继续推进。

## 调研范围与命中点（Anti-Split 关键字）

- 关键字：legacy / dapter / compat / compatibility / deprecated / deprecate / 兼容 / 废弃
- 典型命中（代表性，不穷举）：
  - 文档/规划：docs/LEGACY_CODE_README.md、docs/rfc/*、.claude/*（大量“迁移/向后兼容”说明）
  - 扫描脚本：scripts/track_legacy_code.py（用于统计/追踪 legacy 模式）
  - 兼容适配器：zinfra/cache_compatibility_adapter.py、zinfra/external/adapters/coverage_format_adapter.py
  - 明确废弃：zinfra/di/service_factory.py（DeprecationWarning + 指向 zservices.governance.service_factory）
  - 迁移/兼容测试：	ests/migration/*、	ests/contracts/*（大量 backward compatibility contract）

### 关键命中摘要（用于证明未脑裂开发）

- config 兼容/legacy：
  - config/config_manager.py（“旧版配置管理器 - 为保持向后兼容而保留”）
  - config/unified_config.py（存在 LegacyConfigAdapter）
  - config/unified_config_v2.py（存在 LegacyConfigAdapter；本轮已按契约补齐）
- zinfra 兼容/废弃：
  - zinfra/cache_compatibility_adapter.py（CacheCompatibilityAdapter：缓存兼容层）
  - zinfra/config/data_type_compatibility.py（DataTypeCompatibilityManager：迁移期键名兼容+监控）
  - zinfra/di/service_factory.py（DeprecationWarning：保留向后兼容 API 的门面）
- 可视化链路：
  - zservices/visualization/visualization_manager.py（本轮修复基类签名不一致导致的 TypeError）
  - zservices/visualization/visualization_service.py（服务治理基类链路：zcore.rules.governance.service_base）

## 识别出的“遗留技术债”类型

- 导出面不稳定（高频、低风险修复，高收益）
  - 症状：实现层/测试从 share.interfaces 导入 CatalogEntry/IntegrityLevel/IServiceRegistry/...，但 share/interfaces/__init__.py 未导出，导致收集期 ImportError。
  - 根因：Share 层“稳定导出面”未完整实现；迁移期新增接口/类型后未同步到聚合入口。
  - 建议：以 share.interfaces/share.types 为唯一稳定入口，新增接口/类型必须同步导出并覆盖契约测试。

- 重复/冲突的接口命名（中风险，需要阶段性治理）
  - 示例：IServiceRegistry 在 share/interfaces/i_service_registry.py 与 share/interfaces/i_service_factory.py 均定义，语义/方法签名不同。
  - 风险：调用方“看似同名”但契约不同，容易误用或造成 Mock spec 不一致。
  - 建议：明确一个为 canonical（建议以 share/interfaces/i_service_registry.py 为 IServiceRegistry），另一个改名或仅内部使用，并在迁移窗口内提供显式别名与 DeprecationWarning。

- 兼容层散落（中风险，中期收敛）
  - 症状：同一兼容语义同时出现在多个模块（例如 config 的 legacy adapter、cache 的 compatibility adapter、各类“便捷函数兼容入口”）。
  - 建议：建立单一兼容边界（例如 share.compat 或 zinfra.compat），将“旧名 -> 新名”的 shim 集中管理，并把“兼容窗口/移除计划”写入 RFC/文档。

## 文件级分类清单（按“迁移期必要” vs “技术债候选”）

### 迁移期必要兼容层（应保留，但要收敛到统一出口）

- `config/unified_config_v2.py`
  - 类型：LegacyConfigAdapter / legacy_adapter
  - 判定：迁移期必要（契约测试已依赖），但需要明确“旧接口兼容窗口”和最终移除路径。
- `zinfra/cache_compatibility_adapter.py`
  - 类型：CacheCompatibilityAdapter（对不同缓存实现做统一适配）
  - 判定：迁移期必要（测试与部分业务模块有引用）；应避免被误覆盖/误用为 dict（本轮已做契约修复）。
- `zinfra/config/data_type_compatibility.py`
  - 类型：DataTypeCompatibilityManager（键名迁移兼容 + 监控）
  - 判定：迁移期必要（兼容逻辑明确且带监控，属于“可治理”的兼容层）。
- `zinfra/di/service_factory.py`
  - 类型：废弃门面（DeprecationWarning + Adapter 委托）
  - 判定：迁移期必要（对旧调用方的 fail-fast 入口），但必须清点调用方并推动迁移到新工厂。

### 遗留技术债候选（需清点引用，按阶段 deprecate/合并/删除）

- `config/config_manager.py`
  - 风险：属于旧配置系统；且存在跨域依赖倾向（需核查是否违反 Training Layer Boundaries）。
  - 治理：优先清点引用点 → deprecate → 替换为 SSOT（zinfra.config.*）→ 删除。
- `config/unified_config.py`
  - 风险：与 v2 存在功能重复（同名 LegacyConfigAdapter），容易造成“哪个是 SSOT”混乱。
  - 治理：降级为只读/转发（明确 deprecate），把兼容窗口统一到 v2。
- `indicators/training_adapter.py` / `indicators/training_utils_adapter.py`
  - 风险：训练/指标的 adapter 层容易扩散（复用边界不清）。
  - 治理：以“统一训练契约（schema+interfaces）”为中心收敛导出面，禁止到处 re-export。
- `strategies/rl_strategy_adapter.py`、`news/ml/model_trainer_adapter.py`、`zapi/adapters/*`、`zinfra/adapters/*`、`zservices/*/adapters*.py`
  - 风险：适配器繁多，需分组：哪些是“边界适配”（必要），哪些是“历史搬运”（可删）。
  - 治理：按引用与 Import Linter 合约逐一收敛；先不跨层重构，只做“集中 shim + 明确弃用”。

### 工具/文档（用于治理本身，不直接影响生产）

- `scripts/track_legacy_code.py` / `scripts/verify_deprecated_removal.py` / `tools/migration/compatibility_checker.py`
  - 判定：治理工具（建议保留）；但输出/规则要对齐 docs/rfc 的阶段计划。
## 长期、统一、干净的处理方案（分阶段，避免风险）

### Phase 0（立刻做，最小闭环：收集期稳定 + 契约明确）

- 目标：
  - pytest 收集期不再因 ImportError/ModuleNotFoundError/IndentationError 中断（fail-fast，但不“静默吞错”）。
  - 稳定导出面：把跨层/跨模块公共符号收敛到 share.types/share.interfaces 统一出口。
- 手段（低风险高收益）：
  - 继续以“缺什么补什么”的方式修复聚合导出（但每次必须补契约测试或命中引用证据）。
  - 对“错误导入路径”的历史调用方：只加 shim/re-export，不跨层搬模块。

### Phase 1（收敛兼容边界：把兼容层从“散落”变成“可治理”）

- 目标：
  - 把兼容逻辑集中到少数几个明确边界模块，减少全仓库的“隐式兼容”。
  - 每个兼容点都能回答：兼容谁、兼容到何时、如何回滚。
- 建议落点（不跨层）：
  - config：保留 config/unified_config_v2.py 的 LegacyConfigAdapter 作为唯一“配置旧接口兼容入口”；把 config/unified_config.py 逐步降级为只读/转发（标注 deprecate）。
  - zinfra：保留 zinfra/cache_compatibility_adapter.py、zinfra/config/data_type_compatibility.py 作为迁移期必要兼容层，并将其使用点纳入 scripts/track_legacy_code.py 的统计输出（Phase 化治理）。

### Phase 2（清理遗留技术债：重复定义/错误依赖/破损导入面）

- 目标：
  - 清理“重复定义/同名不同义”的接口与适配器，避免 Mock/契约不一致。
  - 清理破损导入面：凡是靠“错误路径导入”幸存的调用方，要么迁移，要么集中 shim。
- 关键动作：
  - 重复接口（如 IServiceRegistry 多处定义）：明确 canonical 定义与文件路径；其余改名或仅内部使用，并加 DeprecationWarning。
  - 旧 ConfigManager（config/config_manager.py）：明确其是否仍被生产链路使用；若仅为历史脚手架，则进入 deprecate → 删除流程（必须先列引用点 + 回滚策略）。

### Phase 3（强约束落地：让“统一干净”可持续）

- 目标：
  - 让“分层 + 导入契约 + 兼容窗口”变成门禁而非口头约定。
- 关键动作：
  - 以 Import Linter 合约（pyproject.toml 的 [tool.importlinter]）为准，持续阻断反向依赖与训练域越界。
  - 将 “compat/legacy shim” 的移除窗口写入 docs/rfc，并在 CI/健康检查中 fail-fast（禁止静默降级）。

## 回滚策略（必须可操作）

- 导出面回滚：回滚 share.types/share.interfaces 的 __init__.py 改动即可恢复到“旧导出面”，不会影响底层实现模块。
- 兼容层回滚：compat shim 只做“旧名 -> 新名”转发，回滚不会破坏新实现；但会让旧调用方再次暴露 ImportError（fail-fast）。
- 行为回滚：所有“初始化签名/委托方法”的修复保持最小语义，回滚点集中在单文件（例如 zservices/visualization/visualization_manager.py）。

## 验证清单（最小验证 → 全量验证）

- 最小验证（本轮必须）：
  - `docker compose exec app sh -lc "pytest -c pytest.safe.ini --maxfail=1 --disable-warnings"`
- 建议全量验证（下一轮再做）：
  - `docker compose exec app sh -lc "pytest -c pytest.safe.ini --disable-warnings"`
  - `docker compose exec app sh -lc "lint-imports --config pyproject.toml"`

- Phase 0（本次 / 立即收益）：稳定导出面与最小契约修复
  - 目标：pytest safe 集至少不在收集期因 ImportError/类型覆盖而崩溃。
  - 手段：补齐 share.types/share.interfaces 导出 + LegacyConfigAdapter shim + 修复缓存元数据覆盖问题。

- Phase 1（低风险清理）：删除/隔离无引用且导入路径破损的遗留脚手架
  - 标准：全仓无引用（rg / import linter / 运行期健康检查） + 导入失败或明确不可达。
  - 产出：减少“看似存在但不可用”的 adapter 目录/文件，降低未来维护成本。

- Phase 2（结构收敛）：建立单一兼容边界模块
  - 建议位置：share/compat/（仅包含 re-export 与 DeprecationWarning，不引入跨层依赖）。
  - 规则：
    - 旧路径/旧符号只在 compat 中保留；业务代码只依赖新路径。
    - compat 的每个 alias 都必须有对应的迁移 issue + 移除版本号。

- Phase 3（治理与门禁）：用测试/Import Linter 固化分层与兼容窗口
  - lint-imports fail-fast（DESIGN.md 已要求），避免出现新的“跨层导入/重复实现”。
  - 对 compat alias 增加计数/告警（例如 migration monitor），推动窗口内逐步清零。

## 本次变更清单（实现层面）

- .gitignore：放行根目录文档 ix-legacy-1.md（避免被 Root markdown policy 忽略）。
- config/unified_config_v2.py：新增 LegacyConfigAdapter + legacy_adapter 全局实例，满足 v2 迁移契约。
- share/types/__init__.py：新增顶层导出 DataFrequency/MarketType/IntegrityLevel/IntegrityStatus，修复接口层依赖。
- share/interfaces/__init__.py：补齐聚合导出面（接口 + 关键 dataclass），并对 ValidationLevel/IntegrityLevel/IntegrityStatus 提供兼容 re-export。
- zinfra/persistence/unified_data_manager.py：修复 _load_cache_metadata/_save_cache_metadata，避免覆盖 CacheCompatibilityAdapter 类型。
- pytest.safe.ini：设置 cache_dir=/tmp/pytest_cache，降低容器权限相关噪音。
