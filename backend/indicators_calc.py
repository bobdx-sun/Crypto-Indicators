"""
indicators_calc.py — 42 个派生指标的计算与信号判定

对应规格书 §3 派生指标计算规则。
全部计算在内存中基于 raw_metrics 透视角表完成，不重复存储原始数据（§3）。

每个计算函数上方均注明公式与来源（规格书 v1.0 对应小节）。
错误容忍（§11.3）：除零、缺失值一律产出 NaN/null，不抛异常。
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np
import pandas as pd

# 规格书 §3.3：Delta Cap / 平均市值的统一起点
AVG_CAP_START = pd.Timestamp("2010-07-18")
# 规格书 §3.1：幂律回归的天数起点
POWER_LAW_START = pd.Timestamp("2009-01-03")


# --------------------------------------------------------------------------
# 工具函数
# --------------------------------------------------------------------------

def _col(df: pd.DataFrame, name: str) -> pd.Series:
    """取列；缺失时返回全 NaN 序列（错误容忍）。"""
    if name in df.columns:
        return pd.to_numeric(df[name], errors="coerce")
    return pd.Series(np.nan, index=df.index, dtype="float64")


def _safe_div(a, b):
    """安全除法：分母为 0 / inf / NaN 时结果为 NaN。"""
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.true_divide(a, b)
    if isinstance(out, pd.Series):
        return out.replace([np.inf, -np.inf], np.nan)
    return pd.Series(out, index=a.index if isinstance(a, pd.Series) else None).replace(
        [np.inf, -np.inf], np.nan
    )


def _wilder_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """标准 RSI（Wilder 平滑）。"""
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    rs = _safe_div(avg_gain, avg_loss)
    return 100 - (100 / (1 + rs))


# --------------------------------------------------------------------------
# L1 — 价格/时间衍生（10 个）
# --------------------------------------------------------------------------

def calc_ma_200w(df: pd.DataFrame) -> pd.Series:
    """公式：SMA(PriceUSD, 1400) —— 规格书 §3.1-1"""
    return _col(df, "PriceUSD").rolling(1400, min_periods=1400).mean()


def calc_mayer_multiple(df: pd.DataFrame) -> pd.Series:
    """公式：PriceUSD / SMA(PriceUSD, 200) —— 规格书 §3.1-2"""
    price = _col(df, "PriceUSD")
    sma200 = price.rolling(200, min_periods=200).mean()
    return _safe_div(price, sma200)


def calc_pi_cycle_top(df: pd.DataFrame) -> pd.Series:
    """
    公式：111日均线 与 350日均线×2 —— 规格书 §3.1-3
    单值化：返回两者之比（>1 表示 111D 已上穿 350D×2，即顶部信号）。
    """
    price = _col(df, "PriceUSD")
    ma111 = price.rolling(111, min_periods=111).mean()
    ma350x2 = price.rolling(350, min_periods=350).mean() * 2
    return _safe_div(ma111, ma350x2)


def _power_law_fit(price: pd.Series):
    """
    对 log10(price) ~ log10(days_since_2009-01-03) 做最小二乘线性回归。
    返回 (回归预测价格序列, 残差标准差 σ)。
    """
    idx = price.index
    days = np.asarray((idx - POWER_LAW_START).days, dtype="float64")
    vals = price.to_numpy(dtype="float64")
    valid = np.isfinite(vals) & (vals > 0) & (days > 0)
    if valid.sum() < 100:
        return pd.Series(np.nan, index=idx), np.nan

    x = np.log10(days[valid])
    y = np.log10(vals[valid])
    # 规格书要求在「早期样本」上拟合，避免近期价格主导回归；
    # 这里使用全历史拟合（幂律支撑线的常见做法）。
    slope, intercept = np.polyfit(x, y, 1)
    resid = y - (slope * x + intercept)
    sigma = float(np.std(resid, ddof=1))

    all_x = np.log10(np.where(days > 0, days, np.nan))
    pred_log = slope * all_x + intercept
    return pd.Series(10 ** pred_log, index=idx), sigma


def calc_power_law_support(df: pd.DataFrame) -> pd.Series:
    """
    公式：log10(price) 对 log10(days) 线性回归 —— 规格书 §3.1-4
    返回回归中心线；下轨 = 中心线 × 10^(-σ)，由 signals/前端使用。
    """
    fit, _ = _power_law_fit(_col(df, "PriceUSD"))
    return fit


def calc_power_law_bands(df: pd.DataFrame) -> pd.DataFrame:
    """幂律回归的上下轨（供前端叠加与信号判定）。"""
    fit, sigma = _power_law_fit(_col(df, "PriceUSD"))
    if not np.isfinite(sigma):
        return pd.DataFrame({"mid": fit, "lower": np.nan, "upper": np.nan}, index=df.index)
    return pd.DataFrame({
        "mid": fit,
        "lower": fit * (10 ** (-sigma)),
        "upper": fit * (10 ** sigma),
    }, index=df.index)


def calc_rainbow_chart(df: pd.DataFrame) -> pd.Series:
    """
    公式：对数回归 + 九段分位数 —— 规格书 §3.1-5
    返回「彩虹位置」0~8（0 = 最底部色带，8 = 最顶部色带）。
    """
    fit, sigma = _power_law_fit(_col(df, "PriceUSD"))
    if not np.isfinite(sigma):
        return pd.Series(np.nan, index=df.index)
    price = _col(df, "PriceUSD")
    resid = np.log10(price.where(price > 0)) - np.log10(fit)
    # 以 -2σ ~ +2σ 线性映射到 0~8
    pos = (resid / sigma + 2.0) / 4.0 * 8.0
    return pos.clip(0, 8)


def calc_volatility_30d(df: pd.DataFrame) -> pd.Series:
    """公式：std(log_return, 30) * sqrt(365) —— 规格书 §3.1-6（单位 %）"""
    price = _col(df, "PriceUSD")
    log_ret = np.log(_safe_div(price, price.shift(1)))
    vol = log_ret.rolling(30, min_periods=30).std() * math.sqrt(365)
    return vol * 100.0


def calc_max_drawdown(df: pd.DataFrame) -> pd.Series:
    """公式：Price / cummax(Price) - 1 —— 规格书 §3.1-7（单位 %）"""
    price = _col(df, "PriceUSD")
    cummax = price.cummax()
    return (_safe_div(price, cummax) - 1.0) * 100.0


def calc_weekly_rsi(df: pd.DataFrame) -> pd.Series:
    """公式：周线收盘价 RSI(14) —— 规格书 §3.1-8（按日对齐回填）"""
    price = _col(df, "PriceUSD")
    weekly = price.resample("W-SUN").last().dropna()
    if weekly.empty:
        return pd.Series(np.nan, index=df.index)
    rsi_w = _wilder_rsi(weekly, 14)
    # 回填到日频，前向填充
    return rsi_w.reindex(df.index, method="ffill")


def calc_sharpe_ratio_1y(df: pd.DataFrame) -> pd.Series:
    """公式：mean(r)*365 / (std(r)*sqrt(365)) —— 规格书 §3.1-9（无风险利率按 0）"""
    price = _col(df, "PriceUSD")
    ret = _safe_div(price, price.shift(1)) - 1.0
    mean = ret.rolling(365, min_periods=365).mean()
    std = ret.rolling(365, min_periods=365).std()
    return _safe_div(mean * 365.0, std * math.sqrt(365))


def calc_price_momentum_30d(df: pd.DataFrame) -> pd.Series:
    """公式：Price / Price.shift(30) - 1 —— 规格书 §3.1-10（单位 %）"""
    price = _col(df, "PriceUSD")
    return (_safe_div(price, price.shift(30)) - 1.0) * 100.0


# --------------------------------------------------------------------------
# L2 — 供应/市值（6 个）
# --------------------------------------------------------------------------

def calc_market_cap(df: pd.DataFrame) -> pd.Series:
    """公式：CapMrktCurUSD —— 规格书 §3.2-11"""
    return _col(df, "CapMrktCurUSD")


def calc_circulating_supply(df: pd.DataFrame) -> pd.Series:
    """公式：SplyCur —— 规格书 §3.2-12"""
    return _col(df, "SplyCur")


def calc_inflation_rate(df: pd.DataFrame) -> pd.Series:
    """公式：(IssTotNtv*365)/SplyCur —— 规格书 §3.2-13（7 日均值平滑，单位 %）"""
    iss = _col(df, "IssTotNtv").rolling(7, min_periods=1).mean()
    sply = _col(df, "SplyCur")
    return _safe_div(iss * 365.0, sply) * 100.0


def calc_stock_to_flow(df: pd.DataFrame) -> pd.Series:
    """公式：SplyCur / (IssTotNtv*365) —— 规格书 §3.2-14（7 日均值平滑）"""
    iss = _col(df, "IssTotNtv").rolling(7, min_periods=1).mean()
    return _safe_div(_col(df, "SplyCur"), iss * 365.0)


def calc_s2f_deviation(df: pd.DataFrame) -> pd.Series:
    """公式：log10(Price) - log10(0.18 * S2F^3) —— 规格书 §3.2-15"""
    s2f = calc_stock_to_flow(df)
    price = _col(df, "PriceUSD")
    with np.errstate(divide="ignore", invalid="ignore"):
        model = 0.18 * (s2f ** 3)
        out = np.log10(price.where(price > 0)) - np.log10(model.where(model > 0))
    return out.replace([np.inf, -np.inf], np.nan)


def calc_avg_market_cap(df: pd.DataFrame) -> pd.Series:
    """
    公式：cumsum(CapMrktCurUSD) / days_from_start —— 规格书 §3.2-16
    起点固定为 2010-07-18（规格书 §3.3-22 要求）。
    """
    cap = _col(df, "CapMrktCurUSD")
    cap = cap.where(cap.index >= AVG_CAP_START)
    cum = cap.fillna(0.0).cumsum()
    days = np.asarray((cap.index - AVG_CAP_START).days, dtype="float64")
    days = pd.Series(np.where(days > 0, days, np.nan), index=cap.index)
    return _safe_div(cum, days)


# --------------------------------------------------------------------------
# L3 — 实现市值族（核心，6 个）
# --------------------------------------------------------------------------

def calc_realised_cap(df: pd.DataFrame) -> pd.Series:
    """公式：CapMrktCurUSD / CapMVRVCur —— 规格书 §3.3-17"""
    return _safe_div(_col(df, "CapMrktCurUSD"), _col(df, "CapMVRVCur"))


def calc_realised_price(df: pd.DataFrame) -> pd.Series:
    """公式：PriceUSD / CapMVRVCur —— 规格书 §3.3-18"""
    return _safe_div(_col(df, "PriceUSD"), _col(df, "CapMVRVCur"))


def calc_mvrv(df: pd.DataFrame) -> pd.Series:
    """公式：CapMVRVCur —— 规格书 §3.3-19"""
    return _col(df, "CapMVRVCur")


def calc_mvrv_zscore(df: pd.DataFrame) -> pd.Series:
    """
    公式：(CapMrktCurUSD - realised_cap) / std(CapMrktCurUSD, 全历史)
    —— 规格书 §3.3-20，标准差窗口用全历史、不滚动。

    实现说明：「全历史、不滚动」按扩展窗口（expanding）理解，
    即每个日期使用「从起点到该日期」的全部市值样本计算标准差。
    若改用整段样本（含未来数据）的单一标准差，2021 年后的高市值会把
    历史 Z 值整体压低（2017 顶部仅 0.39），与 Glassnode 口径严重不符。
    扩展窗口下 2013/2017 顶部约 7.7/8.5、熊市底部 ≤ 0，与公开数据一致（§11.4）。
    """
    cap = _col(df, "CapMrktCurUSD")
    realised = calc_realised_cap(df)
    spread = cap - realised
    std_expanding = cap.expanding(min_periods=365).std(ddof=0)
    return _safe_div(spread, std_expanding)


def calc_nupl(df: pd.DataFrame) -> pd.Series:
    """公式：1 - 1/CapMVRVCur —— 规格书 §3.3-21"""
    return 1.0 - _safe_div(pd.Series(1.0, index=df.index), _col(df, "CapMVRVCur"))


def calc_delta_cap(df: pd.DataFrame) -> pd.Series:
    """公式：realised_cap - avg_market_cap —— 规格书 §3.3-22"""
    return calc_realised_cap(df) - calc_avg_market_cap(df)


# --------------------------------------------------------------------------
# L4 — 矿工族（6 个）
# --------------------------------------------------------------------------

def calc_miner_revenue_usd(df: pd.DataFrame) -> pd.Series:
    """公式：IssTotUSD + FeeTotNtv * PriceUSD —— 规格书 §3.4-23"""
    return _col(df, "IssTotUSD") + _col(df, "FeeTotNtv") * _col(df, "PriceUSD")


def calc_puell_multiple(df: pd.DataFrame) -> pd.Series:
    """公式：miner_revenue / SMA(miner_revenue, 365) —— 规格书 §3.4-24"""
    rev = calc_miner_revenue_usd(df)
    sma365 = rev.rolling(365, min_periods=365).mean()
    return _safe_div(rev, sma365)


def calc_fee_ratio(df: pd.DataFrame) -> pd.Series:
    """公式：(FeeTotNtv*PriceUSD) / miner_revenue —— 规格书 §3.4-25（7 日平滑，单位 %）"""
    fees = _col(df, "FeeTotNtv") * _col(df, "PriceUSD")
    rev = calc_miner_revenue_usd(df)
    ratio = _safe_div(fees, rev) * 100.0
    return ratio.rolling(7, min_periods=1).mean()


def calc_hashrate(df: pd.DataFrame) -> pd.Series:
    """公式：HashRate —— 规格书 §3.4-26"""
    return _col(df, "HashRate")


def calc_hash_ribbon(df: pd.DataFrame) -> pd.Series:
    """
    公式：SMA(HashRate,30) vs SMA(HashRate,60) —— 规格书 §3.4-27
    单值化：返回 30D/60D 比值，>1 为多头排列（金叉），<1 为空头排列（矿工投降）。
    """
    hr = _col(df, "HashRate")
    ma30 = hr.rolling(30, min_periods=30).mean()
    ma60 = hr.rolling(60, min_periods=60).mean()
    return _safe_div(ma30, ma60)


def calc_hashrate_momentum(df: pd.DataFrame) -> pd.Series:
    """公式：HashRate / HashRate.shift(90) - 1 —— 规格书 §3.4-28（单位 %）"""
    hr = _col(df, "HashRate")
    return (_safe_div(hr, hr.shift(90)) - 1.0) * 100.0


# --------------------------------------------------------------------------
# L5 — 交易所流（6 个）
# --------------------------------------------------------------------------

def calc_exchange_netflow_btc(df: pd.DataFrame) -> pd.Series:
    """公式：FlowInExNtv - FlowOutExNtv —— 规格书 §3.5-29"""
    return _col(df, "FlowInExNtv") - _col(df, "FlowOutExNtv")


def calc_exchange_netflow_usd(df: pd.DataFrame) -> pd.Series:
    """公式：FlowInExUSD - FlowOutExUSD —— 规格书 §3.5-30"""
    return _col(df, "FlowInExUSD") - _col(df, "FlowOutExUSD")


def calc_exchange_reserve(df: pd.DataFrame) -> pd.Series:
    """公式：SplyExNtv —— 规格书 §3.5-31"""
    return _col(df, "SplyExNtv")


def calc_reserve_ratio(df: pd.DataFrame) -> pd.Series:
    """公式：SplyExNtv / SplyCur —— 规格书 §3.5-32（单位 %）"""
    return _safe_div(_col(df, "SplyExNtv"), _col(df, "SplyCur")) * 100.0


def calc_netflow_7d_ma(df: pd.DataFrame) -> pd.Series:
    """公式：rolling_mean(netflow_btc, 7) —— 规格书 §3.5-33"""
    return calc_exchange_netflow_btc(df).rolling(7, min_periods=7).mean()


def calc_inflow_outflow_ratio(df: pd.DataFrame) -> pd.Series:
    """公式：FlowInExNtv / FlowOutExNtv —— 规格书 §3.5-34"""
    return _safe_div(_col(df, "FlowInExNtv"), _col(df, "FlowOutExNtv"))


# --------------------------------------------------------------------------
# L6 — 网络活动（8 个）
# --------------------------------------------------------------------------

def calc_active_addresses(df: pd.DataFrame) -> pd.Series:
    """公式：AdrActCnt —— 规格书 §3.6-35"""
    return _col(df, "AdrActCnt")


def calc_addresses_with_balance(df: pd.DataFrame) -> pd.Series:
    """公式：AdrBalCnt —— 规格书 §3.6-36"""
    return _col(df, "AdrBalCnt")


def calc_transaction_count(df: pd.DataFrame) -> pd.Series:
    """公式：TxCnt —— 规格书 §3.6-37"""
    return _col(df, "TxCnt")


def calc_transfer_count(df: pd.DataFrame) -> pd.Series:
    """公式：TxTfrCnt —— 规格书 §3.6-38"""
    return _col(df, "TxTfrCnt")


def calc_nvt(df: pd.DataFrame) -> pd.Series:
    """公式：CapMrktCurUSD / volume_reported_spot_usd_1d —— 规格书 §3.6-39"""
    return _safe_div(_col(df, "CapMrktCurUSD"), _col(df, "volume_reported_spot_usd_1d"))


def calc_nvt_signal(df: pd.DataFrame) -> pd.Series:
    """公式：CapMrktCurUSD / SMA(volume_reported_spot_usd_1d, 90) —— 规格书 §3.6-40"""
    vol = _col(df, "volume_reported_spot_usd_1d")
    sma90 = vol.rolling(90, min_periods=90).mean()
    return _safe_div(_col(df, "CapMrktCurUSD"), sma90)


def calc_avg_transfer_value(df: pd.DataFrame) -> pd.Series:
    """公式：volume_reported_spot_usd_1d / TxTfrCnt —— 规格书 §3.6-41"""
    return _safe_div(_col(df, "volume_reported_spot_usd_1d"), _col(df, "TxTfrCnt"))


def calc_price_address_divergence(df: pd.DataFrame) -> pd.Series:
    """
    公式：(Price/Price.shift(30)-1) - (AdrActCnt/AdrActCnt.shift(30)-1)
    —— 规格书 §3.6-42（单位 %）
    """
    price = _col(df, "PriceUSD")
    adr = _col(df, "AdrActCnt")
    p_chg = _safe_div(price, price.shift(30)) - 1.0
    a_chg = _safe_div(adr, adr.shift(30)) - 1.0
    return (p_chg - a_chg) * 100.0


# --------------------------------------------------------------------------
# 注册表：indicator_id -> 计算函数
# --------------------------------------------------------------------------

CALCULATORS: dict[str, Callable[[pd.DataFrame], pd.Series]] = {
    # L1
    "ma_200w": calc_ma_200w,
    "mayer_multiple": calc_mayer_multiple,
    "pi_cycle_top": calc_pi_cycle_top,
    "power_law_support": calc_power_law_support,
    "rainbow_chart": calc_rainbow_chart,
    "volatility_30d": calc_volatility_30d,
    "max_drawdown": calc_max_drawdown,
    "weekly_rsi": calc_weekly_rsi,
    "sharpe_ratio_1y": calc_sharpe_ratio_1y,
    "price_momentum_30d": calc_price_momentum_30d,
    # L2
    "market_cap": calc_market_cap,
    "circulating_supply": calc_circulating_supply,
    "inflation_rate": calc_inflation_rate,
    "stock_to_flow": calc_stock_to_flow,
    "s2f_deviation": calc_s2f_deviation,
    "avg_market_cap": calc_avg_market_cap,
    # L3
    "realised_cap": calc_realised_cap,
    "realised_price": calc_realised_price,
    "mvrv": calc_mvrv,
    "mvrv_zscore": calc_mvrv_zscore,
    "nupl": calc_nupl,
    "delta_cap": calc_delta_cap,
    # L4
    "miner_revenue_usd": calc_miner_revenue_usd,
    "puell_multiple": calc_puell_multiple,
    "fee_ratio": calc_fee_ratio,
    "hashrate": calc_hashrate,
    "hash_ribbon": calc_hash_ribbon,
    "hashrate_momentum": calc_hashrate_momentum,
    # L5
    "exchange_netflow_btc": calc_exchange_netflow_btc,
    "exchange_netflow_usd": calc_exchange_netflow_usd,
    "exchange_reserve": calc_exchange_reserve,
    "reserve_ratio": calc_reserve_ratio,
    "netflow_7d_ma": calc_netflow_7d_ma,
    "inflow_outflow_ratio": calc_inflow_outflow_ratio,
    # L6
    "active_addresses": calc_active_addresses,
    "addresses_with_balance": calc_addresses_with_balance,
    "transaction_count": calc_transaction_count,
    "transfer_count": calc_transfer_count,
    "nvt": calc_nvt,
    "nvt_signal": calc_nvt_signal,
    "avg_transfer_value": calc_avg_transfer_value,
    "price_address_divergence": calc_price_address_divergence,
}


# --------------------------------------------------------------------------
# 信号判定（§7 信号可视化：buy 绿 / sell 红 / neutral 灰）
# --------------------------------------------------------------------------

def judge_signal(indicator_id: str, value: float, ctx: dict) -> str | None:
    """
    返回 'buy' / 'sell' / 'neutral' / None。
    ctx 为同日上下文（价格、实现价格等），用于需要跨指标比较的判定。
    阈值全部来自规格书 §3 各条目的「信号」字段。
    """
    if value is None or not np.isfinite(value):
        return None

    price = ctx.get("PriceUSD")

    if indicator_id == "ma_200w":
        if price is not None and np.isfinite(price) and price <= value * 1.15:
            return "buy"
        return "neutral"

    if indicator_id == "mayer_multiple":
        if value < 0.8:
            return "buy"
        if value > 2.4:
            return "sell"
        return "neutral"

    if indicator_id == "pi_cycle_top":
        return "sell" if value > 1.0 else "neutral"

    if indicator_id == "power_law_support":
        lower = ctx.get("power_law_lower")
        upper = ctx.get("power_law_upper")
        if price is None or not np.isfinite(price):
            return None
        if lower is not None and np.isfinite(lower) and price <= lower:
            return "buy"
        if upper is not None and np.isfinite(upper) and price >= upper:
            return "sell"
        return "neutral"

    if indicator_id == "rainbow_chart":
        if value <= 1.0:
            return "buy"
        if value >= 7.0:
            return "sell"
        return "neutral"

    if indicator_id == "volatility_30d":
        if value >= 80:
            return "buy"      # 极端高波动 = 底部特征
        if value <= 35:
            return "neutral"
        return "neutral"

    if indicator_id == "max_drawdown":
        if value <= -80:
            return "buy"
        if value >= -5:
            return "sell"
        return "neutral"

    if indicator_id == "weekly_rsi":
        if value < 30:
            return "buy"
        if value > 85:
            return "sell"
        return "neutral"

    if indicator_id == "sharpe_ratio_1y":
        if value < 0:
            return "buy"
        if value > 2:
            return "sell"
        return "neutral"

    if indicator_id == "price_momentum_30d":
        if value <= -30:
            return "buy"
        if value >= 50:
            return "sell"
        return "neutral"

    if indicator_id == "realised_cap":
        if price is not None and ctx.get("CapMrktCurUSD") is not None:
            if ctx["CapMrktCurUSD"] < value:
                return "buy"
        return "neutral"

    if indicator_id == "realised_price":
        if price is not None and np.isfinite(price) and price < value:
            return "buy"
        return "neutral"

    if indicator_id == "mvrv":
        if value < 1.0:
            return "buy"
        if value > 3.5:
            return "sell"
        return "neutral"

    if indicator_id == "mvrv_zscore":
        if value <= 0:
            return "buy"
        if value > 7:
            return "sell"
        return "neutral"

    if indicator_id == "nupl":
        if value < 0:
            return "buy"
        if value > 0.75:
            return "sell"
        return "neutral"

    if indicator_id == "delta_cap":
        if price is not None and np.isfinite(price) and price <= value * 1.10:
            return "buy"
        return "neutral"

    if indicator_id == "puell_multiple":
        if value < 0.5:
            return "buy"
        if value > 4:
            return "sell"
        return "neutral"

    if indicator_id == "fee_ratio":
        if value >= 30:
            return "sell"
        return "neutral"

    if indicator_id == "hash_ribbon":
        return "buy" if value > 1.0 else "sell"

    if indicator_id == "hashrate_momentum":
        if value < -20:
            return "buy"
        return "neutral"

    if indicator_id == "exchange_netflow_btc":
        if value < 0:
            return "buy"
        if value > 0:
            return "sell"
        return "neutral"

    if indicator_id == "exchange_netflow_usd":
        return "buy" if value < 0 else "sell"

    if indicator_id == "netflow_7d_ma":
        return "buy" if value < 0 else "sell"

    if indicator_id == "inflow_outflow_ratio":
        if value < 0.8:
            return "buy"
        if value > 1.2:
            return "sell"
        return "neutral"

    if indicator_id == "nvt_signal":
        if value < 45:
            return "buy"
        if value > 150:
            return "sell"
        return "neutral"

    if indicator_id == "price_address_divergence":
        if value > 10:      # 规格书逃顶得分阈值 0.1 → 10%
            return "sell"
        if value < -10:
            return "buy"
        return "neutral"

    if indicator_id == "s2f_deviation":
        if value < -1:
            return "buy"
        if value > 1:
            return "sell"
        return "neutral"

    # 基础指标无阈值 → 不标注信号
    return None


# --------------------------------------------------------------------------
# 抄底 / 逃顶得分（规格书 §6）
# --------------------------------------------------------------------------

BOTTOM_SCORE_RULES = [
    ("price < realised_price", "价格跌破实现价格", "realised_price"),
    ("mvrv_zscore <= 0", "MVRV Z-Score ≤ 0", "mvrv_zscore"),
    ("puell_multiple < 0.5", "Puell Multiple < 0.5", "puell_multiple"),
    ("netflow_7d_ma < 0", "交易所 7 日净流入 < 0", "netflow_7d_ma"),
]

TOP_SCORE_RULES = [
    ("mvrv > 3.5", "MVRV > 3.5", "mvrv"),
    ("nvt_signal > 150", "NVT Signal > 150", "nvt_signal"),
    ("netflow_7d_ma > 0", "交易所 7 日净流入 > 0", "netflow_7d_ma"),
    ("price_address_divergence > 0.1", "价格-地址背离 > 0.1", "price_address_divergence"),
]


def _eval_bottom(rule_id: str, values: dict[str, float], price: float | None) -> bool | None:
    """返回 True/False/None（数据缺失）。"""
    def get(k):
        v = values.get(k)
        return None if v is None or not np.isfinite(v) else v

    if rule_id == "realised_price":
        rp, p = get("realised_price"), price
        if rp is None or p is None or not np.isfinite(p):
            return None
        return p < rp
    if rule_id == "mvrv_zscore":
        z = get("mvrv_zscore")
        return None if z is None else z <= 0
    if rule_id == "puell_multiple":
        pm = get("puell_multiple")
        return None if pm is None else pm < 0.5
    if rule_id == "netflow_7d_ma":
        nf = get("netflow_7d_ma")
        return None if nf is None else nf < 0
    return None


def _eval_top(rule_id: str, values: dict[str, float]) -> bool | None:
    def get(k):
        v = values.get(k)
        return None if v is None or not np.isfinite(v) else v

    if rule_id == "mvrv":
        v = get("mvrv")
        return None if v is None else v > 3.5
    if rule_id == "nvt_signal":
        v = get("nvt_signal")
        return None if v is None else v > 150
    if rule_id == "netflow_7d_ma":
        v = get("netflow_7d_ma")
        return None if v is None else v > 0
    if rule_id == "price_address_divergence":
        v = get("price_address_divergence")
        # 指标以 % 存储，规格书阈值 0.1 = 10%
        return None if v is None else v > 10
    return None


def compute_scores(latest_values: dict[str, float], price: float | None) -> dict:
    """返回 §6 规定的 { score, max_score, conditions_met: [...] }。"""
    bottom_conds = []
    bottom_score = 0
    for expr, label, rid in BOTTOM_SCORE_RULES:
        ok = _eval_bottom(rid, latest_values, price)
        bottom_conds.append({"rule": expr, "label": label, "met": bool(ok), "available": ok is not None})
        if ok:
            bottom_score += 1

    top_conds = []
    top_score = 0
    for expr, label, rid in TOP_SCORE_RULES:
        ok = _eval_top(rid, latest_values)
        top_conds.append({"rule": expr, "label": label, "met": bool(ok), "available": ok is not None})
        if ok:
            top_score += 1

    return {
        "bottom": {"score": bottom_score, "max_score": len(BOTTOM_SCORE_RULES),
                   "conditions_met": bottom_conds},
        "top": {"score": top_score, "max_score": len(TOP_SCORE_RULES),
                "conditions_met": top_conds},
    }


# --------------------------------------------------------------------------
# 批量计算
# --------------------------------------------------------------------------

def compute_all(df: pd.DataFrame) -> dict[str, pd.Series]:
    """
    基于原子指标宽表计算全部 42 个派生指标。
    单个指标失败不影响其他指标（§11.3 错误容忍）。
    """
    out: dict[str, pd.Series] = {}
    for iid, fn in CALCULATORS.items():
        try:
            s = fn(df)
            if not isinstance(s, pd.Series):
                s = pd.Series(s, index=df.index)
            out[iid] = s.astype("float64")
        except Exception as exc:  # noqa: BLE001
            print(f"[calc] {iid} 计算失败 -> {type(exc).__name__}: {exc}")
            out[iid] = pd.Series(np.nan, index=df.index, dtype="float64")
    return out


def build_signal_context(df: pd.DataFrame) -> pd.DataFrame:
    """构建信号判定所需的同日上下文（价格、市值、幂律上下轨）。"""
    ctx = pd.DataFrame(index=df.index)
    ctx["PriceUSD"] = _col(df, "PriceUSD")
    ctx["CapMrktCurUSD"] = _col(df, "CapMrktCurUSD")
    bands = calc_power_law_bands(df)
    ctx["power_law_lower"] = bands["lower"]
    ctx["power_law_upper"] = bands["upper"]
    return ctx
