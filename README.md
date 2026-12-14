# 链上指标看板（BTC / ETH）

一个展示 **比特币与以太坊各 42 个链上指标** 的网站：每个指标都有历史图表、当前数值、信号状态、历史表现说明与免责声明。
数据全部来自 **Coin Metrics 社区版 API（免费，无需 API Key）**。

> ⚠️ 本项目所有指标均为历史规律总结，**不构成任何投资建议**。加密货币市场具有高度不确定性，过去的表现不代表未来结果。

---

## 功能特性

- **双资产支持**：导航栏一键切换 BTC / ETH，可直接分享 `?asset=eth` 链接
- **各 42 个派生指标**，分 6 个层级：价格/时间衍生、供应/市值、实现市值族、矿工（ETH 为验证者/费用）族、交易所流、网络活动
- **18 个原子指标**，每日自动增量更新（容器内 updater 每 24 小时，或 GitHub Actions 北京时间 08:00）
- **周期叠加（「三线合一」）**：把同一指标按「距锚点事件的月数」重新对齐后叠加，检验历史是否重复。BTC 锚点为 4 次减半；ETH 提供「自身发行骤降」与「借用 BTC 减半时钟」两套锚点。入口为首页按钮或 `#cycle`
- **图表能力**：时间轴缩放平移、Y 轴对数/线性切换、多指标叠加（价格 + 实现价格等）、历史信号触发位置自动标注
- **抄底 / 逃顶得分**（各 0–4 分）与条件明细
- **信号可视化**：买入绿色、卖出红色、中性灰色
- **响应式**：桌面双列（左列表右详情），移动端单列折叠
- **性能**：首屏只加载最近 180 天，缩放时异步加载全量；Canvas 渲染

### ETH 相对 BTC 的差异

| 项目 | 说明 |
|---|---|
| 数据起点 | 2015-07-30 / 2015-08-08（BTC 为 2009–2010） |
| 剔除指标 | 算力 3 个（合并后无算力）、S2F 与 S2F 偏离、彩虹带、幂律支撑线 |
| 新增指标 | 每日出块数、平均出块间隔、单笔交易平均手续费、近似净发行量、年度供应增长率、人均交易笔数、年化发行率（质押收益率近似） |
| 信号阈值 | 按 ETH 自身历史分布重新标定（BTC 阈值在 ETH 上会误报或永不触发） |
| L4 层 | 语义从「矿工族」改为「验证者/费用族」 |

> **阈值标定依据**：BTC 的 `MVRV Z-Score > 7` 在 ETH 上永不触发（ETH 历史最高 5.8）；
> `NVT Signal > 160` 在 ETH 上仅触发过 1 次。这些都按 ETH 实测分布重新标定，
> 具体数值与对应历史时点见 `backend/indicators_eth.json` 的 `history_note`。
>
> **已知局限**：ETH 的 2021-11 顶部未被 Mayer Multiple / MVRV Z-Score / NVT Signal 捕获
> （当时分别为 1.56 / 2.66 / 63），只有 Pi Cycle Top 与 Puell Multiple 部分命中。

---

## 周期叠加（「三线合一」）

把同一指标按 **「距锚点事件的月数」** 重新对齐后叠加到一张图上，X 轴是月数（锚点当日 = 0），
不是日期轴 —— 用来检验「历史是否重复」。入口：首页 hero 区按钮，或直接访问 `#cycle`（ETH 减半版可用 `#cycle/halving`）。

**锚点集**

| 资产 | 锚点集 | 事件 |
|---|---|---|
| BTC | 减半（默认） | 2012.11.28 / 2016.07.09 / 2020.05.11 / 2024.04.20 |
| ETH | 发行骤降（默认） | 拜占庭 2017.10.16（5→3）、君士坦丁堡 2019.02.28（3→2）、合并 2022.09.15（PoW→PoS） |
| ETH | BTC 减半 | 2016.07.09 / 2020.05.11 / 2024.04.20（2012 那次已剔除，ETH 数据从 2015-08 才有） |

