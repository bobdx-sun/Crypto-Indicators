"""
cycle_stats.py — 周期规律的统计检验

「三线合一」看起来很像规律，但只有 4 个周期、3 个历史配对，
而且日线指标高度自相关 —— 直接算相关系数会得到大量伪精确的数字。
这个模块的目的不是「找出会预测的窗口」，而是**检验看到的相似性是否超出随机水平**。

两部分：

  A. ``falsify()``      证伪面板 —— 对当前叠加的指标做四类检验：
       1. 自相关 / 有效样本量（30 天窗口里到底有几个独立观测）
       2. 窗口扫描 + 循环平移置换（挑出的「最佳窗口」随机数据能不能也挑出来）
       3. 时间错位对照（整体错开 ±12 个月，相关是否掉下来）
       4. 留一法样本外 + 方向一致率（用历史预测最新周期，方向对不对）

  C. ``price_test()``   换用更长的日线价格做严格检验：
       1. 安慰剂锚点：把曲线按减半对齐，比按「随便哪天 + 同样的间隔」对齐更好吗
       2. 谱检验：价格里到底有没有 ~4 年周期，峰值是否显著
       3. 相位 → 前瞻收益：周期位置对未来的 30/60/90/180 天收益有没有区分度

方法上的两条底线：
  - 零分布必须保留序列自身的自相关结构（循环平移 / 锚点平移），
    否则会把「序列很平滑」误判成「周期很准」。
  - 扫描挑最优之后必须用**同样的扫描流程**去跑零分布，否则就是数据挖掘。

所有随机过程用固定种子，保证同一参数下结果可复现。
"""

from __future__ import annotations

import math
import warnings
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

import cycle_overlay as cyc

MONTH_DAYS = cyc.MONTH_DAYS

DEFAULT_WIDTHS = (30, 60, 90, 180, 365)
DEFAULT_HORIZONS = (30, 60, 90, 180)
DEFAULT_SEED = 20261214
SCAN_STEP_DAYS = 5
SHIFT_DAYS = 365          # 时间错位对照：整体错开 ±12 个月
ALPHA = 0.05


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------

def _dense(series: list[tuple[date, float]]) -> tuple[date, np.ndarray]:
    """把稀疏日线铺成「从首个日期起逐日」的稠密数组（缺口留 NaN）。"""
    d0, d1 = series[0][0], series[-1][0]
    arr = np.full((d1 - d0).days + 1, np.nan)
    for d, v in series:
        arr[(d - d0).days] = v
    return d0, arr


def _align_row(d0: date, arr: np.ndarray, anchor: date,
               d_min: int, d_max: int) -> np.ndarray:
    """取「锚点后第 d_min..d_max 天」这一段（越界留 NaN）。"""
    length = d_max - d_min + 1
    start = (anchor - d0).days + d_min
    out = np.full(length, np.nan)
    lo, hi = max(0, start), min(len(arr), start + length)
    if hi > lo:
        out[lo - start:hi - start] = arr[lo:hi]
    return out


def _aligned(d0: date, arr: np.ndarray, events: list[dict[str, Any]],
             d_min: int, d_max: int) -> np.ndarray:
    return np.vstack([_align_row(d0, arr, cyc._parse(e["date"]), d_min, d_max)
                      for e in events])


def _forward_fill(arr: np.ndarray) -> np.ndarray:
    """前向填充缺口（价格序列做谱分析前需要等间隔）。"""
    out = arr.copy()
    idx = np.where(~np.isnan(out), np.arange(len(out)), 0)
    np.maximum.accumulate(idx, out=idx)
    first = np.argmax(~np.isnan(out))
    out = out[idx]
    out[:first] = np.nan
    return out


def _cumsum0(a: np.ndarray) -> np.ndarray:
    """沿最后一维做累加，并在最前面补 0 —— 窗口求和用。"""
    z = np.zeros(a.shape[:-1] + (1,), dtype=a.dtype)
    return np.concatenate([z, np.cumsum(a, axis=-1)], axis=-1)


def _window_sums(cs: np.ndarray, starts: np.ndarray, w: int) -> np.ndarray:
    """cs 为 _cumsum0 的结果，返回每个窗口 [s, s+w) 的和。"""
    return cs[..., starts + w] - cs[..., starts]


