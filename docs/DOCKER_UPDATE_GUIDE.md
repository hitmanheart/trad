# Docker 环境代码更新指南

## 📋 目录
- [问题背景](#问题背景)
- [Docker Watch 方案评估](#docker-watch-方案评估)
- [代码更新场景分类](#代码更新场景分类)
- [操作指南](#操作指南)
- [最佳实践](#最佳实践)

---

## 问题背景

### 当前架构
- **宿主机代码**：`G:\gp\trad\`
- **容器挂载**：`- .:/app` （docker-compose.yml）
- **代码同步**：卷挂载实现实时同步
- **缓存问题**：Python `__pycache__` 导致代码未生效

### 常见问题
1. ❌ 修改代码后，容器内运行的仍是旧代码
2. ❌ 重启 Streamlit 进程无效（模块已缓存）
3. ❌ 必须完全重启容器才能生效

---

## Docker Watch 方案评估

### 什么是 Docker Watch？

Docker Compose v2.22+ 引入的 `watch` 功能，可以监控文件变化并自动同步或重启服务。

### 当前配置（docker-compose.yml）

```yaml
services:
  app:
    develop:
      watch:
        - action: sync          # 文件同步
          path: ./
          target: /app
          ignore:
            - __pycache__/
            - .git/
        - action: rebuild       # 触发重建
          path: requirements.txt
        - action: rebuild
          path: requirements-dev.txt
        - action: rebuild
          path: Dockerfile
```

### 方案评估

#### ✅ 优点
1. **自动同步**：代码修改后自动同步到容器
2. **智能重启**：依赖变化时自动重建镜像
3. **开发友好**：无需手动重启容器
4. **缓存清理**：重启时自动清理 Python 缓存

#### ❌ 缺点
1. **仅限开发环境**：生产环境不应使用
2. **资源消耗**：持续监控文件变化
3. **重启频繁**：大量代码修改时频繁重启
4. **依赖 Docker Compose v2.22+**：需要较新版本

#### 💡 适用场景
- ✅ **本地开发**：频繁修改代码和调试
- ✅ **快速迭代**：需要立即看到代码效果
- ❌ **生产环境**：不建议使用
- ❌ **CI/CD**：使用标准构建流程

---

## 代码更新场景分类

### 场景 1：Python 代码修改（需要重启容器）

**涉及文件**：
- ✅ 所有 `.py` 文件
- ✅ `trad_data/`, `zservices/`, `zcore/`, `zinfra/`, `zui/` 等目录

**原因**：
- Python 模块缓存（`__pycache__`）
- Streamlit 进程缓存已导入的模块

**操作方式**：

#### 方式 1：完全重启（推荐）
```bash
docker compose down
docker compose up -d
```

#### 方式 2：仅重启应用容器
```bash
docker compose restart app
```

#### 方式 3：使用 Watch 模式（开发环境）
```bash
# 启动时开启 watch
docker compose watch

# 或在后台运行
docker compose up -d --watch
```

---

### 场景 2：配置文件修改（视情况重启）

**涉及文件**：
- `config/*.py`
- `*.yaml`, `*.json`, `*.toml`
- `.env`

**操作方式**：

#### 静态配置（需要重启）
```bash
# 环境变量、数据库连接等
docker compose restart app
```

#### 动态配置（无需重启）
```bash
# Streamlit 自动重载的配置
# 刷新浏览器即可
```

---

### 场景 3：数据文件修改（无需重启）

**涉及文件**：
- `trad_data/unified/raw/*.csv`
- `cache/*.json`
- `logs/*.log`

**操作方式**：
- ✅ **无需任何操作**
- ✅ 卷挂载自动同步
- ✅ 应用实时读取最新数据

---

### 场景 4：依赖包修改（需要重建镜像）

**涉及文件**：
- `requirements.txt`
- `requirements-dev.txt`
- `Dockerfile`

**操作方式**：

#### 完全重建
```bash
docker compose down
docker compose build --no-cache
docker compose up -d
```

#### 仅重建应用镜像
```bash
docker compose build app --no-cache
docker compose up -d
```

---

### 场景 5：前端资源修改（无需重启）

**涉及文件**：
- `*.html`, `*.css`, `*.js`
- `static/*`

**操作方式**：
- ✅ **刷新浏览器**
- ✅ Streamlit 自动检测变化

---

## 操作指南

### 1. 启用 Docker Watch（开发环境）

#### 方法 A：手动启用
```bash
# 停止现有容器
docker compose down

# 启动 watch 模式（前台运行，显示日志）
docker compose watch
```

#### 方法 B：后台运行
```bash
# 停止现有容器
docker compose down

# 后台启动 watch 模式
docker compose up -d --watch
```

#### 方法 C：修改启动脚本（推荐）

**创建开发启动脚本** `tools/dev/dev_start.sh`：
```bash
#!/bin/bash
# 开发环境启动脚本

echo "🚀 启动开发环境..."

# 停止现有容器
docker compose down

# 清理 Python 缓存
find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null
find . -type f -name "*.pyc" -delete 2>/dev/null

# 启动 watch 模式
docker compose up -d --watch

echo "✅ 开发环境已启动（watch 模式）"
echo "📊 访问 http://localhost:8501"
echo "📝 日志查看：docker compose logs -f app"
```

**创建生产启动脚本** `tools/dev/prod_start.sh`：
```bash
#!/bin/bash
# 生产环境启动脚本

echo "🚀 启动生产环境..."

# 停止现有容器
docker compose down

# 启动容器（无 watch）
docker compose up -d

echo "✅ 生产环境已启动"
echo "📊 访问 http://localhost:8501"
```

---

### 2. 代码修改后的标准流程

#### 场景 A：开启了 Watch 模式
```bash
# 1. 修改代码
# 2. Watch 自动检测变化并重启
# 3. 等待 15-30 秒
# 4. 刷新浏览器
```

#### 场景 B：未开启 Watch 模式
```bash
# 1. 修改代码
# 2. 手动重启容器
docker compose restart app

# 3. 等待容器启动（15-30秒）
docker ps

# 4. 刷新浏览器
```

---

### 3. 快速命令参考

#### 查看容器状态
```bash
docker ps
docker compose ps
```

#### 查看日志
```bash
# 查看所有日志
docker compose logs

# 实时查看应用日志
docker compose logs -f app

# 查看最近 100 行
docker logs trad-app-1 --tail 100
```

#### 清理缓存
```bash
# 宿主机清理
find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null

# 容器内清理
docker exec trad-app-1 bash -c "find /app -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null"
```

#### 完全重启
```bash
# 停止并删除容器
docker compose down

# 重新创建并启动
docker compose up -d
```

#### 重建镜像
```bash
# 重建所有镜像
docker compose build --no-cache

# 仅重建应用镜像
docker compose build app --no-cache
```

---

## 最佳实践

### 开发环境推荐配置

#### 1. 使用 Watch 模式
```bash
# 每天开发开始时
./tools/dev/dev_start.sh

# 或手动执行
docker compose up -d --watch
```

#### 2. 定期清理缓存
```bash
# 每周清理一次
find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null
docker compose restart app
```

#### 3. 重大修改后完全重启
```bash
# 修改了多个模块或依赖后
docker compose down
docker compose up -d --watch
```

---

### 生产环境推荐配置

#### 1. 禁用 Watch 模式
```bash
# 使用标准启动方式
docker compose up -d
```

#### 2. 使用固定版本镜像
```yaml
services:
  app:
    image: trad-app:v1.0.0  # 使用版本号
```

#### 3. 代码更新流程
```bash
# 1. 拉取最新代码
git pull

# 2. 重建镜像
docker compose build --no-cache

# 3. 滚动更新
docker compose up -d --no-deps --build app
```

---

## 问题排查

### Q1: 修改代码后没有生效？

**检查清单**：
1. ✅ 确认文件已保存
2. ✅ 检查卷挂载是否正常
   ```bash
   docker exec trad-app-1 cat /app/trad_data/sources/local/local_loader.py | head -50
   ```
3. ✅ 清理 Python 缓存
   ```bash
   docker exec trad-app-1 find /app -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null
   ```
4. ✅ 完全重启容器
   ```bash
   docker compose down && docker compose up -d
   ```

---

### Q2: Watch 模式不工作？

**检查 Docker Compose 版本**：
```bash
docker compose version
# 需要 >= v2.22.0
```

**检查 Watch 配置**：
```bash
docker compose config | grep -A 10 "watch"
```

---

### Q3: 容器启动失败？

**查看错误日志**：
```bash
docker compose logs app
```

**检查依赖服务**：
```bash
docker compose ps
# 确保 mongo 和 redis 都是 healthy 状态
```

---

## 总结

### 是否开启 Docker Watch？

| 环境 | 是否开启 | 理由 |
|------|---------|------|
| **本地开发** | ✅ **推荐** | 提高开发效率，自动重启 |
| **CI/CD** | ❌ 不推荐 | 使用标准构建流程 |
| **测试环境** | ⚠️ 可选 | 根据需要决定 |
| **生产环境** | ❌ **禁止** | 稳定性和安全性优先 |

### 设置 Docker 启动时自动开启 Watch

**修改 systemd 服务**（Linux）：
```bash
sudo nano /etc/systemd/system/trad-app.service
```

```ini
[Unit]
Description=Trad Trading System
Requires=docker.service
After=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=/path/to/trad
ExecStart=/usr/bin/docker compose up -d --watch
ExecStop=/usr/bin/docker compose down
TimeoutStartSec=0

[Install]
WantedBy=multi-user.target
```

**Windows 任务计划程序**：
```powershell
# 创建开机启动任务
$action = New-ScheduledTaskAction -Execute "docker" -Argument "compose up -d --watch" -WorkingDirectory "G:\gp\trad"
$trigger = New-ScheduledTaskTrigger -AtStartup
Register-ScheduledTask -TaskName "TradApp" -Action $action -Trigger $trigger -RunLevel Highest
```

---

## 快速参考卡

```bash
# 开发环境日常操作
docker compose up -d --watch              # 启动 watch 模式
docker compose logs -f app                # 查看日志
docker compose restart app                # 重启应用

# 代码修改后
# Watch 开启: 自动重启，无需操作
# Watch 关闭: docker compose restart app

# 依赖修改后
docker compose build --no-cache           # 重建镜像
docker compose up -d                      # 重启容器

# 问题排查
docker compose ps                         # 查看状态
docker exec trad-app-1 <command>         # 容器内执行命令
docker compose down && up -d             # 完全重启
```

---

**文档版本**: v1.0
**最后更新**: 2025-10-20
**维护者**: Claude + 用户