ETH 自身没有减半机制，三次发行骤降的降幅（-40% / -33% / -90%）与间隔（16 个月 / 43 个月）都不规整，
对齐后曲线会散开；借用 BTC 的减半时钟后规律明显更清晰（加密市场周期主要由 BTC 带动）。
两套可随时切换对比。

**可叠加指标**：MVRV / MVRV Z-Score / NUPL / Mayer Multiple / 价格指数（价格按锚点日归一化为 1）。

**关键窗口校验**：页面下方列出每个窗口、每个周期的实际极值与是否成立，区分「未满足」与「数据未覆盖 / 窗口未走完」。
窗口极值始终基于**全量日线**计算，不受显示范围与降采样影响。

> **降采样保留极值**：曲线按 `step` 分桶后每桶同时保留最高点与最低点。直接抽点会跳过单日尖峰 ——
> 2011-06-04 的 MVRV 7.74 会被削成 6.61（-14.6%），2017-12-07 的 4.72 被削成 4.24（-10.1%）。

> **数据口径说明**：本项目使用 Coin Metrics 社区版 `CapMVRVCur`。与 Glassnode 公布的历史峰值存在
> 0.1%–4% 的差异（越早越大：2011 周期 7.743 vs 8.07，2024 周期 2.776 vs 2.78）；
> 实现价格交叉验证 2026-11-24 为 $53,099 vs Glassnode $53,200（差 0.2%）。
> 差异来自供给量定义与「最后移动」判定方式不同，早期实现市值分母小所以误差被放大。

---

## 周期规律统计检验（证伪面板 + 日线价格检验）

叠加图看起来「很有规律」，但只有 4 个周期、3 个历史配对，而且日线指标高度自相关。
这一块**不做任何预测**，只回答：看到的相似性是否超出了随机水平。页面在 `#cycle` 下方。

**A. 证伪面板**（`GET /api/cycle-falsify`）—— 对当前叠加的指标：

| 检验 | 做法 | 想看出什么 |
|---|---|---|
| 有效样本量 | 积分自相关时间 τ = 1 + 2Σρ_k，n_eff = 窗口天数 / τ | 30 天窗口里到底有几个独立观测 |
| 扫描 + 循环平移置换 | 每条曲线各自循环平移随机长度（保留自身自相关、破坏跨周期对齐），**用同样的扫描流程**跑随机数据再取最优 | 挑出的「最佳窗口」随机数据能不能也挑出来 |
| 时间错位对照 | 除第一个周期外整体错开 ±12 个月 | 错位后相关是否掉下来（注意：平滑序列错位必然掉，不能当证据） |
| 留一法样本外 | 留出一个周期，用其余周期挑最佳窗口再看它是否复现（候选窗口只取被留出周期有数据的范围） | 历史规律能不能预测最新周期 |
| 方向一致率 | 逐日变化方向的吻合比例 | 50% = 抛硬币 |

**C. 日线价格严格检验**（`GET /api/price-cycle-test`）—— 换用更长的价格序列（BTC 自 2010-07 起约 6000 天）：

1. **安慰剂锚点**：保持同样的间隔结构、只把整体起点随机挪动，看按减半对齐是否真的更整齐；
2. **谱检验**：去趋势（减 730 日居中均线，两端各切掉 365 天）后看谱峰是否显著高于 AR(1) 红噪声；
3. **相位 → 前瞻收益**：按「距锚点月数」分 6 个月一桶，看桶间收益极差是否超过「锚点整体平移」的零分布。

> **两条方法底线**：① 零分布必须保留序列自身的自相关结构，否则会把「序列很平滑」误判成「周期很准」；
> ② 扫描挑最优之后必须用**同样的扫描流程**去跑零分布，否则就是数据挖掘。
> 所有随机过程用固定种子，同一参数下结果可复现；后端带 `lru_cache`，参数不变时不重算。

> **刻意不输出「预测成功概率」**：4 个周期、3 个历史配对的样本量支撑不了这种数字，
> 显示出来只会误导交易决策。

