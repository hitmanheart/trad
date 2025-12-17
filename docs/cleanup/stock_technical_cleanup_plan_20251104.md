# Stock_Technical 数据类型系统性清理计划

**日期：** 2025-11-04
**决策：** 删除stock_technical数据类型，改用本地计算
**原则：** 系统性全面清理，保持代码整洁

---

## 📋 清理范围检查清单

### 1. 核心下载配置 ✅
- [x] `zservices/data/adapters/generic_tushare_adapter.py` - DT_MAP
- [x] `zservices/data/adapters/generic_tushare_adapter.py` - SYMBOL_BASED

### 2. WEB页面数据类型选择 ⚠️
- [ ] `zui/pages/data_management_page_modules/simplified_download_tab.py` - 数据类型下拉选择
- [ ] 其他UI组件中的数据类型引用

### 3. 元数据配置 ⚠️
- [ ] `trad_data/metadata/metadata_config.py` - DATA_TYPE_CONFIGS
- [ ] `trad_data/metadata/manager_factory.py` - MANAGER_CLASSES
- [ ] `trad_data/metadata/typed_data_meta_managers.py` - 引用清理

### 4. 数据缺口检测 ⚠️
- [ ] `zservices/data/core/gap_detector.py` - 数据类型处理

### 5. 测试文件 ⚠️
- [ ] `tests/contracts/test_storage_paths*.py`
- [ ] 其他测试文件中的引用

### 6. DataType枚举 ⚠️
- [ ] `share/types/business/data_types.py` - 标注DEPRECATED

### 7. 下载处理器 ⚠️
- [ ] `zservices/data/extensions/tushare_download_handler.py`
- [ ] `zservices/data/download_coordinator.py`

### 8. 文档 ⚠️
- [ ] README.md
- [ ] docs/data_types_interface_matrix.md
- [ ] 其他相关文档

### 9. 已下载的数据文件 ⚠️
- [ ] `trad_data/unified/raw/stock/technical/*.csv`
- [ ] `trad_data/unified/metadata/stock_technical.meta.json`

---

## 🎯 清理策略

### 核心原则
1. **保守删除**：DataType枚举保留但标注DEPRECATED（向后兼容）
2. **积极清理**：配置、UI、测试中的引用全部移除
3. **文档更新**：提供迁移指南
4. **数据备份**：清理文件前先备份

---

## 执行计划

按优先级分阶段执行...
