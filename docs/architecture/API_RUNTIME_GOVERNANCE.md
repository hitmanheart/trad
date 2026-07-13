# 文件路径：docs/architecture/API_RUNTIME_GOVERNANCE.md
# 文件名：API_RUNTIME_GOVERNANCE.md
# 文件职责：定义本机只读 Evolution API 的访问、健康与后端故障语义，避免将联调接口误作交易控制面。

# API 运行治理

## 1. 边界

- `zapi` 当前是本机联调用的 Evolution 结果只读 API，不是交易指令、订单、仓位或 scheduler 的正式入口。
- 当前不新增 POST、PUT、PATCH 或 DELETE 接口；不得通过该 API 改写交易计划、账本、模型 registry/current/serving 或订单状态。
- 本机访问边界：API、MongoDB 和 Redis 的宿主端口只绑定 `127.0.0.1`；容器消费者继续使用 `api:8000`、`mongo:27017`、`redis:6379`，不得改为宿主机端口。
- 若未来需要远程访问，必须先单独设计反向代理、认证、TLS、限流与允许来源；不得直接将 compose 端口重新暴露到全部网卡。
- 端口绑定变更需要重建 API、MongoDB、Redis 容器，但不得删除命名卷；执行前须确认无运行中的训练或重 I/O 任务。

## 2. 健康契约

- `GET /health` 是 liveness：只表示 FastAPI 进程可响应，必须保持 HTTP 200，不能因 Mongo 或 Redis 短暂不可用触发容器重启。
- `GET /readyz` 是 Evolution API readiness：只检查其直接依赖 MongoDB 的 `ping`；成功返回 HTTP 200，Mongo 不可用返回 HTTP 503。
- Redis 不是当前 Evolution API 的直接依赖，不得被纳入 `/readyz`；Redis 消费者须各自声明 readiness。

## 3. 查询故障语义

- Mongo 可用但查询结果为空：Evolution 查询接口返回 HTTP 404，表示目标记录不存在。
- Mongo 连接、选择服务器或 I/O 失败：Evolution 查询接口和 `/readyz` 返回 HTTP 503，表示后端暂不可用；不得伪装成空列表或 404。
- 数据结构异常继续交由现有全局异常处理器记录并返回 HTTP 500，不静默降级为“无数据”。

## 4. 最小验证

- Docker/app：`pytest -q tests/api/test_endpoints.py`
- Docker/app：`ruff check zapi/main.py zapi/endpoints/evolution.py zapi/adapters/mongo_persistence.py tests/api/test_endpoints.py`
- Docker/app：`mypy zapi/main.py zapi/endpoints/evolution.py zapi/adapters/mongo_persistence.py`
