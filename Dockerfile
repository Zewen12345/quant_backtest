# 量化回测系统生产镜像（Python 3.10 + Django 3.2）
# 本地开发不受影响；仅 docker build 时使用本文件。
FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai \
    PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/ \
    PIP_DEFAULT_TIMEOUT=120

WORKDIR /app

# 先拷贝依赖清单单独安装：代码改动时不必重装依赖（利用 Docker 层缓存）
COPY requirements.txt .
# TA-Lib==0.4.24 在 PyPI 上只有 tar.gz 源码包（无 wheel），
# Debian trixie (python:3.10-slim) apt 源已移除 ta-lib C 库包，
# bullseye-slim 被 Docker Hub 镜像加速器拒（EOL），
# 服务器访问 GitHub/SourceForge 极慢无法源码编译。
# ====> 解决方案：剔除 TA-Lib，用项目内置 pandas 指标实现（功能完全一致，只是略慢） <====
RUN grep -v '^TA-Lib' requirements.txt > requirements.docker.txt \
    && pip install --no-cache-dir -r requirements.docker.txt \
    # akshare 不在 requirements.txt 但 market_monitor 拉实时行情必需
    # 锁 1.16.72：1.16.73+ 要求 pandas>=2，而本项目锁 pandas 1.5.3，不锁会装坏环境
    && pip install --no-cache-dir akshare==1.16.72 \
    && rm requirements.docker.txt

# 再拷贝项目代码
COPY . .

RUN chmod +x /app/deploy/entrypoint.sh

EXPOSE 8000

# 容器启动流程见 deploy/entrypoint.sh：等数据库 → migrate → collectstatic → 启动服务
ENTRYPOINT ["/app/deploy/entrypoint.sh"]
# Web 服务默认用 gunicorn；celery 服务在 compose 里覆盖 CMD
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "120"]
