"""
main.py — FastAPI API 服务 + 前端静态资源托管

对应规格书 §6 API 设计。

端点：
  GET /api/indicators                         指标元数据列表
  GET /api/indicators/{id}/data               单指标时序（start_date/end_date/frequency）
  GET /api/summary                            最新一天全部指标值与信号（首页仪表盘）
  GET /api/bottom-score                       抄底得分（0-4）
  GET /api/top-score                          逃顶得分（0-4）
  GET /api/overlays/{id}                      叠加序列（如价格 / 实现价格）
  GET /api/health                             健康检查 + ETL 状态
静态：
  /                                          前端 SPA（frontend/dist）
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, str(Path(__file__).resolve().parent))

import database as db                                        # noqa: E402
from indicators_calc import compute_scores                  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIST = Path(os.environ.get("BTC_FRONTEND_DIST", BASE_DIR / "frontend" / "dist"))

app = FastAPI(
    title="比特币链上指标 API",
    description="数据来源：Coin Metrics Community API。本站不提供任何投资建议。",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)

# §8 免责声明（每个指标卡片与首页底部必须显示）
DISCLAIMER_CARD = ("⚠️ 本指标仅为历史规律总结，不构成任何投资建议。"
                   "加密货币市场具有高度不确定性，过去的表现不代表未来结果。")
DISCLAIMER_FOOTER = ("数据来源：Coin Metrics Community API。"
                     "本站不提供任何形式的财务建议，所有内容仅供参考学习。交易风险自负。")

LAYERS = {
    "L1": {"name": "价格/时间衍生", "desc": "纯粹由价格序列导出的趋势与风险指标"},
    "L2": {"name": "供应/市值", "desc": "总量、增发与稀缺性度量"},
    "L3": {"name": "实现市值族", "desc": "持仓成本与浮盈浮亏，核心底部/顶部判别"},
    "L4": {"name": "矿工族", "desc": "矿工收入、算力与投降信号"},
    "L5": {"name": "交易所流", "desc": "筹码在交易所与链上之间的迁移"},
    "L6": {"name": "网络活动", "desc": "链上使用强度与估值比率"},
}


# --------------------------------------------------------------------------
# 工具
# --------------------------------------------------------------------------

def _clean(v: Any) -> Any:
    """把 NaN / inf 转成 None，保证 JSON 可序列化。"""
    if v is None:
        return None
    if isinstance(v, float) and (np.isnan(v) or np.isinf(v)):
        return None
    return v


def _latest_price(on_date: str | None = None) -> float | None:
    """
    取 BTC 价格。on_date 指定时取该日价格，
    用于让「价格 vs 实现价格」这类比较落在同一天上
    （Coin Metrics 各字段更新进度不同，最新价可能比 MVRV 早一天）。
    """
    with db.get_conn() as conn:
        if on_date:
            row = conn.execute(
                "SELECT value FROM raw_metrics WHERE metric = 'PriceUSD' AND date = ?",
                (on_date,),
            ).fetchone()
            if row and row["value"] is not None:
                return _clean(row["value"])
        row = conn.execute(
            "SELECT value FROM raw_metrics WHERE metric = 'PriceUSD' "
            "ORDER BY date DESC LIMIT 1"
        ).fetchone()
    return _clean(row["value"]) if row else None


def _latest_values() -> tuple[str | None, dict[str, float | None], float | None, float | None]:
    """
    返回 (摘要日期, 各指标最新值, 最新价格, 评分用价格)。
    评分用价格取 realised_price 所在日期的价格，保证同日比较。
    """
    snap = db.get_latest_snapshot()
    # 各指标更新进度不一，取其中最新的日期作为摘要日期
    dates = [r["date"] for r in snap if r.get("date")]
    date = max(dates) if dates else None
    values = {r["indicator_id"]: _clean(r["value"]) for r in snap}
    price = _latest_price()
    rp_date = next((r["date"] for r in snap if r["indicator_id"] == "realised_price"), None)
    score_price = _latest_price(rp_date) if rp_date else price
    return date, values, price, score_price


# --------------------------------------------------------------------------
# 端点
# --------------------------------------------------------------------------

@app.get("/api/health")
def health() -> dict:
    runs = db.get_recent_runs(1)
    return {
        "status": "ok",
        "latest_date": db.get_latest_date(),
        "last_etl": runs[0] if runs else None,
        "indicator_count": len(db.list_indicators()),
        "server_time": datetime.now().isoformat(timespec="seconds"),
    }


@app.get("/api/indicators")
def get_indicators(layer: str | None = Query(None, description="按层级过滤，如 L3")) -> dict:
    """§6 返回所有指标元数据列表。"""
    items = db.list_indicators()
    if layer:
        items = [i for i in items if i["layer"] == layer.upper()]
    return {
        "count": len(items),
        "layers": LAYERS,
        "disclaimer_card": DISCLAIMER_CARD,
        "disclaimer_footer": DISCLAIMER_FOOTER,
        "indicators": items,
    }


@app.get("/api/indicators/{indicator_id}")
def get_indicator(indicator_id: str) -> dict:
    meta = db.get_indicator_meta(indicator_id)
    if not meta:
        raise HTTPException(status_code=404, detail=f"指标不存在: {indicator_id}")
    meta["disclaimer"] = DISCLAIMER_CARD
    return meta


@app.get("/api/indicators/{indicator_id}/data")
def get_indicator_data(
    indicator_id: str,
    start_date: str | None = Query(None, description="YYYY-MM-DD"),
    end_date: str | None = Query(None, description="YYYY-MM-DD"),
    frequency: str = Query("daily", description="daily | weekly | monthly"),
    limit: int | None = Query(None, ge=1, le=100000),
) -> dict:
    """§6 单指标时序：{ indicator_id, data: [{date, value, signal_status}] }"""
    meta = db.get_indicator_meta(indicator_id)
    if not meta:
        raise HTTPException(status_code=404, detail=f"指标不存在: {indicator_id}")

    rows = db.get_indicator_series(indicator_id, start_date, end_date)

    if frequency in ("weekly", "monthly"):
        rule = "W-SUN" if frequency == "weekly" else "ME"
        import pandas as pd
        if rows:
            s = pd.DataFrame(rows)
            s["date"] = pd.to_datetime(s["date"])
            s = s.set_index("date")
            agg = s["value"].resample(rule).last()
            sig = s["signal_status"].resample(rule).last()
            rows = [{"date": idx.strftime("%Y-%m-%d"),
                     "value": _clean(val) if pd.notna(val) else None,
                     "signal_status": (None if pd.isna(sv) else sv)}
                    for idx, val, sv in zip(agg.index, agg.values, sig.values)]
        else:
            rows = []

    if limit:
        rows = rows[-limit:]

    return {
        "indicator_id": indicator_id,
        "name_cn": meta["name_cn"],
        "name_en": meta["name_en"],
        "unit": meta["unit"],
        "y_axis_label": meta["y_axis_label"],
        "chart_type": meta["chart_type"],
        "frequency": frequency,
        "count": len(rows),
        "data": rows,
    }


@app.get("/api/summary")
def get_summary() -> dict:
    """§6 首页仪表盘：最新一天所有指标值与信号状态。"""
    snap = db.get_latest_snapshot()
    items = []
    for r in snap:
        try:
            deps = json.loads(r.get("deps") or "[]")
        except (TypeError, json.JSONDecodeError):
            deps = []
        items.append({
            "indicator_id": r["indicator_id"],
            "name_cn": r["name_cn"],
            "name_en": r["name_en"],
            "layer": r["layer"],
            "unit": r["unit"],
            "chart_type": r["chart_type"],
            "y_axis_label": r["y_axis_label"],
            "formula": r.get("formula"),
            "deps": deps,
            "value": _clean(r["value"]),
            "signal_status": r["signal_status"],
            "signal_buy": r["signal_buy"],
            "signal_sell": r["signal_sell"],
            "caveat": r["caveat"],
            "history_note": r["history_note"],
            "extra_warn": r["extra_warn"],
            "date": r["date"],
            "display_order": r["display_order"],
        })

    date, values, price, score_price = _latest_values()
    scores = compute_scores({k: v for k, v in values.items() if v is not None}, score_price)

    return {
        "date": date,
        "price_usd": price,
        "score_price_usd": score_price,
        "count": len(items),
        "layers": LAYERS,
        "bottom_score": scores["bottom"],
        "top_score": scores["top"],
        "disclaimer_card": DISCLAIMER_CARD,
        "disclaimer_footer": DISCLAIMER_FOOTER,
        "indicators": items,
    }


@app.get("/api/bottom-score")
def get_bottom_score() -> dict:
    """§6 抄底得分（0-4）"""
    date, values, price, score_price = _latest_values()
    scores = compute_scores({k: v for k, v in values.items() if v is not None}, score_price)
    return {"date": date, "price_usd": score_price, **scores["bottom"]}


@app.get("/api/top-score")
def get_top_score() -> dict:
    """§6 逃顶得分（0-4）"""
    date, values, price, score_price = _latest_values()
    scores = compute_scores({k: v for k, v in values.items() if v is not None}, score_price)
    return {"date": date, "price_usd": score_price, **scores["top"]}


@app.get("/api/overlays/{indicator_id}")
def get_overlays(indicator_id: str,
                 start_date: str | None = None,
                 end_date: str | None = None) -> dict:
    """
    §7 允许叠加其他指标（如 价格 + 实现价格）。
    返回与该指标同期的对比序列：价格、实现价格、200周均线、Delta Cap 等。
    """
    meta = db.get_indicator_meta(indicator_id)
    if not meta:
        raise HTTPException(status_code=404, detail=f"指标不存在: {indicator_id}")

    # 可叠加的候选（默认与价格同量纲）
    candidates = ["price_usd", "realised_price", "ma_200w", "delta_cap", "power_law_support"]
    series: dict[str, Any] = {}

    # 价格来自 raw_metrics
    sql = "SELECT date, value FROM raw_metrics WHERE metric = 'PriceUSD'"
    params: list[Any] = []
    if start_date:
        sql += " AND date >= ?"
        params.append(start_date)
    if end_date:
        sql += " AND date <= ?"
        params.append(end_date)
    sql += " ORDER BY date"
    with db.get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    series["price_usd"] = [{"date": r["date"], "value": _clean(r["value"])} for r in rows]

    for cid in candidates[1:]:
        if cid == indicator_id:
            continue
        data = db.get_indicator_series(cid, start_date, end_date)
        if data:
            series[cid] = [{"date": d["date"], "value": _clean(d["value"])} for d in data]

    labels = {"price_usd": "BTC 价格", "realised_price": "实现价格",
              "ma_200w": "200周均线", "delta_cap": "Delta Cap",
              "power_law_support": "幂律回归中轨"}

    return {
        "indicator_id": indicator_id,
        "available": [{"id": k, "label": labels.get(k, k)} for k in series],
        "series": series,
    }


@app.get("/api/etl-runs")
def get_etl_runs(limit: int = Query(14, ge=1, le=90)) -> dict:
    """§9 监控：ETL 运行日志。"""
    return {"runs": db.get_recent_runs(limit)}


# --------------------------------------------------------------------------
# 静态前端托管
# --------------------------------------------------------------------------

if FRONTEND_DIST.exists():
    assets = FRONTEND_DIST / "assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API 路径不存在")
        target = FRONTEND_DIST / full_path
        if full_path and target.is_file():
            return FileResponse(str(target))
        index = FRONTEND_DIST / "index.html"
        if index.is_file():
            return FileResponse(str(index))
        return JSONResponse({"message": "前端尚未构建，请运行 cd frontend && npm run build"},
                            status_code=503)
else:
    @app.get("/", include_in_schema=False)
    def root_placeholder() -> dict:
        return {
            "message": "后端运行中。前端尚未构建：cd frontend && npm install && npm run build",
            "docs": "/docs",
            "api": "/api/summary",
        }


if __name__ == "__main__":
    import uvicorn

    db.init_db()
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
