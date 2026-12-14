"""
export_static.py — 把 API 响应导出成静态 JSON（GitHub Pages 部署用）

背景：线上静态站没有后端。所有接口响应在构建期预先算好、写成文件，
前端在静态模式下直接读这些文件（见 frontend/src/api.js 的 STATIC 分支）。

用法：
    python backend/export_static.py                 # 导出到 frontend/public/api
    python backend/export_static.py --out DIR
    python backend/export_static.py --assets btc    # 只导一个资产
    python backend/export_static.py --skip-stats    # 跳过两个统计检验（快很多）

设计要点：
  * 直接调用 main.py 里的端点函数，不重新实现一遍，保证静态数据与 API 完全一致；
  * 参数组合与前端实际会发的一致（见下方常量），前端不需要做参数改写；
  * 指标时序导出**全量日线**，日期过滤交给前端做（详情页只有 180d / 3y / 全部 三档）；
  * overlays 按资产只导一份候选序列（而不是每个指标一份），体积从 ~38 MB 降到 ~1 MB。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import main as api                                    # noqa: E402
import cycle_overlay as cyc                           # noqa: E402

DEFAULT_OUT = Path(__file__).resolve().parent.parent / "frontend" / "public" / "api"

# ---- 必须与前端实际发送的参数保持一致 -------------------------------------
# CycleOverlayPanel.jsx：monthsBefore = showBefore ? 18 : 0，after 取 RANGES，step 固定 3
MONTHS_BEFORE = (0, 18)
MONTHS_AFTER = (36, 48, 72)
STEP = 3
# CycleStatsPanel.jsx 用 api.js 的默认值：n_perm=500 / 1000，n_surr=300，widths/horizons 缺省
N_PERM_FALSIFY = 500
N_PERM_PRICE = 1000
N_SURR_PRICE = 300

# overlays 候选（与 main.get_overlays 保持一致，仅用于挑一个「不会撞名」的指标来取全量序列）
OVERLAY_CANDIDATES = {"price_usd", "realised_price", "ma_200w", "delta_cap", "power_law_support"}


def _default(o: Any) -> Any:
    """json.dumps 的兜底：numpy 标量、日期、路径。"""
    try:
        import numpy as np
    except ImportError:                                   # pragma: no cover
        np = None
    if np is not None:
        if isinstance(o, np.floating):
            return float(o)
        if isinstance(o, np.integer):
            return int(o)
        if isinstance(o, np.bool_):
            return bool(o)
        if isinstance(o, np.ndarray):
            return o.tolist()
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    if isinstance(o, Path):
        return str(o)
    raise TypeError(f"无法序列化 {type(o)!r}")


class Exporter:
    def __init__(self, out: Path) -> None:
        self.out = out
        self.files = 0
        self.bytes = 0
        self.t0 = time.time()

    def write(self, rel: str, obj: Any) -> None:
        path = self.out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=_default)
        path.write_text(text, encoding="utf-8")
        self.files += 1
        self.bytes += len(text.encode("utf-8"))

    def log(self, msg: str) -> None:
        print(f"[export {time.time() - self.t0:6.1f}s] {msg}", flush=True)


def export_asset(ex: Exporter, a: str, skip_stats: bool) -> None:
    ex.log(f"=== {a} ===")

    # 1. 指标元数据 + 全量日线
    ind = api.get_indicators(layer=None, asset=a)
    ex.write(f"{a}/indicators.json", ind)
    ids = [i["indicator_id"] for i in ind["indicators"]]
    ex.log(f"  {len(ids)} 个指标")

    for iid in ids:
        ex.write(f"{a}/indicators/{iid}.json", api.get_indicator(iid, asset=a))
        ex.write(f"{a}/indicators/{iid}/data.json",
                 api.get_indicator_data(iid, start_date=None, end_date=None,
                                       frequency="daily", limit=None, asset=a))
    ex.log(f"  指标时序导出完成（{len(ids)} 份）")

    # 2. overlays：挑一个不在候选里的指标，取回全部候选序列，只存一份
    probe = next((i for i in ids if i not in OVERLAY_CANDIDATES), ids[0])
    ov = api.get_overlays(probe, start_date=None, end_date=None, asset=a)
    ex.write(f"{a}/overlays.json", {
        "asset": a,
        "probe_indicator_id": probe,
        "available": ov["available"],
        "series": ov["series"],
    })
    ex.log(f"  overlays：{len(ov['series'])} 条候选序列（探测指标 {probe}）")

    # 3. 小接口
    ex.write(f"{a}/summary.json", api.get_summary(asset=a))
    ex.write(f"{a}/bottom-score.json", api.get_bottom_score(asset=a))
    ex.write(f"{a}/top-score.json", api.get_top_score(asset=a))
    ex.write(f"{a}/health.json", api.health(asset=a))
    ex.write(f"{a}/etl-runs.json", api.get_etl_runs(limit=14, asset=a))

    # 4. 周期叠加 + 统计检验
    if not cyc.supports(a):
        ex.log("  无周期锚点定义，跳过周期部分")
        return

    db_path = api.db.db_path_for(a)
    options = cyc.options_for(a, db_path)
    sets = cyc.anchor_sets_for(a)
    default_set = next((s["id"] for s in sets if s.get("is_default")), sets[0]["id"] if sets else None)

    ex.write(f"{a}/cycle-meta.json", {
        "asset": a,
        "default_anchor_set": default_set,
        "anchor_sets": sets,
        "options": options,
        "months_before": list(MONTHS_BEFORE),
        "months_after": list(MONTHS_AFTER),
        "step": STEP,
        "stats_exported": not skip_stats,
    })

    n_overlay = n_falsify = 0
    for opt in options:
        iid = opt["id"]
        for s in sets:
            for mb in MONTHS_BEFORE:
                for ma in MONTHS_AFTER:
                    rel = f"{iid}__{s['id']}__{mb}__{ma}.json"
                    ex.write(f"{a}/cycle-overlay/{rel}",
                             api.get_cycle_overlay(indicator_id=iid, months_before=mb,
                                                   months_after=ma, step=STEP,
                                                   anchor_set=s["id"], asset=a))
                    n_overlay += 1
                    if skip_stats:
                        continue
                    ex.write(f"{a}/cycle-falsify/{rel}",
                             api.get_cycle_falsify(indicator_id=iid, months_before=mb,
                                                   months_after=ma, widths=None,
                                                   n_perm=N_PERM_FALSIFY,
                                                   anchor_set=s["id"], asset=a))
                    n_falsify += 1
        ex.log(f"  周期 {iid}：叠加 {n_overlay} / 证伪 {n_falsify}（累计）")

    if not skip_stats:
        for s in sets:
            ex.write(f"{a}/price-cycle-test/{s['id']}.json",
                     api.get_price_cycle_test(horizons=None, n_perm=N_PERM_PRICE,
                                              n_surr=N_SURR_PRICE,
                                              anchor_set=s["id"], asset=a))
        ex.log(f"  价格检验 {len(sets)} 份")


def main() -> int:
    ap = argparse.ArgumentParser(description="导出静态 API 数据")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"输出目录（默认 {DEFAULT_OUT}）")
    ap.add_argument("--assets", default="", help="逗号分隔，缺省导出全部资产")
    ap.add_argument("--skip-stats", action="store_true", help="跳过 cycle-falsify 与 price-cycle-test")
    args = ap.parse_args()

    out: Path = args.out
    if not args.assets:
        assets = list(api.ASSETS.keys())
    else:
        assets = [x.strip().lower() for x in args.assets.split(",") if x.strip()]
        for a in assets:
            if a not in api.ASSETS:
                print(f"未知资产：{a}", file=sys.stderr)
                return 2

    missing = [a for a in assets if not api.db.asset_has_data(a)]
    if missing:
        print(f"以下资产没有数据，请先跑 ETL：{', '.join(missing)}", file=sys.stderr)
        return 1

    ex = Exporter(out)
    ex.log(f"输出目录：{out}")
    ex.write("assets.json", api.get_assets())
    for a in assets:
        export_asset(ex, a, args.skip_stats)

    ex.write("manifest.json", {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "assets": assets,
        "files": ex.files,
        "bytes": ex.bytes,
        "stats_exported": not args.skip_stats,
    })
    ex.log(f"完成：{ex.files} 个文件，{ex.bytes / 1048576:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
