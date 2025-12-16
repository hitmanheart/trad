# Docker Watch模式说明

## 为什么代码没有自动更新？

**Docker Compose的watch功能需要特定启动方式才会生效！**

### 当前问题

您使用的是 `docker compose up -d`（后台模式），这**不会启用watch功能**。

配置文件虽然有watch配置（docker-compose.yml第44-62行），但只有用特定命令启动才会激活。

---

## 两种工作模式对比

### 模式1：Watch模式（自动同步）

**启动命令：**
```powershell
docker compose down
docker compose up --watch
```

**特点：**
- ✅ 代码修改自动同步到容器
- ✅ Streamlit自动检测变化并重载
- ✅ 开发效率最高
- ❌ 占用一个终端窗口（不能关闭）
- ❌ 日志会持续输出到终端

**适合场景：**
- 频繁修改代码
- 需要实时看到效果
- 有多个终端窗口

---

### 模式2：后台模式（手动重启）

**启动命令：**
```powershell
docker compose up -d
```

**代码更新方式：**
```powershell
# 每次修改代码后执行
docker compose restart app
```

**特点：**
- ✅ 不占用终端
- ✅ 服务在后台运行
- ❌ 代码修改后需要手动重启
- ❌ 重启需要10-15秒

**适合场景：**
- 代码修改不频繁
- 需要在同一终端做其他操作
- 不想看到日志输出

---

## 推荐工作流程

### 开发阶段（频繁修改）

**使用Watch模式：**

1. 打开PowerShell终端
2. 运行：
   ```powershell
   cd g:\gp\trad
   docker compose down
   docker compose up --watch
   ```
3. 保持终端打开
4. 在IDE中修改代码
5. 保存后自动生效（5-10秒）
6. 按`Ctrl+C`停止服务

### 调试阶段（偶尔修改）

**使用后台模式：**

1. 启动服务：
   ```powershell
   docker compose up -d
   ```
2. 修改代码
3. 重启应用：
   ```powershell
   docker compose restart app
   ```
4. 等待10秒后测试

---

## 快速启动脚本

已创建的脚本：

### `start_dev.ps1` / `start_dev.sh`
- 自动启动watch模式
- 包含错误检查
- 显示访问地址

**使用方式：**
```powershell
.\start_dev.ps1
```

---

## 当前建议

**暂时使用后台模式（方案2）**，因为：
1. 不影响您的终端使用
2. 代码修改不是很频繁
3. 重启10秒可以接受

**等您需要频繁修改代码时，再切换到watch模式（方案1）**。

---

**最后更新：** 2025-10-15 11:10