---

## 目录结构

```
crypto_indicator_website/
├── backend/
│   ├── database.py          # 数据库连接与操作封装（SQLite，4 张表，按资产独立文件）
│   ├── indicators.json      # BTC 42 个指标元数据配置
│   ├── indicators_eth.json  # ETH 42 个指标元数据配置
│   ├── indicators_calc.py   # 派生指标计算 + 信号判定 + 得分规则（按资产选择指标集）
│   ├── cycle_overlay.py     # 周期叠加：锚点事件定义、按月数对齐、关键窗口极值校验
│   ├── cycle_stats.py       # 周期规律统计检验：有效样本量 / 扫描+置换 / 错位对照 / 样本外 / 价格安慰剂与谱检验
│   ├── etl.py               # 数据拉取与计算（ETL 管道）
│   └── main.py              # FastAPI 服务 + 前端静态托管
├── frontend/                # React + Vite + ECharts 前端项目
│   ├── src/
│   │   ├── api.js           # API 封装
│   │   ├── i18n.js          # 国际化扩展点（当前 zh-CN）
│   │   ├── format.js        # 数值格式化
│   │   ├── App.jsx          # 主框架
│   │   └── components/      # Navbar / Chart / IndicatorList / IndicatorDetail / CycleChart / CycleOverlayPanel / CycleStatsPanel / ...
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
python backend/etl.py --asset btc      # 自动判断：库空则全量，否则增量
python backend/etl.py --asset eth
python backend/etl.py --asset eth --check    # 数据完整性检查
```

首次运行会从 Coin Metrics 拉取原子指标的全部历史（BTC 约 6000 天/指标，ETH 约 4100 天），并计算 42 个派生指标。
两个资产使用**独立的数据库文件**（`data/btc_indicators.db` / `data/eth_indicators.db`），互不影响。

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

## 部署到 Render（整站）

整站 = 一个 Render Web Service，同时提供 API 与前端静态产物，两个 SQLite 库放在持久磁盘上。
Render 直接用仓库里的 `Dockerfile` 构建镜像，不需要改构建流程。

**为什么不走「前端 Vercel + 后端另找地方」**：`frontend/src/api.js` 用的是相对路径 `/api`，
设计前提是 FastAPI 同源托管 API 与静态产物。Vercel 上只有静态前端，`/api/*` 全部 404，
页面能打开但数据是空的。

### 前置条件

- Render 账号，**必须是付费计划** —— 持久磁盘不支持 Free 计划。
- 计算规格：**默认的 `0.5c-512mb` 就够**。2026-12-14 在本地实测（Python 3.11 / Windows，
  用 `GetProcessMemoryInfo` 读峰值工作集）：

  | 场景 | 峰值工作集 | 用时 |
  |---|---|---|
  | uvicorn 常驻（已服务过请求） | 110 MB | — |
  | BTC 重算（25.3 万行） | 117 MB | 12.7s |
  | ETH 重算（17.1 万行） | 104 MB | 10.5s |
  | BTC 增量（拉取 + 重算） | 118 MB | 14.1s |
  | ETH 增量（拉取 + 重算） | 104 MB | 17.9s |

  线上若把每日 ETL 放在 web 进程里跑，两者峰值叠加约 230 MB，512 MB 仍有 2 倍余量。
  注意：**首次全量拉取没有测到**（本地增量时源端已无新数据，拉取 0 行），
  10000 行 JSON 分页解析会额外占一些内存，但量级不大；真出问题再升到 `1c-2g`。
- 仓库已在 GitHub（当前是 public，Render 授权访问即可）。

### 步骤 1：补三处代码（当前仓库还没有，需要先实现）

**1a. `docker-entrypoint.sh`（新建）** —— 首次启动时初始化数据库。

Render 的持久磁盘**在 build 与 pre-deploy 阶段都不可用**（那两步跑在独立计算节点上），
所以初始化只能放在容器启动时：

