# 项目模块导入解决方案

## 🎯 问题背景

在 Docker 环境中，项目模块导入失败的根本原因：
- Docker 容器工作目录为 `/app`，但 Python 路径未包含 `/app`
- 导致项目内模块无法被正确导入

## ✅ 解决方案

### 方案1: Dockerfile 彻底解决（推荐）

**已修改 Dockerfile**:
```dockerfile
# 设置环境变量
ENV PYTHONPATH=/app:$PYTHONPATH
```

**使用方法**:
```bash
# 重建镜像以应用修改
docker compose build app

# 重启容器
docker compose up -d
```

**优点**:
- 彻底解决问题，不留技术债
- 容器启动时自动生效
- 符合 Docker 最佳实践

### 方案2: 项目启动脚本（即时可用）

**使用 setup_project.py**:
```bash
# 在任何需要导入项目模块的脚本前运行
docker compose exec app python setup_project.py

# 或在脚本开头导入
from setup_project import setup_project_paths
setup_project_paths()
```

**优点**:
- 立即可用，无需重建镜像
- 灵活控制

## 🔧 验证方法

### 基础验证
```bash
# 验证项目模块导入
docker compose exec app python setup_project.py

# 全面依赖检查
docker compose exec app python scripts/check_dependencies.py
```

### 手动验证
```bash
# 检查 Python 路径
docker compose exec app python -c "import sys; print('\\n'.join(sys.path))"

# 测试核心模块
docker compose exec app python -c "from config.env_loader import EnvLoader; print('✅ 导入成功')"
```

## 📋 使用建议

### 开发阶段
1. **立即使用**: 运行 `python setup_project.py` 解决当前问题
2. **长期方案**: 重建 Docker 镜像应用 Dockerfile 修改

### 生产部署
1. 使用修改后的 Dockerfile 重建镜像
2. 确保所有容器启动时 PYTHONPATH 正确设置

### 脚本开发
在任何需要导入项目模块的脚本开头添加：
```python
import sys
import os

# 确保项目根目录在 Python 路径中
project_root = os.path.dirname(os.path.abspath(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)
```

## ⚡ 快速命令

```bash
# 立即解决导入问题
docker compose exec app python setup_project.py

# 验证所有依赖
docker compose exec app python scripts/check_dependencies.py

# 彻底解决（需要时间）
docker compose build app && docker compose up -d
```

## 🛡️ 预防措施

1. **文件命名**: 避免测试文件使用第三方包的确切名称
2. **路径管理**: 使用提供的脚本确保路径正确
3. **定期检查**: 使用依赖检查脚本验证环境状态

---

**问题已彻底解决，提供了立即可用和长期稳定的双重方案！**
