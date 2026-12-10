# Dockerfile — 前后端一体化镜像
# 构建：docker build -t btc-onchain .
# 运行：docker run -p 8000:8000 -v $(pwd)/data:/app/data btc-onchain

# ---- 阶段 1：构建前端 ----
FROM node:20-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 阶段 2：运行时 ----
FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    BTC_DB_PATH=/app/data/btc_indicators.db \
    BTC_FRONTEND_DIST=/app/frontend/dist

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

RUN mkdir -p /app/data
VOLUME ["/app/data"]
EXPOSE 8000

# 默认只启动 API。数据初始化与每日更新由 docker-compose 的 init / updater 服务负责，
# 避免多个容器同时对同一个 SQLite 执行 ETL 造成锁冲突。
# 单独 docker run 时如需自动初始化：docker run -p 8000:8000 btc-onchain sh -c "python backend/etl.py && python backend/main.py"
CMD ["python", "backend/main.py"]
