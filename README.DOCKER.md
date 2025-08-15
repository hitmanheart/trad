# 使用Docker运行智能股票交易决策系统

## 前提条件
- 已安装Docker和Docker Compose
- 已获取Tushare API Token

## 环境配置
1. 复制.env.example文件并重命名为.env
   ```bash
   cp .env.example .env
   ```

2. 编辑.env文件，填写必要的配置信息
   ```bash
   # 打开.env文件进行编辑
   nano .env
   ```
   至少需要填写以下信息：
   - `TUSHARE_TOKEN`: 您的Tushare API Token

## 构建Docker镜像
在项目根目录下执行以下命令构建Docker镜像：
```bash
docker-compose build
```

## 运行容器
使用以下命令启动所有服务（应用、MongoDB、Redis）：
```bash
docker-compose up -d
```

## 访问应用
应用启动后，可以通过以下地址访问：
```
http://localhost:8501
```

## 查看日志
- 查看应用日志：
  ```bash
  docker-compose logs -f app
  ```
- 查看MongoDB日志：
  ```bash
  docker-compose logs -f mongo
  ```
- 查看Redis日志：
  ```bash
  docker-compose logs -f redis
  ```

## 停止容器
使用以下命令停止所有服务：
```bash
docker-compose down
```

## 数据持久化
- MongoDB数据存储在`mongo_data`数据卷中
- Redis数据存储在`redis_data`数据卷中
- 训练模型和结果存储在`model_data`数据卷中
这些数据卷确保即使容器被删除，数据也不会丢失。

## 在其他计算机上运行
1. 将项目代码复制到目标计算机
2. 安装Docker和Docker Compose
3. 按照上述步骤配置环境、构建镜像并运行容器

注意：无需修改文件路径，Docker会自动处理容器内的路径映射。