# DI 治理契约

## 目的

- 主 DI SSOT 始终是 `zinfra.di.container.Container`。
- 本文治理服务创建与生命周期边界，不替代 Import Linter 的依赖方向检查。
- 不以命中数量清零为目标；每个存量例外必须可分类、可说明、可回滚，并有退出条件。

## 生命周期边界

- 组合根：只有 `bootstrap_app_services.py` 可跨层注册应用服务；它只装配，不包含业务规则。
- 默认应用服务：通过类型接口从主容器解析，并由注册 scope 决定生命周期。
- 版本化服务：调用方必须显式提供版本或路径，使用 provider/factory 创建 transient 实例；不得污染默认 singleton 的模型、配置或缓存。
- 技术对象工厂：`BaseFactory` / `SingletonFactory` 只管理技术对象，不成为业务服务的第二生命周期 SSOT。
- `ServiceGovernanceFactory` 只管理已登记的治理 adapter/registry；不得扩展为通用应用服务定位器。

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

## 当前治理顺序

1. 建立 AST 基线与防回流护栏。
2. 移除 `ServiceGovernanceBase` 的隐式审计服务定位。
3. 收口 `ServiceGovernanceFactory` 的 registry 边界与审计透传。
4. 区分 `MarketEnvJudgeService` 默认 singleton 与版本化 transient provider。
5. 复扫存量例外，缩小 allowlist，不新增第二 DI 容器或第二服务主链。

## 回滚

- 每个迁移批次只回退该批的 facade/注入/注册与测试变更。
- 回滚不得覆盖运行产物、模型指针、数据、订单、仓位或调度状态。
