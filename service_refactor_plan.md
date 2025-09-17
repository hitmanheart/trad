# 服务层重构计划

## 当前依赖分析

### UnifiedDataDownloader对CatalogService的依赖

1. **初始化依赖** (第89行)
   ```python
   self.catalog_service = CatalogService()
   ```

2. **元数据更新** (第1665行)
   ```python
   self.catalog_service.update_entry_after_download(
       symbol=symbol, data_type="stock_daily", file_path=str(stock_file_path)
   )
   ```

### GapAnalysisService对CatalogService的依赖

1. **初始化依赖** (第167行)
   ```python
   self.catalog_service = CatalogService(path_manager)
   ```

2. **数据覆盖查询** (第1406行)
   ```python
   return self.catalog_service.get_symbol_coverage(
       symbol=symbol,
       data_type=catalog_data_type,
       start_date=start_date.strftime("%Y-%m-%d"),
       end_date=end_date.strftime("%Y-%m-%d"),
   )
   ```

3. **快照获取** (第1690行)
   ```python
   current_snapshot = self.catalog_service.get_current_snapshot()
   ```

## 重构策略

### Phase 5.1: 创建服务接口抽象层

**目标**: 定义统一的数据服务接口，支持渐进式迁移

**实现**:
1. 创建 `IDataCatalogService` 接口
2. 定义标准化的方法签名
3. 支持多种实现（传统CatalogService + 新统一服务）

### Phase 5.2: 重构UnifiedDataDownloader

**目标**: 移除对CatalogService的直接依赖

**策略**:
1. **依赖注入改造**
   - 通过构造函数注入 `IDataCatalogService`
   - 支持运行时切换实现

2. **接口适配**
   - 使用统一接口方法
   - 保持现有功能不变

3. **向后兼容**
   - 默认使用CatalogServiceAdapter
   - 支持配置切换到新服务

### Phase 5.3: 重构GapAnalysisService

**目标**: 统一数据访问方式

**策略**:
1. **接口统一**
   - 使用 `IDataCatalogService` 接口
   - 标准化数据查询方法

2. **性能优化**
   - 批量查询支持
   - 缓存机制集成

### Phase 5.4: 服务注册与配置

**目标**: 通过依赖注入容器管理服务

**实现**:
1. 在 `app_config.py` 中注册服务
2. 支持配置驱动的服务选择
3. 提供迁移开关

## 实施计划

### 步骤1: 创建接口抽象层
- [ ] 定义 `IDataCatalogService` 接口
- [ ] 实现 `CatalogServiceAdapter` (已完成)
- [ ] 创建统一服务实现

### 步骤2: 重构UnifiedDataDownloader
- [ ] 修改构造函数，支持依赖注入
- [ ] 替换直接调用为接口调用
- [ ] 添加配置支持

### 步骤3: 重构GapAnalysisService
- [ ] 修改构造函数，支持依赖注入
- [ ] 统一数据查询接口
- [ ] 优化批量查询性能

### 步骤4: 集成测试与验证
- [ ] 单元测试覆盖
- [ ] 集成测试验证
- [ ] 性能基准测试

## 风险控制

### 向后兼容性
- 保持现有API不变
- 默认使用传统实现
- 提供渐进式迁移路径

### 回滚方案
- 配置开关快速回滚
- 保留原有CatalogService
- 独立部署验证

### 测试策略
- 并行测试新旧实现
- A/B测试验证功能一致性
- 性能对比分析

## 预期收益

1. **架构统一**: 消除服务间的直接依赖
2. **可维护性**: 接口驱动的松耦合设计
3. **可扩展性**: 支持新数据源和服务实现
4. **性能优化**: 统一缓存和批量查询
5. **测试友好**: 易于mock和单元测试
