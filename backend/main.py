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
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, str(Path(__file__).resolve().parent))

import database as db                                        # noqa: E402
import cycle_overlay as cyc                                  # noqa: E402
import cycle_stats as cstat                                  # noqa: E402
import etl_runner                                            # noqa: E402
from indicators_calc import compute_scores                  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIST = Path(os.environ.get("BTC_FRONTEND_DIST", BASE_DIR / "frontend" / "dist"))

app = FastAPI(
    title="链上指标 API（BTC / ETH）",
    description="数据来源：Coin Metrics Community API。本站不提供任何投资建议。",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# §8 免责声明（每个指标卡片与首页底部必须显示）
DISCLAIMER_CARD = ("⚠️ 本指标仅为历史规律总结，不构成任何投资建议。"
                   "加密货币市场具有高度不确定性，过去的表现不代表未来结果。")
DISCLAIMER_FOOTER = ("数据来源：Coin Metrics Community API。"
                     "本站不提供任何形式的财务建议，所有内容仅供参考学习。交易风险自负。")

# 资产展示信息（前端切换器用）
ASSETS = {
    "btc": {"id": "btc", "symbol": "BTC", "name_cn": "比特币", "name_en": "Bitcoin"},
    "eth": {"id": "eth", "symbol": "ETH", "name_cn": "以太坊", "name_en": "Ethereum"},
}

LAYERS = {
    "L1": {"name": "价格/时间衍生", "desc": "纯粹由价格序列导出的趋势与风险指标"},
    "L2": {"name": "供应/市值", "desc": "总量、增发与稀缺性度量"},
    "L3": {"name": "实现市值族", "desc": "持仓成本与浮盈浮亏，核心底部/顶部判别"},
    "L4": {"name": "矿工族", "desc": "矿工收入、算力与投降信号"},
    "L5": {"name": "交易所流", "desc": "筹码在交易所与链上之间的迁移"},
    "L6": {"name": "网络活动", "desc": "链上使用强度与估值比率"},
}

# ETH 的 L4 语义与 BTC 不同（无矿工，改为验证者/质押与费用），单独给描述
LAYERS_ETH = {
    "L4": {"name": "验证者/费用族", "desc": "质押奖励、手续费与出块节律（ETH 无算力）"},
}


# --------------------------------------------------------------------------
# 工具
# --------------------------------------------------------------------------

def _resolve_asset(asset: str | None) -> str:
    """校验并归一化 asset 查询参数。未知资产返回 400 而不是静默回落。"""
    a = (asset or db.DEFAULT_ASSET).lower()
    if a not in ASSETS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的资产: {asset!r}（可选: {', '.join(ASSETS)}）",
        )
    return a


def _layers_for(asset: str) -> dict:
    """返回该资产的层级说明（ETH 的 L4 描述不同）。"""
    if asset == "eth":
        return {**LAYERS, **LAYERS_ETH}
    return LAYERS


def _clean(v: Any) -> Any:
    """把 NaN / inf 转成 None，保证 JSON 可序列化。"""
    if v is None:
        return None
    if isinstance(v, float) and (np.isnan(v) or np.isinf(v)):
        return None
    return v


def _latest_price(asset: str = db.DEFAULT_ASSET, on_date: str | None = None) -> float | None:
    """
    取资产价格。on_date 指定时取该日价格，
    用于让「价格 vs 实现价格」这类比较落在同一天上
    （Coin Metrics 各字段更新进度不同，最新价可能比 MVRV 早一天）。
    """
    with db.get_conn(db.db_path_for(asset)) as conn:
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


def _latest_values(asset: str = db.DEFAULT_ASSET
                   ) -> tuple[str | None, dict[str, float | None], float | None, float | None]:
    """
    返回 (摘要日期, 各指标最新值, 最新价格, 评分用价格)。
    评分用价格取 realised_price 所在日期的价格，保证同日比较。
    """
    db_path = db.db_path_for(asset)
    snap = db.get_latest_snapshot(db_path)
    # 各指标更新进度不一，取其中最新的日期作为摘要日期
    dates = [r["date"] for r in snap if r.get("date")]
    date = max(dates) if dates else None
    values = {r["indicator_id"]: _clean(r["value"]) for r in snap}
    price = _latest_price(asset)
    rp_date = next((r["date"] for r in snap if r["indicator_id"] == "realised_price"), None)
    score_price = _latest_price(asset, rp_date) if rp_date else price
    return date, values, price, score_price


