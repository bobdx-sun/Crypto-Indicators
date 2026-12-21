# 项目长期记忆 — crypto_indicator_website

## 项目概览
双资产（BTC / ETH）链上指标看板。FastAPI（API + 同源托管前端静态产物）+ React 18 / Vite / ECharts，
数据落两个 SQLite（`data/{asset}_indicators.db`），数据源 Coin Metrics 社区版（匿名，无需 key）。
每个资产独立库文件（不在表里加 asset 列），派生指标 BTC 45 个 / ETH 42 个。

## AHR999 囤币指标（2026-12-17 新增，仅 BTC）
- 公式：`ahr999 = (价格 / 200日定投成本) × (价格 / 指数增长估值)`；
  200日定投成本 = 近 200 日收盘价**几何**平均；指数增长估值 = `10^(5.84 × log10(币龄) − 17.01)`，
  币龄自 2009-01-03 起算。系数固定，不做每月重拟合。
- 三个派生指标：`ahr999` / `dca_cost_200d` / `ahr999_valuation`（L1，display_order 2050/2060/2070），
  在 `ETH_EXCLUDED` 里排除 ETH。信号：<0.45 buy、>1.2 sell、其余 neutral。
- 前端：`Ahr999Chart.jsx` + `Ahr999Panel.jsx`，入口是首页按钮 / `#ahr999`（仅 BTC 显示）。
  双对数轴（左 ahr999、右价格）+ 抄底线 0.45 / 定投线 1.2 + 三档区间天数统计。
- 实测校验（2026-12-15 数据）：拟合估值 190,013（与公开页面一致），
  区间天数 2058 / 2967 / 771 天（CoinGlass 截图口径 2058 / 2966 / 773）。
- 新增派生指标后必须跑 `python backend/etl.py --asset btc --recalc-only`；日常 ETL 本身会全量重算，无需额外步骤。

## 部署架构（2026-12-14 决定，用户明确「不想花钱」）
零成本双轨，两套数据互不同步：

1. **本机**：FastAPI 实时模式，参数随便调。数据由 Windows 计划任务 `CryptoIndicatorsDailyETL`
   每天 09:30 跑 `local_daily_update.bat` 更新（Interactive 登录类型，不存密码；`StartWhenAvailable` 补跑）。
   开机流程由计划任务 `CryptoIndicatorsServer`（2026-12-15 新增）登录时跑 `boot_run.bat`：
   网络检测 → ETL → 起服务(:8000) → 触发 GitHub workflow → 写 `logs/boot_run.log`；
   没网时 ETL/GitHub 跳过，交给 `boot_net_wait.ps1` 守护（最多 6 小时）联网后自动触发。
2. **线上 GitHub Pages**（公开仓库免费）：没有后端，`backend/export_static.py` 在构建期把所有接口响应
   导出成 JSON 写进 `frontend/public/api/`（gitignore），前端以 `VITE_STATIC=1` 构建后直接读文件。
   CI 每天 08:00 跑 ETL → 导出 → 构建 → 发布。

**Render 方案已作废**（需要付费计划；持久磁盘不支持 Free）。相关代码曾提交在 `428d4db`，
已撤回，备份分支 `backup/render-plan` 保留。README 里的 Render 章节已替换为「部署（零成本）」。

### 静态模式的硬约束（改前端参数时两边要同步）
- 导出脚本直接调用 `main.py` 的端点函数，静态数据与实时 API 逐字节一致（已实测比对）。
- 导出时固定的参数在 `backend/export_static.py` 顶部常量：MONTHS_BEFORE=(0,18)、MONTHS_AFTER=(36,48,72)、
  STEP=3、N_PERM_FALSIFY=500、N_PERM_PRICE=1000、N_SURR_PRICE=300。改前端发出的参数必须同步改这里，否则 404。
- 指标时序导出全量日线，`start_date`/`end_date`/`limit` 由前端过滤；`/indicators` 的 `layer` 也由前端过滤。
- overlays 每个资产只导一份候选序列（否则 42 份 × 1.4 MB），按指标名剔除由前端做。
- `frequency=weekly/monthly` 静态模式不支持（前端目前没用到）。
- 导出规模：369 个文件 / 53.3 MB / 约 2.5 分钟。普通构建不带 `public/api`（`vite.config.js` 里
  `publicDir` 只在静态构建时启用），本地 `dist` 保持 1.3 MB。

## CI（.github/workflows/daily_update.yml）
- 定时每天北京时间 08:00 + workflow_dispatch（mode: auto/full/incr，skip_stats 布尔）。
- **secrets 上下文不能出现在 step 的 `if:` 里**（会报 Unrecognized named-value），要提到 job 级 `env` 再用 `env.X` 判断。
- run 默认是 `bash -e` 无 pipefail，`python ... | tee log` 会吞掉失败，ETL 步骤必须 `set -o pipefail`。
- action 已全部升到 node24 版本（checkout v7 / setup-python v7 / cache v6 / upload-artifact v7 /
  setup-node v7 / action-send-mail v24 / configure-pages v6 / upload-pages-artifact v5 / deploy-pages v5）。
