# 比特币链上指标看板

一个展示 **42 个比特币链上指标** 的网站：每个指标都有历史图表、当前数值、信号状态、历史表现说明与免责声明。
数据全部来自 **Coin Metrics 社区版 API（免费，无需 API Key）**。

> ⚠️ 本项目所有指标均为历史规律总结，**不构成任何投资建议**。加密货币市场具有高度不确定性，过去的表现不代表未来结果。

---

## 功能特性

- **42 个派生指标**，分 6 个层级：价格/时间衍生、供应/市值、实现市值族、矿工族、交易所流、网络活动
- **18 个原子指标**，每日自动增量更新（北京时间 08:00，GitHub Actions）
- **图表能力**：时间轴缩放平移、Y 轴对数/线性切换、多指标叠加（价格 + 实现价格等）、历史信号触发位置自动标注
- **抄底 / 逃顶得分**（各 0–4 分）与条件明细
- **信号可视化**：买入绿色、卖出红色、中性灰色
- **响应式**：桌面双列（左列表右详情），移动端单列折叠
- **性能**：首屏只加载最近 180 天，缩放时异步加载全量；Canvas 渲染

---

## 目录结构

```
crypto_indicator_website/
├── backend/
│   ├── database.py          # 数据库连接与操作封装（SQLite，4 张表）
│   ├── indicators.json      # 42 个指标元数据配置
│   ├── indicators_calc.py   # 派生指标计算 + 信号判定 + 得分规则
│   ├── etl.py               # 数据拉取与计算（ETL 管道）
│   └── main.py              # FastAPI 服务 + 前端静态托管
├── frontend/                # React + Vite + ECharts 前端项目
│   ├── src/
│   │   ├── api.js           # API 封装
│   │   ├── i18n.js          # 国际化扩展点（当前 zh-CN）
│   │   ├── format.js        # 数值格式化
│   │   ├── App.jsx          # 主框架
│   │   └── components/      # Navbar / Chart / IndicatorList / IndicatorDetail / ...
│   ├── index.html
│   ├── vite.config.js
│   └── package.json
├── data/                    # SQLite 数据库（自动生成，不入库）
├── .github/workflows/daily_update.yml   # 每日更新自动化
├── update_data.sh           # 数据更新便捷入口
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── README.md
```

---

## 快速开始

### 1. 安装后端依赖

```bash
pip install -r requirements.txt
```

### 2. 拉取数据（首次全量，约 3–5 分钟）

```bash
python backend/etl.py            # 自动判断：库空则全量，否则增量
python backend/etl.py --check    # 数据完整性检查
```

首次运行会从 Coin Metrics 拉取 18 个原子指标的全部历史（约 6000 天/指标），并计算 42 个派生指标。

### 3. 构建前端

```bash
cd frontend
npm install
npm run build     # 产物输出到 frontend/dist，由 FastAPI 托管
```

### 4. 启动服务

```bash
python backend/main.py
# 打开 http://localhost:8000
# API 文档：http://localhost:8000/docs
```

开发模式（前后端分离，前端热更新）：

```bash
python backend/main.py                # 后端 :8000
cd frontend && npm run dev            # 前端 :5173，/api 自动代理到 8000
```

---

## 一键部署（Docker）

```bash
docker compose up -d --build
# 访问 http://localhost:8000
```

三个容器各司其职：

| 服务 | 作用 |
|---|---|
| `init` | 一次性跑 ETL（首次全量约 1 分钟），跑完即退出 |
| `web` | API + 前端静态托管，`restart: unless-stopped` |
| `updater` | 每 24 小时执行一次增量更新 |

`web` 与 `updater` 都等 `init` 成功退出后才启动，避免多个容器同时写同一个 SQLite。

数据库放在命名卷 `btc-data`（Windows 绑定挂载上 SQLite 的 WAL 锁不稳定，命名卷更可靠）：

```bash
# 备份数据库到宿主机
docker compose cp web:/app/data/btc_indicators.db ./backup.db

# 查看运行状态 / 日志
docker compose ps
docker compose logs -f web

# 停止（保留数据）
docker compose down
```

---

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `BTC_DB_PATH` | `data/btc_indicators.db` | SQLite 数据库路径 |
| `BTC_FRONTEND_DIST` | `frontend/dist` | 前端构建产物目录 |
| `PORT` | `8000` | API 服务端口 |
| `VITE_API_BASE` | `/api` | 前端请求的 API 前缀（构建时注入） |

无需任何 API Key —— Coin Metrics 社区版可匿名访问。

---

## API 一览

| 端点 | 说明 |
|---|---|
| `GET /api/indicators` | 全部指标元数据（支持 `?layer=L3` 过滤） |
| `GET /api/indicators/{id}` | 单个指标元数据 |
| `GET /api/indicators/{id}/data` | 单指标时序，支持 `start_date` / `end_date` / `frequency=daily\|weekly\|monthly` / `limit` |
| `GET /api/summary` | 最新一天全部指标值、信号状态与得分（首页仪表盘） |
| `GET /api/bottom-score` | 抄底得分（0–4） |
| `GET /api/top-score` | 逃顶得分（0–4） |
| `GET /api/overlays/{id}` | 可叠加的对比序列（价格 / 实现价格 / 200周均线 / Delta Cap / 幂律中轨） |
| `GET /api/health` | 健康检查与最近一次 ETL 状态 |
| `GET /api/etl-runs` | ETL 运行日志（行数、耗时、状态） |