```sh
#!/bin/sh
set -e
# 库文件不存在 = 首次部署，跑一次全量；已存在则跳过，避免每次重启都拉数据
if [ ! -s "$BTC_DB_PATH" ] || [ ! -s "$ETH_DB_PATH" ]; then
  echo "[entrypoint] 未发现数据库，执行首次全量 ETL"
  python backend/etl.py --asset btc --mode auto
  python backend/etl.py --asset eth --mode auto
fi
exec python backend/main.py
```

**1b. `Dockerfile`** —— 把脚本放进镜像并设为启动命令：

```dockerfile
COPY docker-entrypoint.sh ./
RUN chmod +x docker-entrypoint.sh
CMD ["./docker-entrypoint.sh"]
```

**1c. `backend/main.py`** —— 可选的每日 ETL 后台线程，用环境变量 `DAILY_ETL=1` 开启：

```python
# 每天 08:00（北京时间）跑一次 BTC + ETH 增量；失败只记日志，不影响服务
```

> 备选方案：Render Cron Job 无法挂载磁盘，但可以让它 `curl` 线上一个带 token 的内部端点
> 来触发 ETL —— 调度更准，代价是多一个服务和一段鉴权代码。默认按上面的后台线程走。

### 步骤 2：加 `render.yaml`（新建，仓库根目录）

```yaml
services:
  - type: web
    name: crypto-indicators
    runtime: docker
    plan: 0.5c-512mb         # 实测峰值约 230 MB（含 ETL 叠加），512 MB 足够
    healthCheckPath: /api/health
    autoDeployTrigger: commit

    disk:
      name: indicators-data
      mountPath: /app/data      # 与 Dockerfile 的 VOLUME / ENV 默认路径一致，无需改路径
      sizeGB: 2                 # 当前两库合计约 71 MB

    envVars:
      - key: BTC_DB_PATH
        value: /app/data/btc_indicators.db
      - key: ETH_DB_PATH
        value: /app/data/eth_indicators.db
      - key: BTC_FRONTEND_DIST
        value: /app/frontend/dist
      - key: DAILY_ETL
        value: "1"
```

`PORT` 由 Render 自动注入，`backend/main.py` 已经读取它，不要在 `envVars` 里覆盖。

### 步骤 3：创建 Blueprint

Render Dashboard → **New +** → **Blueprint** → 选 `bobdx-sun/Crypto-Indicators` → **Apply**。
Render 会读取 `render.yaml`，创建服务并挂上磁盘，然后自动跑第一次部署。

### 步骤 4：验证

1. 首次部署会先跑全量 ETL（几分钟），在 Logs 里搜 `[entrypoint]` 确认两个资产都跑完。
2. 打开 `https://crypto-indicators.onrender.com/api/health`，看 `latest_date` 是否为最近日期。
3. 打开首页，确认 BTC / ETH 切换器都可用、图表有数据。

> **首次部署期间健康检查会失败**：entrypoint 是先跑完 ETL 再启动 uvicorn，
> 这几分钟里端口没有监听，`healthCheckPath` 必然探不到。只要 Render 的启动超时放得下
> 就行；若发现部署被判失败，把 ETL 改成后台线程执行（web 先起、ETL 后跑）即可。

### 步骤 5：调整 CI

线上自己跑 ETL 之后，GitHub Actions 不应该再跑一遍（两边同时写没有意义）：

- 删除 `Deploy to Vercel` 步骤与 `VERCEL_TOKEN` / `VERCEL_ORG_ID` / `VERCEL_PROJECT_ID` 三个 secret。
- 删除 `Run ETL (BTC/ETH)` 与 `Verify data freshness`，保留前端构建作为冒烟测试。
- 可加一步部署后检查：`curl -fsS https://<域名>/api/health`。

### 注意事项（依据 Render 官方文档）

