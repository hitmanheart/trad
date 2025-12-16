# Docker环境验证快速指南

## 🚀 启动服务

```bash
# 启动所有服务
docker-compose up -d

# 查看服务状态
docker-compose ps

# 查看应用日志
docker-compose logs -f app
```

## ✅ 验证导入修复

### 方法1: 运行验证脚本 (推荐)

```bash
# 在Docker容器中运行验证脚本
docker-compose exec app bash verify_imports_in_docker.sh
```

### 方法2: 手动验证

```bash
# 进入容器
docker-compose exec app bash

# 在容器内运行以下命令

# 1. 运行Python验证脚本
python scripts/verify_import_fixes.py

# 2. 测试核心导入
python -c "
from share.types import DataType, OperationType, ValidationSeverity
from share.types.service_types import ServiceRegistration
from zinfra.base.unified_base_manager import BaseManager
print('✓ 所有核心模块导入成功')
"

# 3. 检查错误导入残留
grep -rn "from share\.types\.data_types import" --include="*.py" . | wc -l
# 应该输出: 0

# 4. 测试dashboard导入
python -c "import dashboard; print('✓ dashboard.py 导入成功')"
```

### 方法3: 直接启动应用

```bash
# 应用会自动启动dashboard.py
# 如果启动成功,说明导入修复生效

# 检查应用健康状态
curl http://localhost:8501/_stcore/health

# 访问应用
# 浏览器打开: http://localhost:8501
```

## 📊 验证检查点

应该验证以下几点:

- [ ] ✅ 服务正常启动 (无ModuleNotFoundError)
- [ ] ✅ dashboard.py 可以导入
- [ ] ✅ 核心模块导入正常
- [ ] ✅ 无错误导入路径残留
- [ ] ✅ StreamLit应用可访问

## 🐛 如果遇到问题

### 问题: 服务无法启动

```bash
# 查看详细日志
docker-compose logs app

# 重建容器
docker-compose down
docker-compose build --no-cache
docker-compose up -d
```

### 问题: 仍有导入错误

```bash
# 进入容器检查
docker-compose exec app bash

# 查看Python路径
python -c "import sys; print('\n'.join(sys.path))"

# 查看具体错误
python -c "import dashboard" 2>&1 | head -20
```

### 问题: 需要调试

```bash
# 以交互模式启动Python
docker-compose exec app python

# 在Python中逐步测试导入
>>> from share.types import DataType
>>> print(DataType.STOCK)
>>> from zinfra.base.unified_base_manager import BaseManager
>>> print(BaseManager)
```

## 📝 成功标志

验证成功应该看到:

```
==========================================
验证结果总结
==========================================
通过: 10
失败: 0
==========================================
🎉 所有验证通过!导入修复成功!
```

或者应用正常启动并可访问:

```
You can now view your Streamlit app in your browser.

  Network URL: http://0.0.0.0:8501
  External URL: http://xxx.xxx.xxx.xxx:8501
```

## 🔄 重启服务

```bash
# 重启单个服务
docker-compose restart app

# 重启所有服务
docker-compose restart

# 停止服务
docker-compose down

# 清理并重新启动
docker-compose down -v
docker-compose up -d
```

## 📖 相关文档

- 完整修复报告: `IMPORT_FIXES_REPORT.md`
- 验证脚本: `scripts/verify_import_fixes.py`
- Docker验证脚本: `verify_imports_in_docker.sh`
