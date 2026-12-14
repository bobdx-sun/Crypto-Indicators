# 项目长期记忆 — crypto_indicator_website

## 项目概览
双资产（BTC / ETH）链上指标看板。FastAPI（API + 同源托管前端静态产物）+ React 18 / Vite / ECharts，
数据落两个 SQLite（`data/{asset}_indicators.db`），数据源 Coin Metrics 社区版（匿名，无需 key）。
每个资产独立库文件（不在表里加 asset 列），42 个派生指标。

## 部署架构（2026-12-14 决定）
整站部署到 **Render**：一个 Web Service（Docker 运行时，用仓库现有 `Dockerfile`）+ 持久磁盘。
**放弃「前端 Vercel + 后端另处」** —— `frontend/src/api.js` 用相对路径 `/api`，依赖 FastAPI 同源托管，
Vercel 静态部署下 `/api/*` 全部 404。完整步骤见 README「部署到 Render（整站）」。

待实现（截至 2026-12-14 尚未动手）：
1. `docker-entrypoint.sh` —— 首次启动若库不存在先跑全量 ETL（Render 磁盘在 build / pre-deploy 阶段不可用）
2. `Dockerfile` —— COPY entrypoint 并设为 CMD
3. `backend/main.py` —— 每日 ETL 后台线程，`DAILY_ETL=1` 开启
4. CI —— 删掉 Vercel 部署步骤与 3 个 secret；ETL 改由线上跑，CI 只保留构建冒烟

## CI（.github/workflows/daily_update.yml）
- 定时每天北京时间 08:00 + workflow_dispatch（mode: auto/full/incr）。
- **secrets 上下文不能出现在 step 的 `if:` 里**（会报 Unrecognized named-value），要提到 job 级 `env` 再用 `env.X` 判断。
- run 默认是 `bash -e` 无 pipefail，`python ... | tee log` 会吞掉失败，ETL 步骤必须 `set -o pipefail`。
- action 已全部升到 node24 版本（checkout v7 / setup-python v7 / cache v6 / upload-artifact v7 / setup-node v7 / action-send-mail v24）。

## 已知数据坑
增量 ETL 从 `MAX(date)` 起算，**不会回补历史缺口**：源端某天只发了部分指标，那天会长期残缺，
需要手工按日期区间重新 fetch + `--recalc-only` 重算。

## 周期叠加统计口径
不做「预测成功概率」——只有 4 个周期、3 个历史配对。已实现的是证伪面板与日线价格严格检验
（`backend/cycle_stats.py`），结论是相关性不显著，不要把噪声包装成预测能力。