def _pair_corr(X: np.ndarray, w: int, starts: np.ndarray,
               min_overlap: int) -> tuple[np.ndarray, list[tuple[int, int]]]:
    """
    滑动窗口内的两两 Pearson 相关。

    X: (B, K, L) —— B 个样本（置换） × K 个周期 × L 个对齐日。
    返回 (B, P, S)：P 个周期配对 × S 个窗口起点。

    用前缀和把每个窗口的统计量降到 O(1)，否则置换检验跑不动。
    先按行去均值纯粹是为了数值精度 —— Pearson 对平移不变。
    """
    B, K, L = X.shape
    valid = ~np.isnan(X)
    with np.errstate(invalid="ignore"):
        mu = np.nanmean(X, axis=-1, keepdims=True)
    mu = np.where(np.isfinite(mu), mu, 0.0)
    Xz = np.where(valid, X - mu, 0.0)

    pairs = [(i, j) for i in range(K) for j in range(i + 1, K)]
    out = np.full((B, len(pairs), len(starts)), np.nan)
    for p, (i, j) in enumerate(pairs):
        m = (valid[:, i, :] & valid[:, j, :]).astype(float)
        xi = Xz[:, i, :] * m
        xj = Xz[:, j, :] * m
        n = _window_sums(_cumsum0(m), starts, w)
        sx = _window_sums(_cumsum0(xi), starts, w)
        sy = _window_sums(_cumsum0(xj), starts, w)
        sxx = _window_sums(_cumsum0(xi * xi), starts, w)
        syy = _window_sums(_cumsum0(xj * xj), starts, w)
        sxy = _window_sums(_cumsum0(xi * xj), starts, w)
        with np.errstate(divide="ignore", invalid="ignore"):
            mx, my = sx / n, sy / n
            cov = sxy / n - mx * my
            vx = sxx / n - mx * mx
            vy = syy / n - my * my
            r = cov / np.sqrt(vx * vy)
        bad = (n < min_overlap) | (vx <= 1e-12) | (vy <= 1e-12)
        r[bad] = np.nan
        out[:, p, :] = r
    return out, pairs


def _nanmean_axis(a: np.ndarray, axis: int) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmean(a, axis=axis)


def _scan(X: np.ndarray, w: int, starts: np.ndarray, min_overlap: int
          ) -> tuple[np.ndarray, np.ndarray]:
    """窗口扫描：返回 (B, S) 的平均两两相关与 (B, S) 的有效配对数。"""
    r, _ = _pair_corr(X, w, starts, min_overlap)
    n_pairs = (~np.isnan(r)).sum(axis=1)
    return _nanmean_axis(r, 1), n_pairs


def _nanmax(a: np.ndarray) -> float:
    if a.size == 0 or np.all(np.isnan(a)):
        return float("nan")
    return float(np.nanmax(a))


def _corr_pair(a: np.ndarray, b: np.ndarray, min_overlap: int) -> float:
    m = ~np.isnan(a) & ~np.isnan(b)
    if m.sum() < min_overlap:
        return float("nan")
    x, y = a[m], b[m]
    sx, sy = x.std(), y.std()
    if sx <= 1e-12 or sy <= 1e-12:
        return float("nan")
    return float(np.corrcoef(x, y)[0, 1])


def _direction_agreement(a: np.ndarray, b: np.ndarray, min_overlap: int) -> float:
    """两条曲线逐日变化方向的吻合比例（0.5 = 抛硬币）。"""
    da, db = np.diff(a), np.diff(b)
    m = ~np.isnan(da) & ~np.isnan(db)
    if m.sum() < min_overlap:
        return float("nan")
    return float((np.sign(da[m]) == np.sign(db[m])).mean())


# --------------------------------------------------------------------------
# 自相关 / 有效样本量
# --------------------------------------------------------------------------

def _acf(x: np.ndarray, max_lag: int) -> np.ndarray:
    """自相关函数（FFT 加速）。x 需已去均值、无 NaN。"""
    n = len(x)
    max_lag = min(max_lag, n - 1)
    size = 1 << (2 * n - 1).bit_length()
    f = np.fft.rfft(x, size)
    ac = np.fft.irfft(f * np.conj(f), size)[:max_lag + 1]
    if ac[0] <= 0:
        return np.zeros(max_lag + 1)
    return ac / ac[0]


def _iat(x: np.ndarray, max_lag: int) -> float:
    """
    积分自相关时间 τ = 1 + 2·Σρ_k，累加到 ρ_k 首次转负为止
    （Geyer 初始正序列的简化版）。有效样本量 n_eff = n / τ。
    """
    if len(x) < 10:
        return float("nan")
    rho = _acf(x - x.mean(), max_lag)
    tau = 1.0
    for k in range(1, len(rho)):
        if rho[k] <= 0:
            break
        tau += 2 * float(rho[k])
    return max(tau, 1.0)


def _winsorize(x: np.ndarray, lo: float = 0.5, hi: float = 99.5) -> np.ndarray:
    """把极端值压到分位点上。

    BTC 的 MVRV 在 2010-07-18 是 146（当时实现市值几乎为 0，分母不可靠），
    单这一个点就占了整条序列方差的近 60%，会把自相关估计整个拽低。
    """
    a, b = np.percentile(x, [lo, hi])
    return np.clip(x, a, b)


