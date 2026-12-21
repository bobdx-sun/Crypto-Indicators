"""
verify_completeness.py — 逐日比对「源端 vs 本地」，确认数据完整且最新。

与 etl.py --check 的区别：--check 只看本地库有没有洞，无法区分
「源端还没发布」和「源端有值但本地抓取失败」。本脚本把源端最近 N 天
的真实数据拉下来逐日比对，只把「源端有值、本地缺失」判为真缺口。

用法：
    python tools/verify_completeness.py                 # btc + eth，最近 30 天
    python tools/verify_completeness.py --asset btc --days 10
    python tools/verify_completeness.py --offline       # 只查本地派生指标，不访问源端

退出码：0 = 完整；1 = 存在真缺口或派生指标断链。
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import database as db  # noqa: E402
import etl  # noqa: E402


def source_series(asset: str, metric: str, start: str, end: str) -> dict[str, float | None]:
    """直接从源端拉一个指标（不写库），返回 {date: value}。"""
    params = {
        "assets": asset,
        "metrics": metric,
        "frequency": etl.FREQUENCY,
        "start_time": start,
        "end_time": end,
        "page_size": etl.PAGE_SIZE,
    }
    out: dict[str, float | None] = {}
    url = etl.API_ROOT
    import requests

    while True:
        resp = requests.get(url, params=params, timeout=60)
        resp.raise_for_status()
        payload = resp.json()
        for item in payload.get("data", []):
            raw = item.get(metric)
            try:
                val = float(raw) if raw is not None else None
            except (TypeError, ValueError):
                val = None
            out[item["time"][:10]] = val
        token = payload.get("next_page_token")
        if not token:
            break
        url = payload.get("next_page_url") or etl.API_ROOT
        params = {} if payload.get("next_page_url") else {**params, "next_page_token": token}
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="源端 vs 本地 完整性校验")
    parser.add_argument("--asset", choices=sorted(etl.ASSET_CONFIG) + ["all"], default="all")
    parser.add_argument("--days", type=int, default=30, help="比对最近 N 天（默认 30）")
    parser.add_argument("--offline", action="store_true", help="不访问源端，只检查本地派生指标")
    args = parser.parse_args()

    end = etl.yesterday_iso()
    start = (datetime.fromisoformat(end).date() - timedelta(days=args.days - 1)).isoformat()
    assets = sorted(etl.ASSET_CONFIG) if args.asset == "all" else [args.asset]

    problems = 0
    for asset in assets:
        cfg = etl.get_asset_config(asset)
        db_path = Path(db.db_path_for(asset))
        print(f"\n{'=' * 26} {asset}（{cfg['label']}） {'=' * 26}")
        print(f"比对区间 {start} ~ {end}")

        conn = sqlite3.connect(db_path)

        # ---- 1. 原子指标：源端 vs 本地 ----
        if not args.offline:
            print("\n[原子指标] 源端有值但本地缺失（真缺口）：")
            found = 0
            for metric in cfg["raw_metrics"]:
                try:
                    src = source_series(asset, metric, start, end)
                except Exception as exc:  # noqa: BLE001
                    print(f"  {metric:32s} 源端请求失败：{exc}")
                    problems += 1
                    time.sleep(etl.MIN_INTERVAL_SEC)
                    continue

                local = {
                    r[0]: r[1]
                    for r in conn.execute(
                        "SELECT date, value FROM raw_metrics "
                        "WHERE metric = ? AND date >= ? AND date <= ?",
                        (metric, start, end),
                    )
                }
                missing = [d for d, v in sorted(src.items()) if v is not None and local.get(d) is None]
                if missing:
                    found += len(missing)
                    problems += len(missing)
                    print(f"  {metric:32s} 缺 {len(missing)} 天：{', '.join(missing)}")
                time.sleep(etl.MIN_INTERVAL_SEC)
            if not found:
                print("  无（源端已发布的数据本地全部到齐）")

            not_published = []
            for metric in cfg["raw_metrics"]:
                last = conn.execute(
                    "SELECT MAX(date) FROM raw_metrics WHERE metric = ? AND value IS NOT NULL",
                    (metric,),
                ).fetchone()[0]
                if last and last < end:
                    not_published.append((metric, last))
            if not_published:
                print(f"\n[源端延迟] 以下指标源端尚未发布 {end}（不算缺口）：")
                for m, last in not_published:
                    print(f"  {m:32s} 本地最后有值 {last}")

        # ---- 2. 派生指标：断链检查 ----
        print("\n[派生指标] 最后有值日期分布：")
        rows = conn.execute(
            "SELECT indicator_id, MAX(date), "
            "       MAX(CASE WHEN value IS NOT NULL THEN date END) "
            "FROM derived_indicators GROUP BY indicator_id ORDER BY 3, 1"
        ).fetchall()
        by_date: dict[str, list[str]] = {}
        broken = []
        for iid, maxd, lastval in rows:
            by_date.setdefault(lastval, []).append(iid)
            if maxd != lastval:
                broken.append((iid, maxd, lastval))
        for d in sorted(by_date, reverse=True):
            print(f"  {d}: {len(by_date[d])} 个")
        if broken:
            print("  !! 表内有日期但值为 NULL（断链）：")
            for iid, maxd, lastval in broken:
                print(f"     {iid:30s} 表内最大 {maxd} / 最后有值 {lastval}")
                problems += 1

        # ---- 3. 快照 NULL ----
        snap = db.get_latest_snapshot(db_path)
        nulls = [r["indicator_id"] for r in snap if r["value"] is None]
        print(f"\n[快照] {len(snap)} 个指标，NULL {len(nulls)} 个"
              + (f"：{', '.join(nulls)}" if nulls else ""))
        problems += len(nulls)

        conn.close()

    print(f"\n{'=' * 60}")
    if problems:
        print(f"发现 {problems} 处问题，需要回补。")
    else:
        print("完整：源端已发布的数据全部到齐，派生指标无断链，快照无 NULL。")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
