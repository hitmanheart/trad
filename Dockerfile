# Stage 1: Builder
FROM python:3.11.9-slim-bookworm AS builder

WORKDIR /app

ARG PIP_PRIMARY_URL=https://pypi.org/simple
ARG PIP_MIRROR_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ENV PIP_DISABLE_PIP_VERSION_CHECK=1

# Change apt source to Tsinghua mirror
RUN sed -i 's/deb.debian.org/mirrors.tuna.tsinghua.edu.cn/g' /etc/apt/sources.list.d/debian.sources

# Install tools for Python packages that ship source distributions
RUN apt-get update && apt-get install -y --no-install-recommends \
    wget \
    build-essential \
    gcc \
    g++ \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements files
COPY requirements.txt requirements-dev.txt ./

# Resolve the already combined base and development inputs together.
COPY constraints-reference.txt /tmp/constraints-reference.txt
RUN pip install --no-cache-dir --only-binary=TA-Lib -c /tmp/constraints-reference.txt -r requirements-dev.txt -i $PIP_MIRROR_URL || \
    (echo "Mirror installation failed, trying primary" && pip install --no-cache-dir --only-binary=TA-Lib -c /tmp/constraints-reference.txt -r requirements-dev.txt -i $PIP_PRIMARY_URL)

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

# Replace the base package directory so obsolete files and metadata cannot
# survive an upgrade performed in the builder.
RUN python -c 'import shutil, sysconfig; shutil.rmtree(sysconfig.get_path("purelib"))'
COPY --from=builder /usr/local /usr/local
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