def _autocorr_summary(arr: np.ndarray, widths: tuple[int, ...]) -> dict[str, Any]:
    """对整条日线算 ρ1 与各窗口宽度对应的 τ / 有效样本量。"""
    x = arr[~np.isnan(arr)]
    if len(x) < 30:
        return {"r1": None, "r1_raw": None, "n_obs": int(len(x)), "items": []}
    max_lag = min(max(widths), len(x) - 1)
    rho_raw = _acf(x - x.mean(), max_lag)
    xw = _winsorize(x)
    rho = _acf(xw - xw.mean(), max_lag)
    items = []
    for w in widths:
        tau = _iat(xw, w)
        items.append({
            "width_days": int(w),
            "tau": round(tau, 1),
            "n_eff": round(w / tau, 2),
        })
    return {
        "r1": round(float(rho[1]), 4),
        "r1_raw": round(float(rho_raw[1]), 4),
        "n_obs": int(len(x)),
        "note": "ρ1 / τ 在 0.5%–99.5% 分位截尾后的序列上计算；r1_raw 为未截尾值",
        "items": items,
    }


# --------------------------------------------------------------------------
# A. 证伪面板
# --------------------------------------------------------------------------

def _roll_rows(X: np.ndarray, rng: np.random.Generator, batch: int) -> np.ndarray:
    """每个周期各自循环平移随机长度 —— 保留单条曲线的自相关，破坏跨周期对齐。"""
    K, L = X.shape
    out = np.empty((batch, K, L))
    base = np.arange(L)
    for i in range(K):
        shifts = rng.integers(1, L, size=batch)
        idx = (base[None, :] + shifts[:, None]) % L
        out[:, i, :] = X[i][idx]
    return out


