# 链上指标看板（BTC / ETH）

一个展示 **比特币 45 个 / 以太坊 42 个链上指标** 的网站：每个指标都有历史图表、当前数值、信号状态、历史表现说明与免责声明。
数据全部来自 **Coin Metrics 社区版 API（免费，无需 API Key）**。

> ⚠️ 本项目所有指标均为历史规律总结，**不构成任何投资建议**。加密货币市场具有高度不确定性，过去的表现不代表未来结果。

<div align="center">

[![在线看板](https://img.shields.io/badge/在线看板-bobdx--sun.github.io-5b8def?style=for-the-badge)](https://bobdx-sun.github.io/Crypto-Indicators/)
[![手动更新数据](https://img.shields.io/badge/手动更新数据-Run%20workflow-2ea043?style=for-the-badge)](https://github.com/bobdx-sun/Crypto-Indicators/actions/workflows/daily_update.yml)

[![每日更新状态](https://github.com/bobdx-sun/Crypto-Indicators/actions/workflows/daily_update.yml/badge.svg)](https://github.com/bobdx-sun/Crypto-Indicators/actions/workflows/daily_update.yml)

</div>

> 点上面绿色的 **手动更新数据** 会跳到 Actions 的 workflow 页面，再点右上角 **Run workflow**（需已登录 GitHub）
> 即可立刻跑一遍 ETL + 导出 + 发布，约 3 分钟。

---

## 功能特性

- **双资产支持**：导航栏一键切换 BTC / ETH，可直接分享 `?asset=eth` 链接
- **派生指标 BTC 45 个 / ETH 42 个**，分 6 个层级：价格/时间衍生、供应/市值、实现市值族、矿工（ETH 为验证者/费用）族、交易所流、网络活动
- **18 个原子指标**，每日自动增量更新（容器内 updater 每 24 小时，或 GitHub Actions 北京时间 09:30）
- **Ahr999 囤币指标面板**：ahr999 =（价格 / 200日定投成本）×（价格 / 指数增长估值），双对数轴叠加价格与定投成本，并统计 >1.2 / 0.45–1.2 / <0.45 三档区间的历史天数。入口为首页按钮或 `#ahr999`（仅 BTC）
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
│   ├── indicators.json      # BTC 45 个指标元数据配置
│   ├── indicators_eth.json  # ETH 42 个指标元数据配置
│   ├── indicators_calc.py   # 派生指标计算 + 信号判定 + 得分规则（按资产选择指标集）
│   ├── cycle_overlay.py     # 周期叠加：锚点事件定义、按月数对齐、关键窗口极值校验
│   ├── cycle_stats.py       # 周期规律统计检验：有效样本量 / 扫描+置换 / 错位对照 / 样本外 / 价格安慰剂与谱检验
│   ├── export_static.py     # 把全部接口响应导出成静态 JSON（GitHub Pages 用）
│   ├── etl.py               # 数据拉取与计算（ETL 管道）
│   └── main.py              # FastAPI 服务 + 前端静态托管
├── frontend/                # React + Vite + ECharts 前端项目
│   ├── src/
│   │   ├── api.js           # API 封装（实时模式请求后端 / 静态模式读 JSON）
│   │   ├── i18n.js          # 国际化扩展点（当前 zh-CN）
│   │   ├── format.js        # 数值格式化
│   │   ├── App.jsx          # 主框架
│   │   └── components/      # Navbar / Chart / IndicatorList / IndicatorDetail / CycleChart / CycleOverlayPanel / CycleStatsPanel / ...
│   ├── index.html
│   ├── vite.config.js
│   └── package.json
├── data/                    # SQLite 数据库（自动生成，不入库）
├── .github/workflows/daily_update.yml   # 每日更新 + 发布 GitHub Pages
├── update_data.sh           # 数据更新便捷入口（Linux / macOS）
├── local_daily_update.bat   # 本机每日 ETL（Windows，可挂计划任务）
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

首次运行会从 Coin Metrics 拉取原子指标的全部历史（BTC 约 6000 天/指标，ETH 约 4100 天），并计算派生指标（BTC 45 个 / ETH 42 个）。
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

### 5. 开机自启（本机）

计划任务 **CryptoIndicatorsServer** 在每次登录时运行 `boot_run.bat`（与 ETL 任务
`CryptoIndicatorsDailyETL` 一样是「只使用交互方式」，不存密码）。它按顺序做四件事，
并把全过程写进 `logs/boot_run.log`：

| 步骤 | 做什么 | 没网时 |
|---|---|---|
| 0 NETWORK | 检测 `api.github.com` / `community-api.coinmetrics.io` 是否可达，最多等 3 分钟 | 启动后台守护 `boot_net_wait.ps1`（最多等 6 小时） |
| 1 ETL | 跑 `local_daily_update.bat`（BTC + ETH），解析 `logs/local_etl.log` 最后一次运行 | 跳过（ETL 要拉 Coin Metrics） |
| 2 SERVER | 跑 `start_server.bat` 起 uvicorn（:8000），再做健康检查 | 照常启动（本地看板不需要网） |
| 3 GITHUB | 用 `workflow_dispatch` 触发线上 Daily Data Update，并起 `boot_ci_poll.ps1` 记录 CI 结果 | 交给守护进程，联网后自动触发 |

**完整运行记录**：`logs/boot_run.log`，每次一段，包含主机/上次开机时间/Python/git commit/数据库大小、
BTC 与 ETH 各自的模式、宽表行数、拉取行数、派生写入行数、耗时，服务 PID 与 HTTP 健康检查、
`/api/summary` 的数据日期与抄底/逃顶得分，以及 GitHub run id、URL、最终结论（失败时列出失败步骤名）。

```bash
# 手动跑一遍（跳过登录延迟、不碰 GitHub）
set BOOT_SKIP_GH=1 && boot_run.bat

# 只起服务，不跑 ETL 也不碰 GitHub
SKIP_DELAY=1 start_server.bat
```

环境变量（都可省略）：

| 变量 | 默认 | 说明 |
|---|---|---|
| `BOOT_ETL_MODE` | `auto` | 传给 ETL 的模式：`auto` / `incr` / `full` |
| `BOOT_NET_WAIT_MIN` | `3` | 开机时等网络的上限（分钟），超时转守护进程 |
| `BOOT_SKIP_GH` | — | 设为 `1` 时不触发 GitHub |
| `BOOT_FORCE_OFFLINE` | — | 设为 `1` 时假装没网，用来演练「联网后再触发」这条路径 |

- 单实例保护：两个 boot run 同时跑时，后者直接退出，不会重复跑 ETL 或重复触发 workflow。
- 日志：`logs/boot_run.log`（总记录）、`logs/server.log` + `logs/server_uvicorn*.log`（服务）、
  `logs/local_etl.log`（ETL），都在 `.gitignore` 的 `*.log` 范围内。
- 查看/管理任务：`schtasks /Query /TN CryptoIndicatorsServer /V /FO LIST`；
  关闭自启：`schtasks /Change /TN CryptoIndicatorsServer /DISABLE`。
- 只在**登录后**启动（不存密码，所以未登录时不会运行），与 ETL 任务一致。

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

## 部署（零成本）

两种方式互不冲突，可以同时开着：**本机**保留完整功能（参数随便调），**线上**给手机和外人看。

| | 本机 | GitHub Pages |
|---|---|---|
| 谁能看到 | 只有你 | 任何人 |
| 后端 | FastAPI 实时算 | 没有，响应是预先导出的 JSON |
| 参数 | 任意 | 只能是导出时算好的组合 |
| 数据更新 | Windows 定时任务每天 09:30 | GitHub Actions 每天 09:30 |
| 花费 | 0 | 0（公开仓库的 Pages 免费） |

### 方式一：本机自动更新（Windows 定时任务）

`local_daily_update.bat` 依次跑 BTC / ETH 的增量 ETL，日志写到 `logs/local_etl.log`（已 gitignore）。
可以手动双击运行，也可以交给计划任务：

```powershell
$bat      = 'C:\Users\bobdx\Desktop\crypto_indicator_website\local_daily_update.bat'
$workdir  = 'C:\Users\bobdx\Desktop\crypto_indicator_website'
$action   = New-ScheduledTaskAction -Execute $bat -WorkingDirectory $workdir
$trigger  = New-ScheduledTaskTrigger -Daily -At '09:30'
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$user     = "$env:USERDOMAIN\$env:USERNAME"
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'CryptoIndicatorsDailyETL' -Action $action -Trigger $trigger -Settings $settings -Principal $principal
```

几点说明：

- 用 **Interactive** 登录类型，不需要存密码；代价是只有你登录着系统时才会跑。
  `StartWhenAvailable` 保证错过了时间点（比如 09:30 电脑关着）会在下次开机后补跑。
- SQLite 开的是 WAL 模式 + 30 秒 busy timeout，**ETL 跑的时候服务照常可用**，不会锁死。
- 批处理是纯 ASCII + CRLF：cmd.exe 按 OEM 码页解析 `.bat`，非 ASCII 字节会乱码；
  日志用 `chcp 65001` + `PYTHONIOENCODING=utf-8` 保证是 UTF-8。
- 解释器按 `PYTHON_EXE` → 已知的 Python 3.11 → `python` 顺序挑。

### 方式二：GitHub Pages 静态站

Pages 上只有静态文件，没有后端。所以所有接口响应在构建期预先算好、写进
`frontend/public/api/`，前端以 `VITE_STATIC=1` 构建后直接读这些文件。

**启用**（一次性）：仓库 Settings → Pages → Build and deployment → Source 选 **GitHub Actions**。
之后每天 09:30（北京时间）以及手动触发时，`.github/workflows/daily_update.yml` 会：

1. 跑 BTC / ETH 增量 ETL（命中 `indicators-db-*` 缓存，不会全量重拉）
2. 校验数据新鲜度，滞后 ≥3 天即失败并触发邮件告警
3. `python backend/export_static.py` 导出全部接口响应（约 2.5 分钟 / 53 MB / 369 个文件）
4. 以 `VITE_STATIC=1`、`VITE_BASE=/<仓库名>/` 构建前端
5. 发布到 Pages

**导出脚本**（`backend/export_static.py`）直接调用 `main.py` 里的端点函数，不重新实现一遍，
所以静态数据与实时 API 逐字节一致（已实测比对：指标时序、overlays、层级过滤、周期叠加、
证伪面板、etl-runs 全部一致）。

**参数组合是固定的** —— 静态文件只能覆盖导出时算过的组合，改前端参数时两边要同步：

| 接口 | 导出时固定的取值 | 位置 |
|---|---|---|
| `/indicators/{id}/data` | 全量日线；`start_date` / `end_date` / `limit` 由前端过滤 | `api.js` |
| `/indicators` | 全量；`layer` 由前端过滤 | `api.js` |
| `/overlays/{id}` | 每个资产只导一份候选序列（约 1 MB），按指标名剔除由前端做 | `api.js` |
| `/cycle-overlay` | 指标 5 个 × 锚点集 × `months_before` ∈ {0, 18} × `months_after` ∈ {36, 48, 72}，`step=3` | `export_static.py` |
| `/cycle-falsify` | 同上，`n_perm=500`、`widths` 缺省 | `export_static.py` |
| `/price-cycle-test` | 每个锚点集一份，`n_perm=1000`、`n_surr=300` | `export_static.py` |
| `/etl-runs` | `limit=14` | `export_static.py` |

`frequency=weekly/monthly` 静态模式不支持（前端目前也没用到）。

**本地验证静态构建**：

```bash
python backend/export_static.py                 # 导出到 frontend/public/api（已 gitignore）
cd frontend
VITE_STATIC=1 VITE_BASE=/Crypto-Indicators/ npm run build
npx vite preview                                # 或用任意静态服务器
```

> Git Bash 下要加 `MSYS_NO_PATHCONV=1`，否则 `/Crypto-Indicators/` 会被 MSYS 当成路径转换掉。

普通构建（`npm run build`）不会带上 `public/api`：`vite.config.js` 里 `publicDir` 只在静态构建时启用，
所以本地 `dist` 仍是 1.3 MB。

### 已知限制

- **数据是公开的**。Pages 站点和导出的 JSON 谁都能下载。数据源本身是 Coin Metrics 社区版（公开），
  没有密钥泄露风险，但如果不想公开站点，就别用这条路。
- **两份数据不同步**。线上那份由 Actions 每天更新，本机那份由定时任务更新，互不相干。
- **增量 ETL 不回补历史缺口**。源端某天没发全，那天会长期残缺且没人发现；
  workflow 里的新鲜度校验只能发现「整体滞后」，发现不了「中间缺一天」。

---

## 手动刷新数据（按钮）

不想等每天 09:30 的定时任务时，可以手动立刻拉一次。

| 入口 | 行为 |
|---|---|
| **本机页面**（`http://localhost:8000`）hero 区的「立即拉取最新数据」 | 调 `POST /api/etl/run`，后端起子进程依次跑 BTC / ETH 增量 ETL，前端每 2 秒轮询 `GET /api/etl/status`，跑完自动重载页面数据 |
| **线上静态站**的「手动更新数据 ↗」 | 线上没有后端，按钮跳转到 GitHub Actions 的 workflow 页面，在那里点 **Run workflow** |
| **README 顶部**的绿色徽章 | 同上，跳转到 Actions 的 workflow 页面 |

说明：

- **为什么线上不做成一键触发**：GitHub 的 `workflow_dispatch` 需要带 token 的 API 调用，
  而静态站是公开的，token 放进去等于泄露。跳转 + 手点是唯一安全的做法。
- **本机按钮只允许本机触发**：端点会校验请求来自 `127.0.0.1` / `::1`，其他来源返回 403。
  想让局域网内其他设备也能点，启动服务时设 `ALLOW_REMOTE_ETL=1`。
- **不会重复跑**：同一时刻只允许一个 ETL，重复点击返回 409，按钮显示「已有任务在运行，等待完成…」。
- **日志照常写**：手动触发的输出按 `local_daily_update.bat` 的格式追加进 `logs/local_etl.log`
  （`===== start` / `--- btc ---` / `--- eth ---` / `===== done`），和定时任务共用同一个日志。
- **耗时**：增量约 25–40 秒（网络正常时）；全量（`mode=full`）仍需 3–5 分钟，页面按钮固定用 `auto`。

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
| `VITE_STATIC` | — | 设为 `1` 时前端走静态 JSON，不请求后端（GitHub Pages 构建用） |
| `VITE_BASE` | `/` | vite 的 `base`，Pages 项目站点填 `/<仓库名>/`（构建时注入） |
| `PYTHON_EXE` | — | `local_daily_update.bat` 优先使用的 Python 解释器路径 |
| `ALLOW_REMOTE_ETL` | — | 设为 `1` 时允许非本机（局域网）请求触发 `POST /api/etl/run`；默认只接受 loopback |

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
| `POST /api/etl/run` | 手动触发一次 BTC + ETH 的 ETL（`?mode=auto\|incr\|full`）。仅限本机来源；已有任务在跑返回 409 |
| `GET /api/etl/status` | 手动触发的 ETL 进度：`running` / `success` / `failed`，以及每个资产的拉取行数与耗时 |

**抄底得分规则**：`price < realised_price`、`mvrv_zscore ≤ 0`、`puell_multiple < 0.5`、`netflow_7d_ma < 0`
**逃顶得分规则**：`mvrv > 3.5`、`nvt_signal > 150`、`netflow_7d_ma > 0`、`price_address_divergence > 0.1`

---

## 数据管道

### 首次全量
1. 从 Coin Metrics 拉取 18 个原子指标全量历史（分页，每页最多 10000 行）
2. 写入 `raw_metrics` 表
3. 计算派生指标（BTC 45 个 / ETH 42 个），写入 `derived_indicators` 表

### 每日增量
1. **逐指标**读取各自的 `MAX(date)`，拉取 `[该指标最新日期+1天, 昨天]` 的缺失数据
2. 同时扫描最近 `--gap-days`（默认 30）天内每个指标的缺失日期（无行或值为 NULL），
   把起点前移到最早缺口日，一次请求同时补齐「尾部落后」和「中间的历史洞」
3. 追加到 `raw_metrics`（upsert，源端历史修正值会覆盖旧值）
4. 重算派生指标（滚动窗口指标依赖长历史，因此整体重写更安全）

> 增量起点必须按指标算。用整表 `MAX(date)` 的话，只要表里有任一指标到了最新日期，
> 其余落后指标就会被判「已是最新」而永远跳过 —— 某次抓取失败留下的洞不会再被后续增量补上。
> 源端尚未发布的日期不会返回数据，所以缺口回补不会写入错误值。

### 错误处理
- 网络失败重试 3 次，间隔 10 秒
- 429 限流等待 6 秒后重试（社区版：单 IP 每 6 秒 10 次请求）
- 原子值缺失保留 NULL，派生指标同步为 NULL
- 单个指标计算异常不影响其他指标（返回 null 而非崩溃）

### 命令

```bash
python backend/etl.py --mode auto     # 自动判断
python backend/etl.py --mode full     # 强制全量重拉
python backend/etl.py --mode incr     # 强制增量（含最近 30 天缺口回补）
python backend/etl.py --recalc-only   # 不拉数据，仅重算派生指标
python backend/etl.py --check         # 数据完整性检查
python backend/database.py info       # 查看各表行数与最新日期

# 缺口与区间
python backend/etl.py --asset btc --gap-days 60          # 把缺口扫描范围放大到 60 天
python backend/etl.py --asset btc --gap-days 0           # 关闭缺口回补（退化为纯尾部增量）
python backend/etl.py --asset btc --start-date 2026-12-01 --end-date 2026-12-20
python backend/etl.py --asset btc --metrics PriceUSD HashRate   # 只处理指定指标

# 严格校验：逐日比对源端与本地，只有「源端已发布、本地却缺」才判失败
python tools/verify_completeness.py --days 30
python tools/verify_completeness.py --offline            # 只查本地派生指标断链
```

---

## 指标一览（BTC 45 个 / ETH 42 个）

| 层级 | 指标 |
|---|---|
| **L1 价格/时间衍生**（13） | 200周均线、Mayer Multiple、Pi Cycle Top、幂律支撑线、彩虹带、30日波动率、最大回撤、周线 RSI(14)、一年夏普比、30日价格动量、**Ahr999 囤币指标**、200日定投成本、指数增长估值 |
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

推送后，`.github/workflows/daily_update.yml` 会在每天北京时间 09:30 自动执行数据更新。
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
