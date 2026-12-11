"""
cycle_overlay.py — 周期叠加图（「三线合一」）

把同一个指标按「距离锚点事件的月数」重新对齐后叠到一张图上，
用来观察不同周期在同一相对位置上的表现是否重复。

锚点事件（按资产，可多套切换）：
  BTC —— 「减半」：4 次减半（区块奖励减半，间隔约 4 年，节奏规整）
  ETH —— 「发行骤降」（默认）：ETH 没有减半机制，取 3 次发行骤降事件作为等价锚点：
         拜占庭（5→3 ETH）、君士坦丁堡（3→2 ETH）、合并（PoW→PoS，发行量降约 90%）。
         三者降幅不同（-40% / -33% / -90%），间隔也不规整
         （2017-10 → 2019-02 仅 16 个月，2019-02 → 2022-09 为 43 个月），
         因此只能看「发行骤降后的相对位置」，不能等同于 BTC 的减半周期。
       —— 「BTC 减半」：借用 BTC 的减半日期作为 X 轴，看 ETH 是否跟随 BTC 的四年周期。
         只保留 2016 / 2020 / 2024 三次 —— ETH 的 MVRV 数据从 2015-08-08 才有，
         2012 年那次减半对 ETH 没有意义。

口径说明：
  - 月数 = (日期 - 锚点日期).days / 30.4375，锚点当日为 0，负数为锚点之前。
  - months_before 默认 0：原图 X 轴从 0 开始，只画锚点之后。锚点前那段是可选的
    （前端有开关），因为 h1 减半前 18 个月里藏着 2011-06-04 的 MVRV 7.74（全历史最高），
    画进去会把 Y 轴撑高、把原图的三条主峰压扁。
  - 窗口统计始终基于**全量日线**计算，且不受 months_before / months_after 影响。
  - 输出给前端的曲线按 step 降采样，但**保留桶内极值**（见 _downsample），
    直接抽点会削掉单日尖峰。
  - price_index 是特殊指标：把价格按锚点当日价格归一化（锚点 = 1）。
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

import database as db

MONTH_DAYS = 30.4375

# --------------------------------------------------------------------------
# 锚点事件定义
# --------------------------------------------------------------------------

CYCLE_ANCHORS: dict[str, dict[str, Any]] = {
    "btc": {
        "default": "halving",
        "sets": {
            "halving": {
                "anchor_name": "减半",
                "anchor_name_en": "Halving",
                "x_axis_label": "距离减半的月数",
                "note": None,
                "events": [
                    {"id": "h1", "date": "2012-11-28", "label": "2012.11.28 减半",
                     "note": "区块奖励 50 → 25 BTC", "block": 210000},
                    {"id": "h2", "date": "2016-07-09", "label": "2016.07.09 减半",
                     "note": "区块奖励 25 → 12.5 BTC", "block": 420000},
                    {"id": "h3", "date": "2020-05-11", "label": "2020.05.11 减半",
                     "note": "区块奖励 12.5 → 6.25 BTC", "block": 630000},
                    {"id": "h4", "date": "2024-04-20", "label": "2024.04.20 减半",
                     "note": "区块奖励 6.25 → 3.125 BTC", "block": 840000},
                ],
            },
        },
    },
    "eth": {
        "default": "issuance",
        "sets": {
            # ETH 自己的事件：三次发行骤降。降幅与间隔都不规整。
            "issuance": {
                "anchor_name": "发行骤降",
                "anchor_name_en": "Issuance Cut",
                "x_axis_label": "距离发行骤降事件的月数",
                "note": ("ETH 没有减半机制。这里的锚点是三次「发行骤降」事件，"
                         "降幅与间隔都不规整（-40% / -33% / -90%；间隔 16 个月与 43 个月），"
                         "因此只能看相对位置，不能等同于 BTC 的四年减半周期。"),
                "events": [
                    {"id": "e1", "date": "2017-10-16", "label": "2017.10.16 拜占庭",
                     "note": "区块奖励 5 → 3 ETH（-40%）", "block": 4370000},
                    {"id": "e2", "date": "2019-02-28", "label": "2019.02.28 君士坦丁堡",
                     "note": "区块奖励 3 → 2 ETH（-33%）", "block": 7280000},
                    {"id": "e3", "date": "2022-09-15", "label": "2022.09.15 合并",
                     "note": "PoW → PoS，发行量降约 90%", "block": 15537394},
                ],
            },
            # 借用 BTC 减半节奏：加密市场周期主要由 BTC 带动，
            # 用同一套时间轴可以看 ETH 是否跟着 BTC 的减半周期走。
            # h1（2012-11-28）被剔除 —— ETH 的 MVRV 数据从 2015-08-08 才有。
            "halving": {
                "anchor_name": "BTC 减半",
                "anchor_name_en": "BTC Halving",
                "x_axis_label": "距离 BTC 减半的月数",
                "note": ("锚点借用 BTC 的减半日期，看 ETH 是否跟随 BTC 的四年周期。"
                         "2012 年那次减半已剔除 —— ETH 的链上数据从 2015-08 才有。"
                         "注意这不代表 ETH 自身有减半机制，X 轴只是借用 BTC 的时间轴。"
                         "另：ETH 最早几天（2015-08）的 MVRV 高达 5–6，因为当时实现市值极小、"
                         "分母不可靠，落在「锚点前 11–12 个月」窗口里只有 2 天样本。"),
                "events": [
                    {"id": "h2", "date": "2016-07-09", "label": "2016.07.09 BTC 减半",
                     "note": "区块奖励 25 → 12.5 BTC", "block": 420000},
                    {"id": "h3", "date": "2020-05-11", "label": "2020.05.11 BTC 减半",
                     "note": "区块奖励 12.5 → 6.25 BTC", "block": 630000},
                    {"id": "h4", "date": "2024-04-20", "label": "2024.04.20 BTC 减半",
                     "note": "区块奖励 6.25 → 3.125 BTC", "block": 840000},
                ],
            },
        },
    },
}

# 各指标的参考线（水平线）。仅作视觉参考，不代表交易信号。
REFERENCE_LINES: dict[str, list[dict[str, Any]]] = {
    "mvrv": [
        {"value": 1.0, "short": "MVRV = 1", "label": "MVRV = 1（价格 = 实现价格）"},
        {"value": 3.0, "short": "MVRV = 3", "label": "MVRV = 3（历史顶部区）"},
    ],
    "mvrv_zscore": [{"value": 0.0, "short": "Z = 0", "label": "MVRV Z-Score = 0"}],
    "nupl": [
        {"value": 0.0, "short": "NUPL = 0", "label": "NUPL = 0（未实现盈亏持平）"},
        {"value": 0.75, "short": "NUPL = 0.75", "label": "NUPL = 0.75（历史顶部区）"},
    ],
    "mayer_multiple": [
        {"value": 1.0, "short": "Mayer = 1", "label": "Mayer = 1（价格 = 200 日均线）"},
    ],
    "price_index": [{"value": 1.0, "short": "锚点 = 1", "label": "锚点日价格 = 1"}],
}

# 推文中的三条断言（仅对 MVRV 有意义）：减半**后** 11–12 个月 > 3、
# 减半后 29–33 个月 < 1、减半后 54–58 个月 > 3。
# pre_11_12 是我们额外加的检验，原图没有这一条。
# expect = above / below 表示窗口内极值应高于 / 低于 threshold。
CYCLE_WINDOWS: list[dict[str, Any]] = [
    {"id": "pre_11_12", "label": "锚点前 11–12 个月（额外检验）", "from": -12, "to": -11,
     "expect": "above", "threshold": 3.0},
    {"id": "post_11_12", "label": "锚点后 11–12 个月", "from": 11, "to": 12,
     "expect": "above", "threshold": 3.0},
    {"id": "post_29_33", "label": "锚点后 29–33 个月", "from": 29, "to": 33,
     "expect": "below", "threshold": 1.0},
    {"id": "post_54_58", "label": "锚点后 54–58 个月", "from": 54, "to": 58,
     "expect": "above", "threshold": 3.0},
]

# 特殊指标：价格按锚点日归一化（不属于 derived_indicators）
PRICE_INDEX_ID = "price_index"

# 可叠加的指标（按资产）。price_index 为特殊项，其余取自 derived_indicators。
OVERLAY_CANDIDATES: dict[str, list[str]] = {
    "btc": ["mvrv", "mvrv_zscore", "nupl", "mayer_multiple", PRICE_INDEX_ID],
    "eth": ["mvrv", "mvrv_zscore", "nupl", "mayer_multiple", PRICE_INDEX_ID],
}


def options_for(asset: str, db_path: Path) -> list[dict[str, Any]]:
    """列出该资产可叠加的指标（只保留库中确有数据的）。"""
    a = (asset or "btc").lower()
    out: list[dict[str, Any]] = []
    for iid in OVERLAY_CANDIDATES.get(a, []):
        if iid == PRICE_INDEX_ID:
            out.append({"id": iid, "name_cn": "价格（锚点日 = 1）", "unit": "x"})
            continue
        meta = db.get_indicator_meta(iid, db_path)
        if not meta:
            continue
        if not db.get_indicator_series(iid, None, None, db_path):
            continue
        out.append({"id": iid, "name_cn": meta["name_cn"], "unit": meta["unit"]})
    return out


def _parse(d: str) -> date:
    return datetime.strptime(d[:10], "%Y-%m-%d").date()


def supports(asset: str) -> bool:
    return (asset or "").lower() in CYCLE_ANCHORS


def anchor_sets_for(asset: str) -> list[dict[str, Any]]:
    """列出该资产可用的锚点集（供前端切换）。"""
    a = (asset or "btc").lower()
    cfg = CYCLE_ANCHORS.get(a)
    if not cfg:
        return []
    return [
        {
            "id": key,
            "anchor_name": s["anchor_name"],
            "x_axis_label": s["x_axis_label"],
            "n_events": len(s["events"]),
            "note": s.get("note"),
            "is_default": key == cfg["default"],
        }
        for key, s in cfg["sets"].items()
    ]


def anchors_for(asset: str, anchor_set: str | None = None) -> dict[str, Any]:
    a = (asset or "btc").lower()
    if a not in CYCLE_ANCHORS:
        raise ValueError(f"资产 {asset!r} 无周期锚点定义")
    cfg = CYCLE_ANCHORS[a]
    key = (anchor_set or cfg["default"]).lower()
    if key not in cfg["sets"]:
        raise KeyError(
            f"资产 {a} 没有锚点集 {anchor_set!r}，可选：{', '.join(cfg['sets'])}"
        )
    return cfg["sets"][key]


# --------------------------------------------------------------------------
# 数据装载
# --------------------------------------------------------------------------

def _load_series(indicator_id: str, db_path: Path) -> list[tuple[date, float]]:
    """取某指标的完整日线（仅非空值），按日期升序。"""
    if indicator_id == PRICE_INDEX_ID:
        with db.get_conn(db_path) as conn:
            rows = conn.execute(
                "SELECT date, value FROM raw_metrics WHERE metric = 'PriceUSD' "
                "AND value IS NOT NULL ORDER BY date"
            ).fetchall()
        return [(_parse(r["date"]), float(r["value"])) for r in rows]

    rows = db.get_indicator_series(indicator_id, None, None, db_path)
    return [(_parse(r["date"]), float(r["value"]))
            for r in rows if r["value"] is not None]


def _normalize_price_index(series: list[tuple[date, float]],
                           anchor: date) -> list[tuple[date, float]]:
    """把价格按锚点日（或锚点后第一个有效日）归一化为 1。"""
    base = next((v for d, v in series if d >= anchor), None)
    if base is None or base <= 0:
        return []
    return [(d, v / base) for d, v in series]


def _downsample(aligned: list[tuple[float, date, float]],
                step: int) -> list[tuple[float, date, float]]:
    """极值保留降采样。

    不能直接用 ``aligned[::step]`` 抽点 —— 单日尖峰会被整段跳过。
    实测 step=3 时：2011-06-04 的 MVRV 7.74 被削成 6.61（-14.6%），
    2017-12-07 的 4.72 被削成 4.24（-10.1%），曲线形状与原图对不上。

    这里按 step 天分桶（桶宽 = step / MONTH_DAYS 个月），每桶保留最高点与最低点，
    再补上全局首尾，保证任何极值都不会丢。
    """
    if step <= 1 or len(aligned) <= 2:
        return list(aligned)

    width = step / MONTH_DAYS
    buckets: dict[int, list[tuple[float, date, float]]] = {}
    for item in aligned:
        buckets.setdefault(int(item[0] // width), []).append(item)

    keep: list[tuple[float, date, float]] = [aligned[0], aligned[-1]]
    for key in sorted(buckets):
        chunk = buckets[key]
        keep.append(max(chunk, key=lambda t: t[2]))
        keep.append(min(chunk, key=lambda t: t[2]))

    seen: set[date] = set()
    out: list[tuple[float, date, float]] = []
    for item in sorted(keep, key=lambda t: t[0]):
        if item[1] in seen:
            continue
        seen.add(item[1])
        out.append(item)
    return out


# --------------------------------------------------------------------------
# 主构建函数
# --------------------------------------------------------------------------

def build_overlay(asset: str,
                  indicator_id: str,
                  db_path: Path,
                  months_before: int = 0,
                  months_after: int = 72,
                  step: int = 1,
                  anchor_set: str | None = None) -> dict[str, Any]:
    """
    构建周期叠加数据。

    返回：
      {
        asset, indicator_id, name_cn, unit, y_axis_label,
        anchor_set, anchor_name, x_axis_label, anchor_note,
        anchors: [{ id, date, label, note, block,
                    months_before_avail, months_after_avail, is_current,
                    points: [{ m, date, value }] }],
        reference_lines: [{ value, label }],
        windows: [{ id, label, from, to, expect, threshold,
                    results: { anchor_id: { n, max, min, met, covered } } }],
        data_range: { start, end },
      }
    """
    cfg = anchors_for(asset, anchor_set)
    series = _load_series(indicator_id, db_path)
    if not series:
        return {
            "asset": asset, "indicator_id": indicator_id,
            "anchor_set": (anchor_set or CYCLE_ANCHORS[(asset or "btc").lower()]["default"]),
            "anchor_name": cfg["anchor_name"], "x_axis_label": cfg["x_axis_label"],
            "anchor_note": cfg.get("note"),
            "anchors": [], "reference_lines": [], "windows": [],
            "data_range": None,
        }

    data_start, data_end = series[0][0], series[-1][0]
    step = max(1, int(step or 1))

    anchors_out: list[dict[str, Any]] = []
    for ev in cfg["events"]:
        anchor_date = _parse(ev["date"])
        # price_index 需要按各自锚点归一化，其余指标直接用原序列
        src = (_normalize_price_index(series, anchor_date)
               if indicator_id == PRICE_INDEX_ID else series)
        if not src:
            continue

        # 全量对齐：窗口统计基于它，不受 months_before / months_after 影响。
        # 否则 months_before=0（对齐原图）时，「锚点前 11–12 个月」会被误判成「数据未覆盖」。
        all_aligned: list[tuple[float, date, float]] = [
            ((d - anchor_date).days / MONTH_DAYS, d, v) for d, v in src
        ]
        if not all_aligned:
            continue

        # 显示范围
        aligned = [x for x in all_aligned
                   if -months_before <= x[0] <= months_after]
        if not aligned:
            continue

        # 窗口统计用全量日线（降采样前）
        stats: dict[str, Any] = {}
        for w in CYCLE_WINDOWS:
            inside = [v for m, _, v in all_aligned if w["from"] <= m <= w["to"]]
            if not inside:
                stats[w["id"]] = {"n": 0, "max": None, "min": None,
                                  "met": None, "covered": False}
                continue
            mx, mn = max(inside), min(inside)
            met = (mx > w["threshold"]) if w["expect"] == "above" else (mn < w["threshold"])
            # 窗口是否被数据完整覆盖（用于区分「未满足」与「数据不足」）
            covered = (w["from"] >= all_aligned[0][0] - 0.5
                       and w["to"] <= all_aligned[-1][0] + 0.5)
            stats[w["id"]] = {
                "n": len(inside),
                "max": round(mx, 4),
                "min": round(mn, 4),
                "met": bool(met),
                "covered": bool(covered),
            }

        # 极值保留降采样（直接抽点会削掉单日尖峰）
        pts = _downsample(aligned, step)

        anchors_out.append({
            "id": ev["id"],
            "date": ev["date"],
            "label": ev["label"],
            "note": ev.get("note"),
            "block": ev.get("block"),
            "months_before_avail": round((anchor_date - data_start).days / MONTH_DAYS, 1),
            "months_after_avail": round((data_end - anchor_date).days / MONTH_DAYS, 1),
            "is_current": anchor_date <= data_end,
            "window_stats": stats,
            "points": [{"m": round(m, 3), "date": d.isoformat(), "value": round(v, 6)}
                       for m, d, v in pts],
        })

    windows_out = []
    if indicator_id == "mvrv":
        for w in CYCLE_WINDOWS:
            windows_out.append({
                **{k: w[k] for k in ("id", "label", "from", "to", "expect", "threshold")},
                "results": {a["id"]: a["window_stats"].get(w["id"]) for a in anchors_out},
            })

    meta = None
    if indicator_id != PRICE_INDEX_ID:
        meta = db.get_indicator_meta(indicator_id, db_path)

    return {
        "asset": asset,
        "indicator_id": indicator_id,
        "name_cn": ("价格（锚点日 = 1）" if indicator_id == PRICE_INDEX_ID
                    else (meta or {}).get("name_cn", indicator_id)),
        "name_en": (None if indicator_id == PRICE_INDEX_ID
                    else (meta or {}).get("name_en")),
        "unit": ("x" if indicator_id == PRICE_INDEX_ID
                 else (meta or {}).get("unit")),
        "y_axis_label": (None if indicator_id == PRICE_INDEX_ID
                         else (meta or {}).get("y_axis_label")),
        "anchor_set": (anchor_set or CYCLE_ANCHORS[(asset or "btc").lower()]["default"]),
        "anchor_name": cfg["anchor_name"],
        "anchor_name_en": cfg["anchor_name_en"],
        "anchor_note": cfg.get("note"),
        "x_axis_label": cfg["x_axis_label"],
        "months_before": months_before,
        "months_after": months_after,
        "anchors": anchors_out,
        "reference_lines": REFERENCE_LINES.get(indicator_id, []),
        "windows": windows_out,
        "data_range": {"start": data_start.isoformat(), "end": data_end.isoformat()},
    }