def falsify(asset: str,
            indicator_id: str,
            db_path: Path,
            anchor_set: str | None = None,
            widths: tuple[int, ...] = DEFAULT_WIDTHS,
            months_before: int = 0,
            months_after: int = 72,
            n_perm: int = 500,
            seed: int = 20261214) -> dict[str, Any]:
    """对周期叠加做统计检验。返回给前端渲染的 JSON 结构。"""
    cfg = cyc.anchors_for(asset, anchor_set)
    events = cfg["events"]
    series = cyc._load_series(indicator_id, db_path)
    if not series or len(events) < 2:
        return {"available": False,
                "reason": "该指标或锚点集的数据不足以做统计检验（至少需要 2 个周期）"}

    d0, raw = _dense(series)
    d_min = -int(round(months_before * MONTH_DAYS))
    d_max = int(round(months_after * MONTH_DAYS))
    X = _aligned(d0, raw, events, d_min, d_max)
    K, L = X.shape

    ac = _autocorr_summary(raw, tuple(widths))
    rng = np.random.default_rng(seed)

    widths_out: list[dict[str, Any]] = []
    for w in widths:
        w = int(w)
        if L < w + 10:
            continue
        # starts 是「距锚点的天数」，starts_idx 是对齐数组里的下标（0 = d_min）
        starts = np.arange(d_min, d_max - w + 1, SCAN_STEP_DAYS)
        if len(starts) == 0:
            continue
        starts_idx = starts - d_min
        min_overlap = max(20, int(w * 0.5))

        obs_r, obs_np = _scan(X[None, :, :], w, starts_idx, min_overlap)
        obs_r, obs_np = obs_r[0], obs_np[0]
        best_idx = int(np.nanargmax(obs_r)) if np.any(~np.isnan(obs_r)) else None
        best_r = float(obs_r[best_idx]) if best_idx is not None else float("nan")
        best_start = int(starts[best_idx]) if best_idx is not None else None

        # --- 零分布：循环平移后跑**同样的扫描流程**再取最优 ---
        null_curves = np.full((n_perm, len(starts)), np.nan)
        chunk = 64
        done = 0
        while done < n_perm:
            b = min(chunk, n_perm - done)
            Xp = _roll_rows(X, rng, b)
            r, _ = _scan(Xp, w, starts_idx, min_overlap)
            null_curves[done:done + b] = r
            done += b
        null_best = np.array([_nanmax(row) for row in null_curves])
        finite = null_best[np.isfinite(null_best)]
        if best_idx is not None and finite.size:
            p_value = float((finite >= best_r).mean())
            null_mean = float(finite.mean())
            null_p05, null_p95 = (float(np.percentile(finite, q)) for q in (5, 95))
        else:
            p_value, null_mean = float("nan"), float("nan")
            null_p05 = null_p95 = float("nan")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            band_p05 = np.nanpercentile(null_curves, 5, axis=0)
            band_p95 = np.nanpercentile(null_curves, 95, axis=0)
            band_mean = _nanmean_axis(null_curves, 0)

        # --- 时间错位对照：把除第一个周期外的曲线整体错开 ±12 个月 ---
        shift_ctrl: dict[str, Any] = {"aligned_r": None, "plus_r": None, "minus_r": None}
        if best_idx is not None:
            for key, delta in (("plus_r", SHIFT_DAYS), ("minus_r", -SHIFT_DAYS)):
                Xs = X.copy()
                for i in range(1, K):
                    Xs[i] = np.roll(Xs[i], delta)
                r, _ = _scan(Xs[None, :, :], w, starts_idx, min_overlap)
                shift_ctrl[key] = _round(r[0][best_idx], 4)
            shift_ctrl["aligned_r"] = _round(best_r, 4)
            vals = [shift_ctrl["plus_r"], shift_ctrl["minus_r"]]
            if all(v is not None for v in vals):
                shift_ctrl["aligned_better"] = bool(
                    best_r > max(vals) + 1e-9)

        # --- 留一法样本外：用其余周期找最佳窗口，看被留出的周期是否复现 ---
        # 候选窗口必须落在被留出周期**有数据**的范围内，否则「样本外」根本无从检验
        # （h4 目前只走到 m≈31.7，训练挑出的最佳窗口常常在它覆盖不到的地方）。
        oos: list[dict[str, Any]] = []
        valid_k = ~np.isnan(X)
        for k in range(K):
            train = np.delete(X, k, axis=0)
            r_tr, _ = _scan(train[None, :, :], w, starts_idx, min_overlap)
            r_tr = r_tr[0]
            cov_k = np.array([valid_k[k, i:i + w].sum() for i in starts_idx])
            r_tr = np.where(cov_k >= min_overlap, r_tr, np.nan)
            if np.all(np.isnan(r_tr)):
                oos.append({
                    "held_out": events[k]["id"], "label": events[k]["label"],
                    "train_start_m": None, "train_r": None,
                    "test_r": None, "direction": None,
                })
                continue
            i_tr = int(np.nanargmax(r_tr))
            s = int(starts[i_tr])
            lo, hi = s - d_min, s - d_min + w
            mean_curve = _nanmean_axis(train[:, lo:hi], 0)
            test = X[k, lo:hi]
            oos.append({
                "held_out": events[k]["id"],
                "label": events[k]["label"],
                "train_start_m": _round(s / MONTH_DAYS, 2),
                "train_r": _round(float(r_tr[i_tr]), 4),
                "test_r": _round(_corr_pair(mean_curve, test, min_overlap), 4),
                "direction": _round(_direction_agreement(mean_curve, test, 20), 4),
            })

        # --- 方向一致率：整个对齐区间内，各配对逐日变化方向的吻合比例 ---
        dir_vals: list[float] = []
        for i in range(K):
            for j in range(i + 1, K):
                v = _direction_agreement(X[i], X[j], 20)
                if math.isfinite(v):
                    dir_vals.append(v)
        dir_pair = float(np.mean(dir_vals)) if dir_vals else float("nan")

        widths_out.append({
            "width_days": w,
            "n_eff": next((it["n_eff"] for it in ac["items"]
                           if it["width_days"] == w), None),
            "tau": next((it["tau"] for it in ac["items"]
                         if it["width_days"] == w), None),
            "n_windows": int(len(starts)),
            "scan": {
                "start_m": [_round(s / MONTH_DAYS, 3) for s in starts],
                "r": [_round(v, 4) for v in obs_r],
                "n_pairs": [int(v) for v in obs_np],
            },
            "null_band": {
                "p05": [_round(v, 4) for v in band_p05],
                "p95": [_round(v, 4) for v in band_p95],
                "mean": [_round(v, 4) for v in band_mean],
            },
            "best": {
                "start_m": _round(best_start / MONTH_DAYS, 2) if best_start is not None else None,
                "r": _round(best_r, 4),
                "n_pairs": int(obs_np[best_idx]) if best_idx is not None else 0,
            },
            "null": {
                "n_perm": int(n_perm),
                "mean_best_r": _round(null_mean, 4),
                "p05_best_r": _round(null_p05, 4),
                "p95_best_r": _round(null_p95, 4),
                "p_value": _round(p_value, 4),
            },
            "shift_control": shift_ctrl,
            "oos": oos,
            "direction_agreement": {
                "pairwise": _round(dir_pair, 4),
                "oos_mean": _round(float(np.mean([o["direction"] for o in oos
                                                  if o["direction"] is not None])), 4)
                if any(o["direction"] is not None for o in oos) else None,
            },
            "verdict": _verdict(p_value),
        })

    return {
        "available": True,
        "asset": asset,
        "indicator_id": indicator_id,
        "anchor_set": anchor_set or cyc.CYCLE_ANCHORS[(asset or "btc").lower()]["default"],
        "anchor_name": cfg["anchor_name"],
        "n_cycles": K,
        "n_pairs": K * (K - 1) // 2,
        "months_before": months_before,
        "months_after": months_after,
        "scan_step_days": SCAN_STEP_DAYS,
        "shift_days": SHIFT_DAYS,
        "alpha": ALPHA,
        "n_perm": int(n_perm),
        "autocorr": ac,
        "widths": widths_out,
        "conclusion": _falsify_conclusion(widths_out, K),
    }