| 事项 | 说明 |
|---|---|
| 磁盘归属 | 一块磁盘只能挂给一个服务实例；**不能扩缩容**，也**不能零停机部署**（切换实例时有几秒不可用） |
| Cron Job | 不能挂磁盘，所以定时 ETL 只能在 web 服务进程内跑，或由 Cron Job 去调线上接口 |
| 快照 | 磁盘每天自动快照一次，保留 7 天，可整体回滚 |
| 休眠 | Free 计划 15 分钟无请求会休眠，且不支持磁盘 —— 本方案不适用 |
| 数据回补 | 增量 ETL 不会回补历史缺口（源端某天没发全就会长期残缺），上线后要盯 `/api/health` 的 `latest_date` |
| 失败告警 | 线上 ETL 失败目前是静默的，可把 SMTP 告警留着，或用外部监控盯 `/api/health` |

---

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `BTC_DB_PATH` | `data/btc_indicators.db` | BTC 的 SQLite 数据库路径 |
| `ETH_DB_PATH` | `data/eth_indicators.db` | ETH 的 SQLite 数据库路径 |
| `INDICATORS_DB_DIR` | — | 可选：统一指定两个资产数据库所在目录 |
| `BTC_FRONTEND_DIST` | `frontend/dist` | 前端构建产物目录 |
| `PORT` | `8000` | API 服务端口 |
| `VITE_API_BASE` | `/api` | 前端请求的 API 前缀（构建时注入） |

无需任何 API Key —— Coin Metrics 社区版可匿名访问。

---

## API 一览

所有端点均支持 `?asset=btc|eth`（缺省 `btc`）；传入未知资产返回 400。

| 端点 | 说明 |
|---|---|
| `GET /api/assets` | 可用资产列表与是否已就绪（前端据此显示切换器） |
| `GET /api/indicators` | 全部指标元数据（支持 `?layer=L3` 过滤） |
| `GET /api/indicators/{id}` | 单个指标元数据 |
| `GET /api/indicators/{id}/data` | 单指标时序，支持 `start_date` / `end_date` / `frequency=daily\|weekly\|monthly` / `limit` |
| `GET /api/summary` | 最新一天全部指标值、信号状态与得分（首页仪表盘） |
| `GET /api/bottom-score` | 抄底得分（0–4） |
| `GET /api/top-score` | 逃顶得分（0–4） |
| `GET /api/overlays/{id}` | 可叠加的对比序列（价格 / 实现价格 / 200周均线 / Delta Cap / 幂律中轨） |
| `GET /api/cycle-overlay` | 周期叠加数据。参数：`indicator_id`（默认 `mvrv`）、`anchor_set`、`months_before`、`months_after`、`step` |
| `GET /api/cycle-falsify` | 周期规律证伪检验。参数：`indicator_id`、`anchor_set`、`months_before`、`months_after`、`widths`（如 `30,60,90`）、`n_perm`（置换次数，默认 500） |
| `GET /api/price-cycle-test` | 日线价格严格检验。参数：`anchor_set`、`horizons`（如 `30,60,90,180`）、`n_perm`（默认 1000）、`n_surr`（谱检验替代序列数，默认 300） |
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

- ~~第二期：ETH 链上指标~~ ✅ 已完成（2026-12-10）
- ~~第三期：周期叠加（跨周期对比）~~ ✅ 已完成（2026-12-11）
- 第四期：CDD 族指标（需全节点数据源）
- 第五期：用户自定义指标组合

---

## 免责声明

数据来源：Coin Metrics Community API（https://community-api.coinmetrics.io/v4）。
本站不提供任何形式的财务建议，所有内容仅供参考学习。交易风险自负。

特殊指标额外警告：
- **Stock-to-Flow**：该模型已被多次证伪，请谨慎参考（仅 BTC，ETH 已移除）。
- **Rainbow Chart**：本图表为视觉娱乐工具，不具备统计学意义（仅 BTC，ETH 已移除）。
- **Pi Cycle Top**：该指标在 2021 年周期中出现偏移，未来可能失效；
  ETH 上仅捕获 2/4 次周期顶部，可靠性低于 BTC。