# --------------------------------------------------------------------------
# 端点
# --------------------------------------------------------------------------

@app.get("/api/health")
def health(asset: str | None = Query(None, description="btc | eth，缺省 btc")) -> dict:
    a = _resolve_asset(asset)
    db_path = db.db_path_for(a)
    runs = db.get_recent_runs(1, db_path)
    return {
        "status": "ok",
        "asset": a,
        "latest_date": db.get_latest_date(db_path),
        "last_etl": runs[0] if runs else None,
        "indicator_count": len(db.list_indicators(db_path)),
        "server_time": datetime.now().isoformat(timespec="seconds"),
    }


@app.get("/api/assets")
def get_assets() -> dict:
    """可用资产列表及其是否已就绪（前端据此决定是否显示切换器）。"""
    items = []
    for aid, meta in ASSETS.items():
        items.append({
            **meta,
            "available": db.asset_has_data(aid),
            "latest_date": db.get_latest_date(db.db_path_for(aid)) if db.asset_has_data(aid) else None,
        })
    return {"count": len(items), "default": db.DEFAULT_ASSET, "assets": items}


@app.get("/api/indicators")
def get_indicators(layer: str | None = Query(None, description="按层级过滤，如 L3"),
                   asset: str | None = Query(None, description="btc | eth，缺省 btc")) -> dict:
    """§6 返回所有指标元数据列表。"""
    a = _resolve_asset(asset)
    db_path = db.db_path_for(a)
    items = db.list_indicators(db_path)
    if layer:
        items = [i for i in items if i["layer"] == layer.upper()]
    return {
        "asset": a,
        "count": len(items),
        "layers": _layers_for(a),
        "disclaimer_card": DISCLAIMER_CARD,
        "disclaimer_footer": DISCLAIMER_FOOTER,
        "indicators": items,
    }


@app.get("/api/indicators/{indicator_id}")
def get_indicator(indicator_id: str,
                  asset: str | None = Query(None, description="btc | eth，缺省 btc")) -> dict:
    a = _resolve_asset(asset)
    meta = db.get_indicator_meta(indicator_id, db.db_path_for(a))
    if not meta:
        raise HTTPException(status_code=404, detail=f"指标不存在: {indicator_id}")
    meta["disclaimer"] = DISCLAIMER_CARD
    meta["asset"] = a
    return meta


@app.get("/api/indicators/{indicator_id}/data")
def get_indicator_data(
    indicator_id: str,
    start_date: str | None = Query(None, description="YYYY-MM-DD"),
    end_date: str | None = Query(None, description="YYYY-MM-DD"),
    frequency: str = Query("daily", description="daily | weekly | monthly"),
    limit: int | None = Query(None, ge=1, le=100000),
    asset: str | None = Query(None, description="btc | eth，缺省 btc"),
) -> dict:
    """§6 单指标时序：{ indicator_id, data: [{date, value, signal_status}] }"""
    a = _resolve_asset(asset)
    db_path = db.db_path_for(a)
    meta = db.get_indicator_meta(indicator_id, db_path)
    if not meta:
        raise HTTPException(status_code=404, detail=f"指标不存在: {indicator_id}")

    rows = db.get_indicator_series(indicator_id, start_date, end_date, db_path)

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
        "asset": a,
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
def get_summary(asset: str | None = Query(None, description="btc | eth，缺省 btc")) -> dict:
    """§6 首页仪表盘：最新一天所有指标值与信号状态。"""
    a = _resolve_asset(asset)
    db_path = db.db_path_for(a)
    snap = db.get_latest_snapshot(db_path)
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

    date, values, price, score_price = _latest_values(a)
    scores = compute_scores({k: v for k, v in values.items() if v is not None}, score_price)

    # 最近一次 ETL 运行（不论成败）。时间带上时区偏移，前端才能按访问者本地时区显示
    # （本机是 +08:00，GitHub Actions 跑导出时是 +00:00）。status 单独给，
    # 前端据此区分「成功」和「失败」，不把失败的那次说成已更新。
    updated_at = None
    updated_status = None
    try:
        last = db.get_last_run(db_path)
        if last:
            ts = last.get("finished_at") or last.get("started_at")
            if ts:
                try:
                    updated_at = datetime.fromisoformat(ts).astimezone().isoformat(timespec="seconds")
                except ValueError:
                    updated_at = ts
            updated_status = last.get("status")
    except Exception:  # noqa: BLE001 - 缺表或旧库都不该让首页 500
        updated_at = None
        updated_status = None

    return {
        "asset": a,
        "asset_info": ASSETS[a],
        "date": date,
        "updated_at": updated_at,
        "updated_status": updated_status,
        "price_usd": price,
        "score_price_usd": score_price,
        "count": len(items),
        "layers": _layers_for(a),
        "bottom_score": scores["bottom"],
        "top_score": scores["top"],
        "disclaimer_card": DISCLAIMER_CARD,
        "disclaimer_footer": DISCLAIMER_FOOTER,
        "indicators": items,
    }