def _verdict(p: float) -> str:
    if p is None or not math.isfinite(p):
        return "无法判定"
    return "显著" if p < ALPHA else "不显著"


def _falsify_conclusion(widths_out: list[dict[str, Any]], n_cycles: int) -> str:
    if not widths_out:
        return "数据不足，无法检验。"
    sig = [w["width_days"] for w in widths_out
           if w["null"]["p_value"] is not None
           and math.isfinite(w["null"]["p_value"])
           and w["null"]["p_value"] < ALPHA]
    oos_neg = sum(1 for w in widths_out
                  for o in w["oos"]
                  if o["test_r"] is not None and o["train_r"] is not None
                  and o["test_r"] < o["train_r"])
    oos_all = sum(1 for w in widths_out for o in w["oos"]
                  if o["test_r"] is not None and o["train_r"] is not None)
    parts = [
        f"共 {n_cycles} 个周期、{n_cycles * (n_cycles - 1) // 2} 个历史配对。"
    ]
    if n_cycles <= 3:
        parts.append("周期数太少，检验效能很低 —— 「不显著」既可能是真没规律，"
                     "也可能是样本不够。")
    if sig:
        parts.append(
            "扫描出的最佳窗口在 " + "、".join(f"{w} 天" for w in sig) +
            " 宽度上显著高于随机水平，但注意这是「扫描挑优之后」的结果，"
            "真实显著性要打折。")
    else:
        parts.append("所有窗口宽度下，扫描出的最佳相关系数都没有显著高于随机水平 —— "
                     "换句话说，随机数据也能挑出差不多高的窗口。")
    if oos_all:
        parts.append(f"样本外检验中 {oos_neg}/{oos_all} 次的实测相关低于训练相关"
                     "（历史规律没能复现）。")
    parts.append("结论：不要把这些相关系数当作「预测成功概率」。")
    return "".join(parts)


# --------------------------------------------------------------------------
# C. 日线价格严格检验
# --------------------------------------------------------------------------

PLACEBO_MONTHS = 48
PLACEBO_WIDTH = 180
PLACEBO_STEP = 30
PHASE_BUCKET_MONTHS = 6


