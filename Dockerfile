# 使用官方Python镜像作为基础，选择更轻量级的alpine版本
FROM python:3.11-alpine

# 设置工作目录
WORKDIR /app

# 安装系统依赖
RUN apk update && apk add --no-cache \
    gcc \
    g++ \
    musl-dev \
    linux-headers \
    libressl-dev \
    libffi-dev \
    && rm -rf /var/cache/apk/*

# 复制requirements.txt并安装Python依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制项目代码
COPY . .

# 设置环境变量
ENV PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai \
    LOG_LEVEL=INFO

# 创建日志目录
RUN mkdir -p /app/logs

# 添加健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD python -c "import requests; response = requests.get('http://localhost:8000/health', timeout=5); exit(0 if response.status_code == 200 else 1)" || exit 1

# 暴露Streamlit默认端口
EXPOSE 8501

# 运行应用
CMD ["python", "app.py", "--web"]