@app.get("/api/bottom-score")
def get_bottom_score(asset: str | None = Query(None, description="btc | eth，缺省 btc")) -> dict:
    """§6 抄底得分（0-4）"""
    a = _resolve_asset(asset)
    date, values, price, score_price = _latest_values(a)
    scores = compute_scores({k: v for k, v in values.items() if v is not None}, score_price)
    return {"asset": a, "date": date, "price_usd": score_price, **scores["bottom"]}


@app.get("/api/top-score")
def get_top_score(asset: str | None = Query(None, description="btc | eth，缺省 btc")) -> dict:
    """§6 逃顶得分（0-4）"""
    a = _resolve_asset(asset)
    date, values, price, score_price = _latest_values(a)
    scores = compute_scores({k: v for k, v in values.items() if v is not None}, score_price)
    return {"asset": a, "date": date, "price_usd": score_price, **scores["top"]}


@app.get("/api/overlays/{indicator_id}")
def get_overlays(indicator_id: str,
                 start_date: str | None = None,
                 end_date: str | None = None,
                 asset: str | None = Query(None, description="btc | eth，缺省 btc")) -> dict:
    """
    §7 允许叠加其他指标（如 价格 + 实现价格）。
    返回与该指标同期的对比序列：价格、实现价格、200周均线、Delta Cap 等。
    """
    a = _resolve_asset(asset)
    db_path = db.db_path_for(a)
    meta = db.get_indicator_meta(indicator_id, db_path)
    if not meta:
        raise HTTPException(status_code=404, detail=f"指标不存在: {indicator_id}")

    # 可叠加的候选（默认与价格同量纲）。幂律回归仅 BTC 有。
    candidates = ["price_usd", "realised_price", "ma_200w", "delta_cap"]
    if a == "btc":
        candidates.append("power_law_support")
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
    with db.get_conn(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    series["price_usd"] = [{"date": r["date"], "value": _clean(r["value"])} for r in rows]

    for cid in candidates[1:]:
        if cid == indicator_id:
            continue
        data = db.get_indicator_series(cid, start_date, end_date, db_path)
        if data:
            series[cid] = [{"date": d["date"], "value": _clean(d["value"])} for d in data]

    sym = ASSETS[a]["symbol"]
    labels = {"price_usd": f"{sym} 价格", "realised_price": "实现价格",
              "ma_200w": "200周均线", "delta_cap": "Delta Cap",
              "power_law_support": "幂律回归中轨"}

    return {
        "asset": a,
        "indicator_id": indicator_id,
        "available": [{"id": k, "label": labels.get(k, k)} for k in series],
        "series": series,
    }


@app.get("/api/etl-runs")
def get_etl_runs(limit: int = Query(14, ge=1, le=90),
                 asset: str | None = Query(None, description="btc | eth，缺省 btc")) -> dict:
    """§9 监控：ETL 运行日志。"""
    a = _resolve_asset(asset)
    return {"asset": a, "runs": db.get_recent_runs(limit, db.db_path_for(a))}


# --------------------------------------------------------------------------
# 手动触发 ETL（页面上的「立即拉取最新数据」按钮）
# --------------------------------------------------------------------------

_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def _require_local(request: Request) -> None:
    """
    ETL 会写本机数据库并发起外网请求，只允许本机触发。
    想在局域网内其他设备上也能点，设置环境变量 ALLOW_REMOTE_ETL=1。
    """
    if os.environ.get("ALLOW_REMOTE_ETL") == "1":
        return
    host = (request.client.host if request.client else "") or ""
    if host not in _LOOPBACK:
        raise HTTPException(status_code=403,
                            detail="手动触发 ETL 仅限本机访问（局域网设备请设置 ALLOW_REMOTE_ETL=1）")


@app.post("/api/etl/run")
def trigger_etl(request: Request,
                mode: str = Query("auto", description="auto | incr | full")) -> dict:
    """后台启动一次 BTC + ETH 的 ETL，立即返回；用 /api/etl/status 轮询结果。"""
    _require_local(request)
    ok, payload = etl_runner.start(mode)
    if not ok:
        # 已有任务在跑：返回 409，前端据此提示「正在运行」
        raise HTTPException(status_code=409, detail=payload.get("error", "已有 ETL 正在运行"))
    return payload


@app.get("/api/etl/status")
def etl_status() -> dict:
    """手动触发的 ETL 进度（running / success / failed，以及每个资产的行数）。"""
    return etl_runner.get_state()


@app.get("/api/cycle-overlay")
def get_cycle_overlay(
    indicator_id: str = Query("mvrv", description="要叠加的指标 id，或 price_index"),
    months_before: int = Query(0, ge=0, le=60,
                               description="锚点前显示多少个月（0 = 与原图一致，只画锚点后）"),
    months_after: int = Query(72, ge=6, le=180, description="锚点后显示多少个月"),
    step: int = Query(3, ge=1, le=30, description="降采样步长（天）"),
    anchor_set: str | None = Query(None, description="锚点集 id，缺省用该资产默认集"),
    asset: str | None = Query(None, description="btc | eth，缺省 btc"),
) -> dict:
    """
    周期叠加（「三线合一」）：把同一指标按「距锚点事件的月数」重新对齐后叠加。

    BTC 锚点为 4 次减半；ETH 无减半机制，默认锚点取 3 次发行骤降事件
    （拜占庭 / 君士坦丁堡 / 合并），降幅与间隔均不规整，仅作相对位置参考。
    ETH 可用 anchor_set=halving 改用 BTC 减半日期作为 X 轴。
    """
    a = _resolve_asset(asset)
    db_path = db.db_path_for(a)
    if not cyc.supports(a):
        raise HTTPException(status_code=400, detail=f"资产 {a} 无周期锚点定义")

    if indicator_id != cyc.PRICE_INDEX_ID:
        meta = db.get_indicator_meta(indicator_id, db_path)
        if not meta:
            raise HTTPException(status_code=404, detail=f"指标不存在: {indicator_id}")

    try:
        result = cyc.build_overlay(a, indicator_id, db_path,
                                   months_before=months_before,
                                   months_after=months_after,
                                   step=step,
                                   anchor_set=anchor_set)
    except KeyError as e:
        raise HTTPException(status_code=400, detail=str(e).strip("'\""))

    result["options"] = cyc.options_for(a, db_path)
    result["anchor_sets"] = cyc.anchor_sets_for(a)
    result["disclaimer"] = DISCLAIMER_CARD
    return result


def _int_list(raw: str | None, default: tuple[int, ...],
              lo: int, hi: int, name: str) -> tuple[int, ...]:
    """解析 "30,60,90" 形式的整数列表，并限制取值范围。"""
    if not raw:
        return default
    out: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            v = int(part)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"{name} 必须是整数列表：{raw!r}")
        if not lo <= v <= hi:
            raise HTTPException(status_code=400,
                                detail=f"{name} 取值需在 {lo}–{hi} 之间：{v}")
        out.append(v)
    if not out:
        return default
    return tuple(dict.fromkeys(out))          # 去重且保持顺序