**抄底得分规则**：`price < realised_price`、`mvrv_zscore ≤ 0`、`puell_multiple < 0.5`、`netflow_7d_ma < 0`
**逃顶得分规则**：`mvrv > 3.5`、`nvt_signal > 150`、`netflow_7d_ma > 0`、`price_address_divergence > 0.1`

---

## 数据管道

### 首次全量
1. 从 Coin Metrics 拉取 18 个原子指标全量历史（分页，每页最多 10000 行）
2. 写入 `raw_metrics` 表
3. 计算 42 个派生指标，写入 `derived_indicators` 表

### 每日增量
1. 读取 `MAX(date)`，拉取 `[最新日期+1天, 昨天]` 的缺失数据
2. 追加到 `raw_metrics`
3. 重算派生指标（滚动窗口指标依赖长历史，因此整体重写更安全）

### 错误处理
- 网络失败重试 3 次，间隔 10 秒
- 429 限流等待 6 秒后重试（社区版：单 IP 每 6 秒 10 次请求）
- 原子值缺失保留 NULL，派生指标同步为 NULL
- 单个指标计算异常不影响其他指标（返回 null 而非崩溃）

### 命令

```bash
python backend/etl.py --mode auto     # 自动判断
python backend/etl.py --mode full     # 强制全量重拉
python backend/etl.py --mode incr     # 强制增量
python backend/etl.py --recalc-only   # 不拉数据，仅重算派生指标
python backend/etl.py --check         # 数据完整性检查
python backend/database.py info       # 查看各表行数与最新日期
```

---

## 指标一览（42 个）

| 层级 | 指标 |
|---|---|
| **L1 价格/时间衍生**（10） | 200周均线、Mayer Multiple、Pi Cycle Top、幂律支撑线、彩虹带、30日波动率、最大回撤、周线 RSI(14)、一年夏普比、30日价格动量 |
| **L2 供应/市值**（6） | 流通市值、流通供应量、供应通胀率、Stock-to-Flow、S2F 偏离度、平均市值 |
| **L3 实现市值族**（6） | 实现市值、实现价格、MVRV、MVRV Z-Score、NUPL、Delta Cap |
| **L4 矿工族**（6） | 矿工总收入、Puell Multiple、手续费占比、算力、哈希彩带、算力动量 |
| **L5 交易所流**（6） | 净流入(BTC)、净流入(USD)、交易所储备、储备占比、净流入7日均线、流入流出比 |
| **L6 网络活动**（8） | 活跃地址、有余额地址、交易数、转账交易数、NVT、NVT Signal、每笔转账均值、价格-地址背离 |

指标元数据（中文名、英文名、公式、依赖、信号阈值、注意事项、历史表现、图表类型、单位）统一维护在 `backend/indicators.json`。

---

## 部署到自己的 GitHub

```bash
git init
git add .
git commit -m "feat: 比特币链上指标看板 v1.0"
git branch -M main
git remote add origin https://github.com/<你的用户名>/<仓库名>.git
git push -u origin main
```

推送后，`.github/workflows/daily_update.yml` 会在每天北京时间 08:00 自动执行数据更新。
数据库通过 Actions Cache 持久化（`data/` 已在 `.gitignore` 中，不会入库）。

**可选 Secrets**（不配置则对应步骤自动跳过）：

| Secret | 用途 |
|---|---|
| `VERCEL_TOKEN` / `VERCEL_ORG_ID` / `VERCEL_PROJECT_ID` | 自动部署到 Vercel |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASS` / `ALERT_TO` | 更新失败邮件告警 |

数据滞后 ≥ 3 天时任务会主动失败并触发告警。

---

## 技术栈

- **后端**：Python 3.11+ / FastAPI / SQLite（WAL 模式）
- **计算**：pandas + numpy（派生指标全部在内存中基于原子宽表计算，不重复存储原始数据）
- **前端**：React 18 / Vite 5 / ECharts 5
- **部署**：Docker Compose / GitHub Actions

---

## 扩展计划

- 第二期：ETH 链上指标
- 第三期：CDD 族指标（需全节点数据源）
- 第四期：用户自定义指标组合

---

## 免责声明

数据来源：Coin Metrics Community API（https://community-api.coinmetrics.io/v4）。
本站不提供任何形式的财务建议，所有内容仅供参考学习。交易风险自负。

特殊指标额外警告：
- **Stock-to-Flow**：该模型已被多次证伪，请谨慎参考。
- **Rainbow Chart**：本图表为视觉娱乐工具，不具备统计学意义。
- **Pi Cycle Top**：该指标在 2021 年周期中出现偏移，未来可能失效。
