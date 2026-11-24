#!/bin/bash
# 兼容入口。复用 app 的 Compose 健康检查端点。
exec docker compose exec -T app curl -fsS --max-time 10 http://localhost:8501/_stcore/health