@app.get("/api/cycle-falsify")
def get_cycle_falsify(
    indicator_id: str = Query("mvrv", description="要检验的指标 id，或 price_index"),
    months_before: int = Query(0, ge=0, le=60),
    months_after: int = Query(72, ge=6, le=180),
    widths: str | None = Query(None, description="窗口宽度（天），逗号分隔，缺省 30,60,90,180,365"),
    n_perm: int = Query(500, ge=50, le=2000, description="循环平移置换次数"),
    anchor_set: str | None = Query(None, description="锚点集 id，缺省用该资产默认集"),
    asset: str | None = Query(None, description="btc | eth，缺省 btc"),
) -> dict:
    """
    证伪面板：对「周期叠加」里看到的相似性做统计检验。

    返回每个窗口宽度下的：
      - 有效样本量（按积分自相关时间折算）
      - 窗口扫描曲线 + 循环平移零分布带 + 扫描最优值的 p 值
      - 时间错位对照（±12 个月）
      - 留一法样本外相关与方向一致率
    目的是防止把噪声当成「预测成功概率」，本接口**不输出任何概率预测**。
    """
    a = _resolve_asset(asset)
    db_path = db.db_path_for(a)
    if not cyc.supports(a):
        raise HTTPException(status_code=400, detail=f"资产 {a} 无周期锚点定义")
    if indicator_id != cyc.PRICE_INDEX_ID:
        meta = db.get_indicator_meta(indicator_id, db_path)
        if not meta:
            raise HTTPException(status_code=404, detail=f"指标不存在: {indicator_id}")

    w = _int_list(widths, cstat.DEFAULT_WIDTHS, 7, 730, "widths")
    try:
        result = cstat.falsify_cached(a, indicator_id, db_path, anchor_set, w,
                                      months_before, months_after, n_perm,
                                      cstat.DEFAULT_SEED)
    except KeyError as e:
        raise HTTPException(status_code=400, detail=str(e).strip("'\""))
    result["disclaimer"] = DISCLAIMER_CARD
    return result


