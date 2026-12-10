"""
etl.py — 数据管道：Coin Metrics 拉取 + 派生指标计算

对应规格书 §5 数据管道（ETL）流程。

用法：
    python backend/etl.py                 # 自动判断：库空则全量，否则增量
    python backend/etl.py --mode full     # 强制全量重拉（重写派生指标）
    python backend/etl.py --mode incr     # 强制增量
    python backend/etl.py --recalc-only   # 不拉数据，只重算派生指标
    python backend/etl.py --check         # 只做数据完整性检查

错误处理（§5.3）：
  - 网络失败重试 3 次，间隔 10 秒
  - 429 限流等待 6 秒后重试（社区版：单 IP 每 6 秒 10 次请求）
  - 原子值缺失保留 NULL，派生指标同样保持 NULL
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

# 允许 `python backend/etl.py` 与 `python -m backend.etl` 两种运行方式
sys.path.insert(0, str(Path(__file__).resolve().parent))

import database as db                      # noqa: E402
from indicators_calc import (              # noqa: E402
    build_signal_context,
    calculators_for,
    compute_all,
    judge_signal,
    set_current_asset,
)

# --------------------------------------------------------------------------
# 数据源配置（§2）
# --------------------------------------------------------------------------

API_ROOT = "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
ASSET = "btc"
FREQUENCY = "1d"
PAGE_SIZE = 10000            # §5.1 分页：每次最多 10000 行
MIN_INTERVAL_SEC = 0.65      # 主动限速：约 9 次/6 秒，安全低于 10 次/6 秒
RETRY_MAX = 3                # §5.3
RETRY_SLEEP = 10             # §5.3
RATE_LIMIT_SLEEP = 6         # §5.3 429 处理

# §2 必须拉取的原子指标（18 个）
RAW_METRICS: dict[str, str] = {
    "PriceUSD": "2010-07-18",
    "CapMrktCurUSD": "2010-07-18",
    "CapMVRVCur": "2010-07-18",
    "IssTotUSD": "2010-07-18",
    "SplyCur": "2009-01-03",
    "SplyExNtv": "2011-04-24",
    "FlowInExNtv": "2011-04-24",
    "FlowOutExNtv": "2011-04-24",
    "FlowInExUSD": "2011-04-24",
    "FlowOutExUSD": "2011-04-24",
    "AdrActCnt": "2009-01-03",
    "AdrBalCnt": "2009-01-03",
    "TxCnt": "2009-01-03",
    "TxTfrCnt": "2009-01-03",
    "volume_reported_spot_usd_1d": "2010-07-18",
    "FeeTotNtv": "2009-01-03",
    "HashRate": "2009-01-09",
    "IssTotNtv": "2009-01-09",
}

# --------------------------------------------------------------------------
# 多资产配置（BTC / ETH）
# --------------------------------------------------------------------------
# 每个资产：原子指标 -> 该资产在 Coin Metrics 上的最早可得日期。
# 起始日期经实测确认（ETH 多数字段 2015-07-30 起，价格/MVRV/交易所流 2015-08-08 起）。
# ETH 不拉 HashRate —— 2022-09-15 合并转 PoS 后已无算力概念，社区版该字段为空。

ASSET_CONFIG: dict[str, dict] = {
    "btc": {
        "asset": "btc",
        "label": "比特币",
        "raw_metrics": RAW_METRICS,
        "indicators_json": "indicators.json",
    },
    "eth": {
        "asset": "eth",
        "label": "以太坊",
        "raw_metrics": {
            "PriceUSD": "2015-08-08",
            "CapMrktCurUSD": "2015-08-08",
            "CapMVRVCur": "2015-08-08",
            "IssTotUSD": "2015-08-08",
            "SplyCur": "2015-07-30",
            "SplyExNtv": "2015-08-08",
            "FlowInExNtv": "2015-08-08",
            "FlowOutExNtv": "2015-08-08",
            "FlowInExUSD": "2015-08-08",
            "FlowOutExUSD": "2015-08-08",
            "AdrActCnt": "2015-07-30",
            "AdrBalCnt": "2015-07-30",
            "TxCnt": "2015-07-30",
            "TxTfrCnt": "2015-07-30",
            "volume_reported_spot_usd_1d": "2015-08-08",
            "FeeTotNtv": "2015-07-30",
            "IssTotNtv": "2015-07-30",
            # ETH 专属：每日区块数（用于区块间隔、合并前后网络节律对比）
            "BlkCnt": "2015-07-30",
        },
        "indicators_json": "indicators_eth.json",
    },
}

HERE = Path(__file__).resolve().parent
INDICATORS_JSON = HERE / "indicators.json"


def get_asset_config(asset: str) -> dict:
    """取资产配置；未知资产直接报错而不是静默回落到 BTC。"""
    a = (asset or "btc").lower()
    if a not in ASSET_CONFIG:
        raise SystemExit(f"不支持的资产: {asset!r}（可选: {', '.join(ASSET_CONFIG)}）")
    return ASSET_CONFIG[a]


# --------------------------------------------------------------------------
# HTTP 拉取
# --------------------------------------------------------------------------

class Fetcher:
    """带限速与重试的 API 客户端。"""

    def __init__(self, asset: str = "btc") -> None:
        self.asset = asset
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})
        self._last_req = 0.0
        self.rows_fetched = 0
        self.request_count = 0

    def _throttle(self) -> None:
        elapsed = time.time() - self._last_req
        if elapsed < MIN_INTERVAL_SEC:
            time.sleep(MIN_INTERVAL_SEC - elapsed)
        self._last_req = time.time()

    def get(self, url: str, params: dict) -> dict:
        """单次 GET，含重试与 429 处理。"""
        last_err: Exception | None = None
        for attempt in range(1, RETRY_MAX + 1):
            self._throttle()
            try:
                self.request_count += 1
                resp = self.session.get(url, params=params, timeout=60)
                if resp.status_code == 429:
                    print(f"    [429] 触发限流，等待 {RATE_LIMIT_SLEEP}s 后重试（{attempt}/{RETRY_MAX}）")
                    time.sleep(RATE_LIMIT_SLEEP)
                    continue
                resp.raise_for_status()
                return resp.json()
            except (requests.RequestException, ValueError) as exc:
                last_err = exc
                print(f"    [retry] 第 {attempt}/{RETRY_MAX} 次失败: {type(exc).__name__}: {exc}")
                if attempt < RETRY_MAX:
                    time.sleep(RETRY_SLEEP)
        raise RuntimeError(f"请求失败（已重试 {RETRY_MAX} 次）: {last_err}")

    def fetch_metric(self, metric: str, start_time: str, end_time: str) -> list[tuple[str, str, float | None]]:
        """
        分页拉取单个原子指标。
        返回 [(date_iso, metric, value), ...]，值缺失写 None。
        """
        rows: list[tuple[str, str, float | None]] = []
        params = {
            "assets": self.asset,
            "metrics": metric,
            "frequency": FREQUENCY,
            "start_time": start_time,
            "end_time": end_time,
            "page_size": PAGE_SIZE,
        }
        url = API_ROOT
        while True:
            payload = self.get(url, params)
            for item in payload.get("data", []):
                date_str = item["time"][:10]          # 2026-12-08T00:00:00Z -> 2026-12-08
                raw = item.get(metric)
                try:
                    val = float(raw) if raw is not None else None
                except (TypeError, ValueError):
                    val = None
                rows.append((date_str, metric, val))
            token = payload.get("next_page_token")
            if not token:
                break
            # 后续页改用 next_page_url（已含 token），避免参数重复
            url = payload.get("next_page_url") or API_ROOT
            params = {} if payload.get("next_page_url") else {**params, "next_page_token": token}
        self.rows_fetched += len(rows)
        return rows


# --------------------------------------------------------------------------
# ETL 步骤
# --------------------------------------------------------------------------

def yesterday_iso() -> str:
    """§2 首次全量：end_time 设为 today - 1day。"""
    return (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()


def load_meta(cfg: dict, db_path: Path) -> list[dict]:
    """按资产载入对应的指标元数据文件并同步进该资产的库。"""
    path = HERE / cfg["indicators_json"]
    meta = json.loads(path.read_text(encoding="utf-8"))
    db.sync_indicators_meta(meta, db_path)
    print(f"[meta] 已同步 {len(meta)} 个指标元数据（{cfg['label']}，{path.name}）")
    return meta


def fetch_raw(fetcher: Fetcher, cfg: dict, mode: str, max_date: str | None,
              db_path: Path) -> int:
    """拉取原子指标并写入 raw_metrics，返回写入行数。"""
    end_time = yesterday_iso()
    written = 0
    for metric, earliest in cfg["raw_metrics"].items():
        if mode == "full" or not max_date:
            start_time = earliest
            tag = "全量"
        else:
            # §5.2 增量：从最新日期+1天开始；若已是昨天则跳过
            nxt = (datetime.fromisoformat(max_date) + timedelta(days=1)).date()
            if nxt.isoformat() > end_time:
                print(f"[fetch] {metric:32s} 已是最新（{max_date}），跳过")
                continue
            start_time = nxt.isoformat()
            tag = f"增量 {start_time} ~ {end_time}"

        t0 = time.time()
        try:
            rows = fetcher.fetch_metric(metric, start_time, end_time)
        except RuntimeError as exc:
            print(f"[fetch] {metric:32s} 失败：{exc}")
            continue
        n = db.upsert_raw_metrics(rows, db_path)
        written += n
        print(f"[fetch] {metric:32s} {tag:32s} {n:>6,} 行  ({time.time()-t0:.1f}s)")
    return written


def recalc_derived(asset: str, db_path: Path) -> int:
    """§5.1-3：计算全部派生指标并写入 derived_indicators。"""
    print("\n[calc] 载入原子指标宽表 ...")
    wide = db.load_raw_dataframe(db_path)
    if wide.empty:
        print("[calc] 无原子数据，跳过")
        return 0

    print(f"[calc] 宽表 {len(wide):,} 行 × {wide.shape[1]} 列 "
          f"({wide.index.min().date()} ~ {wide.index.max().date()})")

    calculators = calculators_for(asset)
    # 平均市值/幂律回归的起点依赖资产，必须在计算前切换
    set_current_asset(asset)
    series_map = compute_all(wide, calculators, asset)
    ctx = build_signal_context(wide, asset)

    # 上下文按日期取标量，供 judge_signal 使用
    ctx_records = ctx.to_dict("index")

    total = 0
    for iid in calculators:
        s = series_map.get(iid)
        if s is None:
            continue
        records = []
        for ts, val in s.items():
            if pd.isna(val):
                v = None
            else:
                v = float(val)
            sig = judge_signal(iid, v, ctx_records.get(ts, {}), asset)
            records.append((ts.strftime("%Y-%m-%d"), v, sig))
        # 仅保留有值的日期，减少存储（缺失即 NULL，可按需补）
        records = [r for r in records if r[1] is not None or r[2] is not None]
        n = db.replace_derived(iid, records, db_path)
        total += n
        non_null = sum(1 for r in records if r[1] is not None)
        print(f"[calc] {iid:28s} {non_null:>6,} 个有效点")
    return total


def run_check(asset: str, cfg: dict, db_path: Path) -> None:
    """数据完整性检查（§9 监控 / §11.4 数据校验）。"""
    print(f"\n=== 数据完整性检查（{cfg['label']} / {asset}）===")
    wide = db.load_raw_dataframe(db_path)
    if wide.empty:
        print("raw_metrics 为空")
        return
    print(f"原子指标日期范围: {wide.index.min().date()} ~ {wide.index.max().date()}")
    for m in cfg["raw_metrics"]:
        if m not in wide.columns:
            print(f"  {m:32s} 缺失列")
            continue
        col = wide[m]
        last_valid = col.last_valid_index()
        print(f"  {m:32s} 有效 {col.notna().sum():>6,} 天  最后有效 {(last_valid.date() if last_valid is not None else '—')}")

    latest = db.get_latest_date(db_path)
    print(f"\n派生指标最新日期: {latest}")
    snap = db.get_latest_snapshot(db_path)
    key = {"realised_price", "mvrv", "mvrv_zscore", "nupl", "puell_multiple", "nvt_signal"}
    print("\n核心指标最新值（§11.4 与公开数据对照）：")
    for row in snap:
        if row["indicator_id"] in key:
            v = row["value"]
            print(f"  {row['indicator_id']:22s} {('%.4f' % v) if v is not None else 'NULL':>16s}  "
                  f"信号={row['signal_status']}")


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="链上指标 ETL（BTC / ETH）")
    parser.add_argument("--asset", choices=sorted(ASSET_CONFIG), default="btc",
                        help="资产：btc（默认）或 eth")
    parser.add_argument("--mode", choices=["auto", "full", "incr"], default="auto")
    parser.add_argument("--recalc-only", action="store_true", help="不拉数据，仅重算派生指标")
    parser.add_argument("--check", action="store_true", help="仅做数据完整性检查")
    args = parser.parse_args()

    asset = args.asset
    cfg = get_asset_config(asset)
    db_path = db.db_path_for(asset)

    print(f"[etl] 资产={asset}（{cfg['label']}）  数据库={db_path}")
    db.init_db(db_path)
    meta = load_meta(cfg, db_path)

    if args.check:
        run_check(asset, cfg, db_path)
        return 0

    max_date = db.get_max_raw_date(db_path)
    mode = args.mode
    if mode == "auto":
        mode = "full" if not max_date else "incr"
    print(f"[etl] 模式={mode}  当前最新原子日期={max_date}  目标={yesterday_iso()}")

    run_id = db.log_etl_start(mode, db_path)
    t0 = time.time()
    fetched = 0
    written = 0
    status = "success"
    message = None
    try:
        if not args.recalc_only:
            fetcher = Fetcher(asset)
            written = fetch_raw(fetcher, cfg, mode, max_date, db_path)
            fetched = fetcher.rows_fetched
        derived_rows = recalc_derived(asset, db_path)
        print(f"\n[etl] 派生指标写入 {derived_rows:,} 行")
    except Exception as exc:  # noqa: BLE001
        status = "failed"
        message = f"{type(exc).__name__}: {exc}"
        print(f"\n[etl] 失败：{message}")
        raise
    finally:
        db.log_etl_finish(run_id, status=status, rows_fetched=fetched,
                          rows_written=written, duration_sec=time.time() - t0,
                          message=message, db_path=db_path)
        print(f"[etl] 完成，用时 {time.time()-t0:.1f}s，"
              f"拉取 {fetched:,} 行，写入原子 {written:,} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