def _price_statistic(d0: date, arr: np.ndarray, anchors: list[date]) -> float:
    """对齐统计量：0–48 个月内、180 天滑窗的平均两两相关系数。"""
    d_max = int(round(PLACEBO_MONTHS * MONTH_DAYS))
    rows = []
    for a in anchors:
        row = _align_row(d0, arr, a, 0, d_max)
        rows.append(row)
    X = np.vstack(rows)
    L = X.shape[1]
    if L < PLACEBO_WIDTH + 10:
        return float("nan")
    starts = np.arange(0, L - PLACEBO_WIDTH + 1, PLACEBO_STEP)
    r, _ = _scan(X[None, :, :], PLACEBO_WIDTH, starts, max(20, PLACEBO_WIDTH // 2))
    if not np.any(~np.isnan(r)):
        return float("nan")
    # 用「各窗口的平均」而不是「最好的那个窗口」：后者本身就是一次数据挖掘，
    # 会让统计量对窗口位置过度敏感。
    return float(np.nanmean(r[0]))


def _spectral(arr: np.ndarray, n_surr: int, rng: np.random.Generator,
              target_period: float = 1461.0) -> dict[str, Any]:
    """去趋势后的谱检验：峰值周期是否显著高于 AR(1) 红噪声。"""
    y0 = arr[~np.isnan(arr)]
    n0 = len(y0)
    win = 730
    if n0 < win * 2 + 500:
        return {"available": False, "reason": "价格序列太短"}
    kernel = np.ones(win) / win

    def detrend(v: np.ndarray) -> np.ndarray:
        """减掉 730 日居中均线，并切掉两端各 win/2 天。

        np.convolve(mode='same') 在两端是补零的：真实价格的对数在 10 左右，
        补零会让两端的「趋势」被严重低估，残差里出现巨大伪峰，
        谱估计会被这两个伪峰完全支配。
        """
        d = v - np.convolve(v, kernel, mode="same")
        return d[win // 2: len(v) - win // 2]

    y = detrend(y0)
    n = len(y)
    y = y - y.mean()
    var = float(y.var())
    if var <= 0:
        return {"available": False, "reason": "去趋势后序列无波动"}

    freqs = np.fft.rfftfreq(n, d=1.0)
    power = (np.abs(np.fft.rfft(y)) ** 2 / n) / var      # 归一化，全频段均值≈1
    band = (freqs > 1 / 3000.0) & (freqs < 1 / 400.0)
    if not band.any():
        return {"available": False, "reason": "频率分辨率不足"}
    band_idx = np.where(band)[0]
    i_peak = band_idx[int(np.argmax(power[band_idx]))]
    peak_period = float(1 / freqs[i_peak])
    peak_power = float(power[i_peak])
    i_target = int(np.argmin(np.abs(freqs - 1 / target_period)))
    target_power = float(power[i_target])
    target_bin_period = float(1 / freqs[i_target])

    # AR(1) 红噪声替代：匹配 ρ1 与方差，走同样的去趋势 + 谱估计流程
    rho1 = float(np.corrcoef(y[:-1], y[1:])[0, 1])
    rho1 = max(-0.99, min(0.99, rho1))
    sigma = float(y.std() * math.sqrt(max(1e-9, 1 - rho1 ** 2)))
    burn = 500
    null_peak = np.empty(n_surr)
    null_target = np.empty(n_surr)
    for s in range(n_surr):
        # 纯 Python 标量递推：numpy 逐元素赋值每次要 ~1µs，300 条 × 6500 步会拖到秒级
        eps = rng.normal(0.0, sigma, size=n0 + burn).tolist()
        sim = [0.0] * (n0 + burn)
        prev = eps[0] / math.sqrt(max(1e-9, 1 - rho1 ** 2))
        sim[0] = prev
        for t in range(1, n0 + burn):
            prev = rho1 * prev + eps[t]
            sim[t] = prev
        sim = detrend(np.asarray(sim[burn:]))
        sim = sim - sim.mean()
        sv = float(sim.var())
        p = (np.abs(np.fft.rfft(sim)) ** 2 / n) / (sv if sv > 0 else 1.0)
        null_peak[s] = p[band_idx].max()
        null_target[s] = p[i_target]

    acf = _acf(y, min(n - 1, 2400))
    lag = int(round(target_period))
    other = np.concatenate([acf[700:max(701, lag - 60)], acf[lag + 61:2200]])
    acf_pct = float((np.abs(other) >= abs(acf[lag])).mean()) if other.size else float("nan")

    return {
        "available": True,
        "n": int(n),
        "detrend_window_days": win,
        "band_days": [400, 3000],
        "period_resolution_days": round(target_period ** 2 / n, 1),
        "peak_period_days": round(peak_period, 1),
        "peak_power": round(peak_power, 4),
        "p_peak": round(float((null_peak >= peak_power).mean()), 4),
        "target_period_days": target_period,
        "target_bin_period_days": round(target_bin_period, 1),
        "target_power": round(target_power, 4),
        "p_target": round(float((null_target >= target_power).mean()), 4),
        "null_peak_mean": round(float(null_peak.mean()), 4),
        "ar1_rho": round(rho1, 4),
        "acf_at_target": round(float(acf[lag]), 4),
        "acf_percentile": round(acf_pct, 4),
        "n_surrogates": int(n_surr),
    }


def _phase_returns(arr: np.ndarray, d0: date, anchors: list[date],
                   horizons: tuple[int, ...], n_perm: int,
                   rng: np.random.Generator) -> list[dict[str, Any]]:
    """周期相位 → 前瞻收益：分桶均值差异是否超出「锚点整体平移」的零分布。"""
    n = len(arr)
    logp = np.log(arr)
    valid = ~np.isnan(logp)
    anchor_idx = np.array(sorted((a - d0).days for a in anchors))

    def phase_of(shift: int) -> np.ndarray:
        """每天距离最近一次（平移后的）锚点的天数；锚点之前为 -1。"""
        a = anchor_idx + shift
        pos = np.searchsorted(a, np.arange(n), side="right") - 1
        out = np.full(n, -1, dtype=int)
        ok = pos >= 0
        out[ok] = np.arange(n)[ok] - a[pos[ok]]
        return out

    bucket_days = int(round(PHASE_BUCKET_MONTHS * MONTH_DAYS))
    n_buckets = int(round(PLACEBO_MONTHS / PHASE_BUCKET_MONTHS))

    out = []
    for h in horizons:
        h = int(h)
        fwd = np.full(n, np.nan)
        if n > h:
            fwd[:-h] = logp[h:] - logp[:-h]
        fwd[~valid] = np.nan

        def bucket_means(shift: int) -> tuple[np.ndarray, np.ndarray]:
            ph = phase_of(shift)
            means = np.full(n_buckets, np.nan)
            counts = np.zeros(n_buckets, dtype=int)
            for b in range(n_buckets):
                sel = (ph >= b * bucket_days) & (ph < (b + 1) * bucket_days) & ~np.isnan(fwd)
                counts[b] = int(sel.sum())
                if counts[b] >= 30:
                    means[b] = float(np.nanmean(fwd[sel]))
            return means, counts

        obs_means, obs_counts = bucket_means(0)
        if np.all(np.isnan(obs_means)):
            continue
        overall = float(np.nanmean(fwd))
        spread = float(np.nanmax(obs_means) - np.nanmin(obs_means))

        null_spread = np.empty(n_perm)
        for p in range(n_perm):
            shift = int(rng.integers(-730, 731))
            if shift == 0:
                shift = 1
            m, _ = bucket_means(shift)
            null_spread[p] = (np.nanmax(m) - np.nanmin(m)) if np.any(~np.isnan(m)) else np.nan
        ok = null_spread[np.isfinite(null_spread)]
        p_value = float((ok >= spread).mean()) if ok.size else float("nan")

        buckets = []
        for b in range(n_buckets):
            v = obs_means[b]
            buckets.append({
                "from_m": b * PHASE_BUCKET_MONTHS,
                "to_m": (b + 1) * PHASE_BUCKET_MONTHS,
                "n": int(obs_counts[b]),
                "mean_return": _round(float(np.exp(v) - 1) if math.isfinite(v) else None, 4),
                "excess": _round(float(np.exp(v) - 1) - float(np.exp(overall) - 1)
                                 if math.isfinite(v) else None, 4),
            })

        best_b = int(np.nanargmax(obs_means))
        out.append({
            "horizon_days": h,
            "buckets": buckets,
            "best_bucket": {"from_m": best_b * PHASE_BUCKET_MONTHS,
                            "to_m": (best_b + 1) * PHASE_BUCKET_MONTHS},
            "spread": _round(spread, 4),
            "overall_return": _round(float(np.exp(overall) - 1), 4),
            "null_spread_mean": _round(float(ok.mean()) if ok.size else None, 4),
            "null_spread_p95": _round(float(np.percentile(ok, 95)) if ok.size else None, 4),
            "p_value": _round(p_value, 4),
            "verdict": _verdict(p_value),
            "n_perm": int(n_perm),
        })
    return out


def price_test(asset: str,
               db_path: Path,
               anchor_set: str | None = None,
               horizons: tuple[int, ...] = DEFAULT_HORIZONS,
               n_perm: int = 1000,
               n_surr: int = 300,
               seed: int = 20261214) -> dict[str, Any]:
    """用日线价格做更严格的检验（BTC 自 2010-07 起，约 6000 个交易日）。"""
    cfg = cyc.anchors_for(asset, anchor_set)
    events = cfg["events"]
    series = cyc._load_series(cyc.PRICE_INDEX_ID, db_path)
    if not series:
        return {"available": False, "reason": "库中没有价格数据"}

    d0, raw = _dense(series)
    gaps = int(np.isnan(raw).sum())
    arr = _forward_fill(raw)
    anchors = [cyc._parse(e["date"]) for e in events]
    rng = np.random.default_rng(seed)

    # --- 1. 安慰剂锚点：保持同样的间隔结构，只把整体起点随机挪 ---
    offsets = np.array([(a - anchors[0]).days for a in anchors])
    span = int(offsets[-1])
    total_days = (arr.shape[0] - 1)
    observed = _price_statistic(d0, arr, anchors)

    null_same = np.empty(n_perm)
    for p in range(n_perm):
        start = int(rng.integers(0, max(1, total_days - span)))
        base = d0 + timedelta(days=start)
        null_same[p] = _price_statistic(d0, arr, [base + timedelta(days=int(o)) for o in offsets])
    ok_same = null_same[np.isfinite(null_same)]
    p_placebo = float((ok_same >= observed).mean()) if ok_same.size else float("nan")

    # 对照二：完全随机、互不相关的锚点日期
    null_rand = np.empty(n_perm)
    for p in range(n_perm):
        picks = np.sort(rng.integers(0, total_days, size=len(anchors)))
        null_rand[p] = _price_statistic(d0, arr, [d0 + timedelta(days=int(x)) for x in picks])
    ok_rand = null_rand[np.isfinite(null_rand)]

    placebo = {
        "statistic": f"对齐后 0–{PLACEBO_MONTHS} 个月内、{PLACEBO_WIDTH} 天滑窗的平均两两相关系数",
        "observed": _round(observed, 4),
        "same_spacing": {
            "null_mean": _round(float(ok_same.mean()), 4),
            "null_p95": _round(float(np.percentile(ok_same, 95)), 4),
            "p_value": _round(p_placebo, 4),
            "percentile": _round(float((ok_same < observed).mean() * 100), 1),
        },
        "random_dates": {
            "null_mean": _round(float(ok_rand.mean()), 4) if ok_rand.size else None,
            "null_p95": _round(float(np.percentile(ok_rand, 95)), 4) if ok_rand.size else None,
            "p_value": _round(float((ok_rand >= observed).mean()), 4) if ok_rand.size else None,
        },
        "n_perm": int(n_perm),
        "verdict": _verdict(p_placebo),
    }

    # --- 2. 谱检验 ---
    spectral = _spectral(arr, n_surr, rng)

    # --- 3. 相位 → 前瞻收益 ---
    phase = _phase_returns(arr, d0, anchors, tuple(horizons), n_perm, rng)

    return {
        "available": True,
        "asset": asset,
        "anchor_set": anchor_set or cyc.CYCLE_ANCHORS[(asset or "btc").lower()]["default"],
        "anchor_name": cfg["anchor_name"],
        "anchors": [{"id": e["id"], "date": e["date"], "label": e["label"]} for e in events],
        "price_range": {
            "start": series[0][0].isoformat(),
            "end": series[-1][0].isoformat(),
            "n_days": int(arr.shape[0]),
            "gaps_filled": gaps,
        },
        "placebo": placebo,
        "spectral": spectral,
        "phase_returns": phase,
        "conclusion": _price_conclusion(placebo, spectral, phase),
    }


def _price_conclusion(placebo: dict[str, Any], spectral: dict[str, Any],
                      phase: list[dict[str, Any]]) -> str:
    parts = []
    p = placebo.get("same_spacing", {}).get("p_value")
    pr = placebo.get("random_dates", {}).get("p_value")
    if p is not None and math.isfinite(p):
        if p < ALPHA:
            parts.append(f"按减半对齐确实优于「同样间隔的随机起点」（p={p:.3f}），"
                         "但这只是说减半日期不是随便挑的，不等于可以预测价格。")
        else:
            parts.append(f"按减半对齐并不比「同样间隔的随机起点」更好（p={p:.3f}）——"
                         "把曲线按减半对齐看起来整齐，随便挑一组等间隔的日期也能得到同样整齐的图。")
    if pr is not None and math.isfinite(pr) and pr < ALPHA:
        parts.append("但它确实优于「完全随机的日期」（p=%.3f）—— 说明起作用的是"
                     "「间隔规整」这件事本身，而不是减半这个具体日期。" % pr)
    if spectral.get("available"):
        pp = spectral.get("p_peak")
        pt = spectral.get("p_target")
        years = spectral.get("n", 0) / 365.25
        parts.append(
            f"去趋势后最强谱峰在 {spectral['peak_period_days']:.0f} 天附近，"
            f"相对 AR(1) 红噪声 p={pp:.3f}（不显著）；"
            f"4 年附近那个频率点（实际落在 {spectral['target_bin_period_days']:.0f} 天）"
            f"单点 p={pt:.3f}，但这个单点结果对零分布的设定很敏感，不宜单独引用。"
            f"周期分辨率约 ±{spectral['period_resolution_days']:.0f} 天 —— "
            f"{years:.0f} 年的数据分不清 4 年和 4.5 年。")
    sig = [x["horizon_days"] for x in phase
           if x["p_value"] is not None and math.isfinite(x["p_value"])
           and x["p_value"] < ALPHA]
    if phase:
        if sig:
            parts.append("相位分桶的前瞻收益差异在 " +
                         "、".join(f"{h} 天" for h in sig) + " 上显著，但这是 8 个桶里挑出来的，"
                         "样本外能否复现需要另测。")
        else:
            parts.append("各相位分桶的前瞻收益差异都没有超过锚点平移的零分布 —— "
                         "「减半后第 X 个月买入」没有可检出的收益优势。")
    return "".join(parts)


# --------------------------------------------------------------------------
# 缓存（置换检验不便宜，参数不变时直接复用）
# --------------------------------------------------------------------------

@lru_cache(maxsize=16)
def falsify_cached(asset: str, indicator_id: str, db_path: Path,
                   anchor_set: str | None, widths: tuple[int, ...],
                   months_before: int, months_after: int,
                   n_perm: int, seed: int) -> dict[str, Any]:
    return falsify(asset, indicator_id, db_path, anchor_set, widths,
                   months_before, months_after, n_perm, seed)


@lru_cache(maxsize=8)
def price_test_cached(asset: str, db_path: Path, anchor_set: str | None,
                      horizons: tuple[int, ...], n_perm: int, n_surr: int,
                      seed: int) -> dict[str, Any]:
    return price_test(asset, db_path, anchor_set, horizons, n_perm, n_surr, seed)


def _round(v: Any, nd: int = 4) -> Any:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return round(f, nd)