@app.get("/api/price-cycle-test")
def get_price_cycle_test(
    horizons: str | None = Query(None, description="前瞻收益天数，逗号分隔，缺省 30,60,90,180"),
    n_perm: int = Query(1000, ge=50, le=3000, description="锚点平移置换次数"),
    n_surr: int = Query(300, ge=50, le=1000, description="谱检验的 AR(1) 替代序列条数"),
    anchor_set: str | None = Query(None, description="锚点集 id，缺省用该资产默认集"),
    asset: str | None = Query(None, description="btc | eth，缺省 btc"),
) -> dict:
    """
    换用更长的日线价格做严格检验（BTC 自 2010-07 起，约 6000 个交易日）。

      - 安慰剂锚点：按减半对齐是否优于「同样间隔的随机起点」
      - 谱检验：去趋势后是否真有 ~4 年周期
      - 相位 → 前瞻收益：减半后第 X 个月买入是否有可检出的收益优势
    """
    a = _resolve_asset(asset)
    db_path = db.db_path_for(a)
    if not cyc.supports(a):
        raise HTTPException(status_code=400, detail=f"资产 {a} 无周期锚点定义")

    h = _int_list(horizons, cstat.DEFAULT_HORIZONS, 7, 730, "horizons")
    try:
        result = cstat.price_test_cached(a, db_path, anchor_set, h, n_perm, n_surr,
                                         cstat.DEFAULT_SEED)
    except KeyError as e:
        raise HTTPException(status_code=400, detail=str(e).strip("'\""))
    result["disclaimer"] = DISCLAIMER_CARD
    return result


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
            # index.html 里引用的是带哈希的 JS/CSS，改前端后文件名会变。
            # 不让它被缓存，否则浏览器会一直拿旧 index.html 去请求已经不存在的旧 bundle。
            # /assets 下的哈希文件本身可以长期缓存。
            return FileResponse(str(index), headers={"Cache-Control": "no-cache, must-revalidate"})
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

    # 初始化所有已配置资产的表结构（幂等）
    for aid in ASSETS:
        db.init_db(db.db_path_for(aid))
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
