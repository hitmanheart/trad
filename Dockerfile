# Stage 1: Builder
FROM python:3.11.9-slim-bookworm AS builder

WORKDIR /app

ARG PIP_PRIMARY_URL=https://pypi.org/simple
ARG PIP_MIRROR_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ENV PIP_DISABLE_PIP_VERSION_CHECK=1

# Change apt source to Tsinghua mirror
RUN sed -i 's/deb.debian.org/mirrors.tuna.tsinghua.edu.cn/g' /etc/apt/sources.list.d/debian.sources

# Install build dependencies for TA-Lib
RUN apt-get update && apt-get install -y --no-install-recommends \
    wget \
    build-essential \
    gcc \
    g++ \
    && rm -rf /var/lib/apt/lists/*

# Download and install TA-Lib from a reliable source
RUN wget -O ta-lib-0.4.0-src.tar.gz https://prdownloads.sourceforge.net/ta-lib/ta-lib-0.4.0-src.tar.gz
RUN tar -xzf ta-lib-0.4.0-src.tar.gz && \
    cd ta-lib/ && \
    ./configure --prefix=/usr && \
    make && \
    make install && \
    cd .. && \
    rm -r ta-lib ta-lib-0.4.0-src.tar.gz

# Copy requirements files
COPY requirements.txt requirements-dev.txt ./

# Install Python dependencies
# First, install numpy as a base dependency
RUN pip install --no-cache-dir "numpy>=1.21.0" -i ${PIP_MIRROR_URL} || \
    (echo "Failed to install numpy from mirror, trying primary..." && pip install --no-cache-dir "numpy>=1.21.0" -i ${PIP_PRIMARY_URL})

# Then, install other dependencies from requirements.txt
RUN pip install --no-cache-dir -r requirements.txt -i ${PIP_MIRROR_URL} || \
    (echo "Failed to install from mirror, trying primary..." && pip install --no-cache-dir -r requirements.txt -i ${PIP_PRIMARY_URL})

# Install dev dependencies
RUN pip install --no-cache-dir -r requirements-dev.txt -i ${PIP_MIRROR_URL} || \
    (echo "Failed to install dev deps from mirror, trying primary..." && pip install --no-cache-dir -r requirements-dev.txt -i ${PIP_PRIMARY_URL})

# Install TA-Lib python wrapper
RUN pip install --no-cache-dir TA-Lib -i ${PIP_MIRROR_URL} || \
    (echo "Failed to install TA-Lib wrapper from mirror, trying primary..." && pip install --no-cache-dir TA-Lib -i ${PIP_PRIMARY_URL})

# Apply the source-verified local SDK HTTP fix after all dependency installers.
COPY tools/apply_tushare_http_status_patch.py /tmp/apply_tushare_http_status_patch.py
RUN python /tmp/apply_tushare_http_status_patch.py


# Stage 2: Final image
FROM python:3.11.9-slim-bookworm

WORKDIR /app

# Change apt source to Tsinghua mirror
RUN sed -i 's/deb.debian.org/mirrors.tuna.tsinghua.edu.cn/g' /etc/apt/sources.list.d/debian.sources

# Install runtime dependencies that are not python packages
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    git \
    unzip \
    libgomp1 \
    locales \
    && rm -rf /var/lib/apt/lists/*

# Set up UTF-8 locale
RUN sed -i '/zh_CN.UTF-8/s/^# //g' /etc/locale.gen && \
    sed -i '/en_US.UTF-8/s/^# //g' /etc/locale.gen && \
    locale-gen zh_CN.UTF-8 en_US.UTF-8 && \
    update-locale LANG=zh_CN.UTF-8 LC_ALL=zh_CN.UTF-8

# Copy installed python packages from builder stage
COPY --from=builder /usr/local /usr/local
# Copy TA-Lib library and headers from builder stage
COPY --from=builder /usr/lib/libta_lib* /usr/lib/
RUN mkdir -p /usr/include/ta-lib/
COPY --from=builder /usr/include/ta-lib/* /usr/include/ta-lib/

# Download required NLTK data (vader_lexicon) at build time
RUN mkdir -p /usr/local/share/nltk_data && \
    python -c "import nltk; nltk.download('vader_lexicon', download_dir='/usr/local/share/nltk_data')"

# Copy project code into an image-owned release directory. The formal
# scheduler mounts runtime state separately and never imports from that mount.
COPY . /opt/trad_release

# Exclude root-level numeric scratch files that have no runtime consumers.
# Keep them in the workspace for user review without carrying them into images.
RUN rm -f /opt/trad_release/0.0001 /opt/trad_release/0.01

RUN mkdir -p /app

# Set environment variables
ENV PATH=/usr/local/bin:/usr/local/sbin:$PATH \
    PYTHONPATH=/opt/trad_release:/app \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    LANG=zh_CN.UTF-8 \
    LC_ALL=zh_CN.UTF-8 \
    TZ=Asia/Shanghai \
    LOG_LEVEL=INFO \
    LD_LIBRARY_PATH=/usr/lib

# Create logs directory
RUN mkdir -p /app/logs

# Add healthcheck
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl --fail http://localhost:8501/_stcore/health || exit 1

# Expose port
EXPOSE 8501

# Run application
CMD ["python", "/opt/trad_release/app.py", "--web"]