- Pages 部署需要 `permissions: pages: write` + `id-token: write`，且仓库 Settings → Pages → Source 要选 GitHub Actions。
- `VITE_BASE` 取自 `configure-pages` 的 `base_path` 输出（项目站点是 `/<仓库名>`，自定义域名是空串），末尾补 `/`。
- Git Bash 下测静态构建要加 `MSYS_NO_PATHCONV=1`，否则 `/Crypto-Indicators/` 被 MSYS 转成 Windows 路径。
- **没有 gh CLI、没有 GitHub token**，想立刻重跑 CI 只能靠 push 触发。`push.paths` 已覆盖
  `backend/**`、`frontend/src/**`、`frontend/*.js`、`frontend/*.json`、`frontend/index.html`、
  `tools/**`、`requirements.txt`、`.github/workflows/**` —— 改这些路径里的文件并 push 即可。
- concurrency 是 `cancel-in-progress: true`（2026-12-21 改）。此前为 false，导致旧代码的排队运行
  在新运行之后完成并**覆盖部署**（#28 覆盖 #29）。新运行会直接取消仍在跑的旧运行。
- 「Verify completeness against source」步骤失败时会**先回补一次再校验**（最多 2 次），
  仍不过才阻断导出部署 —— 源端当天数据分批滚动发布，ETL 跑完到校验之间常会又有新指标发布。

## 已知数据坑
增量 ETL 的起点用**整表** `MAX(date)`（`etl.fetch_raw` 里 `max_date` 对所有指标共用），
所以只要表里有任一指标到了最新日期，其余落后指标会被判「已是最新」而跳过 ——
某次抓取失败留下的缺口**永远不会被后续增量补上**（12-16 / 12-17 / 12-21 都栽在这）。

**已根治（2026-12-21）**：`etl.fetch_raw` 改为**逐指标** MAX(date) 起点，并扫描最近
`--gap-days`（默认 30）天内每个指标的缺值日期，把起点前移到最早缺口日，一次请求同时补
「尾部落后」+「中间历史洞」。强制区间用 `--start-date/--end-date`，只处理部分指标用 `--metrics`。
`tools/backfill_raw.py` 已删除（能力并入 etl.py）。

**完整性校验：`tools/verify_completeness.py`** — 逐日比对源端与本地，只把「源端有值、本地缺」
判真缺口（源端未发布不算），另查派生指标断链与快照 NULL，有问题退出码 1。CI 里跑 `--days 14`，
失败即阻断导出与部署。改动后端/前端/工具/流程的 push 也会触发一次完整 CI。

注意用项目解释器 `C:\Users\bobdx\AppData\Local\Programs\Python\Python311\python.exe`
（WorkBuddy 自带的 3.13 没装 requests/pandas）。

源端延迟 vs 真缺口：源端当天常常只发部分指标，落后一天属正常，明天增量自动补；
只有「源端已有值但库里没有」才需要回补 —— 判据以 `verify_completeness.py` 为准。

**源端当天数据是分批滚动发布的**（2026-12-20 一天内就发了三批）。所以本机与线上 CI
在**不同时间**跑 ETL，必然拉到不同批次，两边「各自完整」不等于「彼此一致」。
要比对必须用同口径逐指标逐日比：本机 `derived_indicators`（`value IS NOT NULL`）
vs 线上 `https://bobdx-sun.github.io/Crypto-Indicators/api/{asset}/indicators/{id}/data.json`，
并用响应头 `Last-Modified` 确认线上产物属于哪一次 CI 部署。

本机抓取失败的三种历史形态（按报错区分）：
- `ConnectionError(10053, '你的主机中的软件中止了一个已建立的连接。')` → 本机网络/杀软阻断。
- `ProxyError ... 127.0.0.1:7890 WinError 10061 积极拒绝` → 环境变量里配了 Clash 代理但代理软件没开（2026-12-17）。
- `NameResolutionError ... getaddrinfo failed` → DNS 解析不到 community-api.coinmetrics.io（2026-12-21，通常是瞬时网络抖动）。
判成功不能只看 `===== done`：`===== done` 时也可能 18 个指标全 fetch 失败，
必须同时确认日志里没有 `[fetch] ... 失败` 行，并核对 `raw_metrics` 里 PriceUSD 的最新日期。

## 本机服务（:8000）没有守护 —— 已知缺陷（2026-12-21 发现）
计划任务 `CryptoIndicatorsServer` 只在登录时触发一次，**没有「服务挂了就重启」的守护**：
uvicorn 进程随会话/关机消失后不会自动拉起。2026-12-18 之后服务一直停着，直到 12-21 手动重启。
开机时间 2026-12-15 10:43，期间未重启，所以登录触发也没再发生。
需要时用 PowerShell 手工拉起（不要用 cmd /c，PowerShell 工具会拦）：
`Start-Process <python.exe> -ArgumentList '-m','uvicorn','main:app','--app-dir','backend','--host','127.0.0.1','--port','8000' -WorkingDirectory <root> -WindowStyle Minimized -RedirectStandardOutput logs\server_uvicorn.log -RedirectStandardError logs\server_uvicorn.err.log`
后续应加健康检查守护或改成开机自启。

## 周期叠加统计口径
不做「预测成功概率」——只有 4 个周期、3 个历史配对。已实现的是证伪面板与日线价格严格检验
（`backend/cycle_stats.py`），结论是相关性不显著，不要把噪声包装成预测能力。
