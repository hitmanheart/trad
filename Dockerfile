# 使用官方Python镜像作为基础，选择兼容性更好的slim版本
FROM python:3.11-slim

# 设置工作目录
WORKDIR /app

# 更新apt包列表并安装编译TA-Lib所需的依赖
# gcc/g++ for c/c++ compiler, wget for downloading ta-lib, build-essential for basic build tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    g++ \
    wget \
    build-essential \
    curl \
    git \
    unzip \
    && rm -rf /var/lib/apt/lists/*

# 下载并安装TA-Lib
RUN wget http://prdownloads.sourceforge.net/ta-lib/ta-lib-0.4.0-src.tar.gz && \
    tar -xzf ta-lib-0.4.0-src.tar.gz && \
    cd ta-lib/ && \
    ./configure --prefix=/usr && \
    make && \
    make install && \
    cd .. && \
    rm -r ta-lib ta-lib-0.4.0-src.tar.gz

# 复制requirements.txt并安装Python依赖
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple && \
    pip install --no-cache-dir -r requirements-dev.txt -i https://pypi.tuna.tsinghua.edu.cn/simple && \
    pip install TA-Lib -i https://pypi.tuna.tsinghua.edu.cn/simple

# Copy pre-downloaded NLTK data
RUN mkdir -p /usr/local/share/nltk_data/sentiment
COPY vader_lexicon.zip /usr/local/share/nltk_data/sentiment/


# 复制项目代码
COPY . .

# 设置环境变量
ENV PATH=/usr/local/bin:$PATH:/root/.local/bin \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai \
    LOG_LEVEL=INFO

# 创建日志目录
RUN mkdir -p /app/logs

# 添加健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl --fail http://localhost:8501/_stcore/health || exit 1

# 暴露Streamlit默认端口
EXPOSE 8501

# 运行应用
CMD ["python", "app.py", "--web"]
