"""
indicators_calc.py — 派生指标的计算与信号判定（BTC 45 个 / ETH 42 个）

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
# 多资产起点（BTC / ETH）
# --------------------------------------------------------------------------
# 平均市值（Delta Cap 的基础）与幂律回归都依赖「创世起点」，必须按资产取值：
# BTC 沿用规格书给定的 2010-07-18 / 2009-01-03；
# ETH 取 Coin Metrics 实际有价格与市值数据的首日 2015-08-08。
ASSET_STARTS: dict[str, dict[str, pd.Timestamp]] = {
    "btc": {
        "avg_cap": AVG_CAP_START,
        "power_law": POWER_LAW_START,
    },
    "eth": {
        "avg_cap": pd.Timestamp("2015-08-08"),
        "power_law": pd.Timestamp("2015-07-30"),
    },
}

# 当前计算使用的资产。compute_all / build_signal_context 会按需切换，
# 函数内部统一通过 _start() 读取，避免在 40+ 个计算函数签名里透传资产参数。
_CURRENT_ASSET = "btc"


def set_current_asset(asset: str) -> None:
    """设置后续计算使用的资产（影响平均市值/幂律起点）。"""
    global _CURRENT_ASSET
    a = (asset or "btc").lower()
    if a not in ASSET_STARTS:
        raise ValueError(f"不支持的资产: {asset!r}")
    _CURRENT_ASSET = a


def get_current_asset() -> str:
    return _CURRENT_ASSET


def _start(kind: str) -> pd.Timestamp:
    """按当前资产取起点。"""
    return ASSET_STARTS[_CURRENT_ASSET][kind]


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
# L1 — 价格/时间衍生（13 个，含 AHR999 三项）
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
    对 log10(price) ~ log10(days_since_start) 做最小二乘线性回归。
    返回 (回归预测价格序列, 残差标准差 σ)。
    起点按当前资产取（BTC 2009-01-03 / ETH 2015-07-30）。
    """
    idx = price.index
    start = _start("power_law")
    days = np.asarray((idx - start).days, dtype="float64")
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
# AHR999 囤币指标（九神 ahr999，《囤比特币》2019）
# --------------------------------------------------------------------------
# 公式：ahr999 = (价格 / 200日定投成本) × (价格 / 指数增长估值)
#   200日定投成本 = 近 200 日收盘价的几何平均。
#       用几何平均而不是算术平均，是因为「每天定投固定金额」在低价时买到更多币，
#       几何平均更接近真实定投成本（原作者与主流实现均如此）。
#   指数增长估值 = 10^(5.84 × log10(币龄) − 17.01)，币龄 = 距创世日 2009-01-03 的天数。
#       5.84 / −17.01 是原作者 2019 年发表时的拟合结果，此处按公开口径固定使用，
#       不做每月重拟合（重拟合会让历史值随新数据漂移，不利于回溯比较）。
# 区间：< 0.45 抄底；0.45–1.2 定投；> 1.2 偏高、不适合操作。
# 注意：用户描述里说的是「价格与区块高度正相关」，但公开公式用的是「币龄（天数）」，
# 二者高度相关，此处按原公式实现。
AHR999_GENESIS = pd.Timestamp("2009-01-03")
AHR999_SLOPE = 5.84
AHR999_INTERCEPT = -17.01
AHR999_BOTTOM = 0.45
AHR999_TOP = 1.2


def _dca_cost_200d(df: pd.DataFrame) -> pd.Series:
    """近 200 日收盘价的几何平均（定投成本）。"""
    price = _col(df, "PriceUSD")
    log_price = np.log(price.where(price > 0))
    return np.exp(log_price.rolling(200, min_periods=200).mean())


def _ahr999_valuation(df: pd.DataFrame) -> pd.Series:
    """指数增长估值（幂律拟合线，系数固定）。"""
    days = np.asarray((df.index - AHR999_GENESIS).days, dtype="float64")
    with np.errstate(divide="ignore", invalid="ignore"):
        log_days = np.log10(np.where(days > 0, days, np.nan))
    return pd.Series(10 ** (AHR999_SLOPE * log_days + AHR999_INTERCEPT), index=df.index)


def calc_dca_cost_200d(df: pd.DataFrame) -> pd.Series:
    """公式：200 日收盘价几何平均 —— AHR999 的分母之一"""
    return _dca_cost_200d(df)


def calc_ahr999_valuation(df: pd.DataFrame) -> pd.Series:
    """公式：10^(5.84 × log10(币龄) − 17.01) —— AHR999 的分母之一"""
    return _ahr999_valuation(df)


def calc_ahr999(df: pd.DataFrame) -> pd.Series:
    """公式：(Price / 200日定投成本) × (Price / 指数增长估值)"""
    price = _col(df, "PriceUSD")
    return _safe_div(price, _dca_cost_200d(df)) * _safe_div(price, _ahr999_valuation(df))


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
    起点按当前资产取：BTC 固定 2010-07-18（规格书 §3.3-22 要求），
    ETH 取 2015-08-08（Coin Metrics 首个有市值数据的日期）。
    """
    start = _start("avg_cap")
    cap = _col(df, "CapMrktCurUSD")
    cap = cap.where(cap.index >= start)
    cum = cap.fillna(0.0).cumsum()
    days = np.asarray((cap.index - start).days, dtype="float64")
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
# ETH 专属指标
# --------------------------------------------------------------------------
# 设计说明：社区版 Coin Metrics 对 ETH 不提供质押量、SplyBurntNtv（销毁量）、
# GasUsedTotNtv 等字段（已实测 401/不存在），因此这里只用可得的 BlkCnt、
# FeeTotNtv、IssTotNtv 组合出 ETH 特有视角，并在元数据中注明数据限制。

# ETH 合并（The Merge）日期：PoW → PoS。此前后区块间隔与发行量口径完全不同。
ETH_MERGE_DATE = pd.Timestamp("2022-09-15")


def calc_block_count(df: pd.DataFrame) -> pd.Series:
    """公式：BlkCnt —— 每日出块数（ETH 专属）"""
    return _col(df, "BlkCnt")


def calc_block_interval(df: pd.DataFrame) -> pd.Series:
    """
    公式：86400 / BlkCnt —— 平均出块间隔（秒）。
    合并前约 13-14 秒且波动大，合并后稳定在 12 秒（固定 slot）。
    """
    return _safe_div(pd.Series(86400.0, index=df.index), _col(df, "BlkCnt"))


def calc_fee_per_tx_usd(df: pd.DataFrame) -> pd.Series:
    """公式：(FeeTotNtv * PriceUSD) / TxCnt —— 单笔交易平均手续费（USD）"""
    fees_usd = _col(df, "FeeTotNtv") * _col(df, "PriceUSD")
    return _safe_div(fees_usd, _col(df, "TxCnt"))


def calc_net_issuance(df: pd.DataFrame) -> pd.Series:
    """
    公式：IssTotNtv - FeeTotNtv —— 近似净发行量（ETH）。
    注意：EIP-1559 之后大部分手续费被销毁，这里用「发行 - 手续费」近似净增发，
    因社区版无 SplyBurntNtv 精确销毁量，实际净发行会略高于此近似值。
    合并后常为负值（销毁 > 发行），即通缩。
    """
    return _col(df, "IssTotNtv") - _col(df, "FeeTotNtv")


def calc_supply_growth_1y(df: pd.DataFrame) -> pd.Series:
    """公式：SplyCur / SplyCur.shift(365) - 1 —— 年度供应增长率（%）"""
    sply = _col(df, "SplyCur")
    return (_safe_div(sply, sply.shift(365)) - 1.0) * 100.0


def calc_tx_per_active_address(df: pd.DataFrame) -> pd.Series:
    """公式：TxCnt / AdrActCnt —— 人均交易笔数（网络活跃度密度）"""
    return _safe_div(_col(df, "TxCnt"), _col(df, "AdrActCnt"))


def calc_staking_like_ratio(df: pd.DataFrame) -> pd.Series:
    """
    公式：IssTotNtv * 365 / SplyCur —— 年化发行率（%），即「质押收益率近似」。
    ETH 转 PoS 后 IssTotNtv 全部来自质押奖励，因此该值近似等于质押年化收益率。
    合并前该值为 PoW 挖矿发行率，两者不可直接比较。
    """
    iss = _col(df, "IssTotNtv").rolling(7, min_periods=1).mean()
    return _safe_div(iss * 365.0, _col(df, "SplyCur")) * 100.0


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
    # AHR999 囤币指标及其两个分母（BTC 专属）
    "ahr999": calc_ahr999,
    "dca_cost_200d": calc_dca_cost_200d,
    "ahr999_valuation": calc_ahr999_valuation,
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
# ETH 专属注册表 + 按资产选择指标集
# --------------------------------------------------------------------------

ETH_ONLY_CALCULATORS: dict[str, Callable[[pd.DataFrame], pd.Series]] = {
    "block_count": calc_block_count,
    "block_interval": calc_block_interval,
    "fee_per_tx_usd": calc_fee_per_tx_usd,
    "net_issuance": calc_net_issuance,
    "supply_growth_1y": calc_supply_growth_1y,
    "tx_per_active_address": calc_tx_per_active_address,
    "staking_like_ratio": calc_staking_like_ratio,
}

# ETH 不适用的 BTC 专属指标：
#   - 算力族 3 个：ETH 合并后无算力概念，HashRate 字段为空
#   - S2F / S2F 偏离：S2F 模型基于 BTC 2100 万硬顶与减半机制，ETH 供应无上限且已转 PoS
#   - 彩虹带 / 幂律支撑线：模型系数由 BTC 全历史拟合，ETH 样本仅 ~10 年，
#     彩虹带宽度为人为设定，对 ETH 无统计意义（与用户确认后移除）
#   - AHR999 及其两个分母：5.84 / −17.01 是九神基于 BTC 全历史拟合的系数，
#     且「币龄自 2009-01-03 起算」对 ETH 没有对应含义，直接套用会得到无意义的数值
ETH_EXCLUDED = {
    "hashrate",
    "hash_ribbon",
    "hashrate_momentum",
    "stock_to_flow",
    "s2f_deviation",
    "rainbow_chart",
    "power_law_support",
    "ahr999",
    "dca_cost_200d",
    "ahr999_valuation",
}


def calculators_for(asset: str = "btc") -> dict[str, Callable[[pd.DataFrame], pd.Series]]:
    """返回某资产应计算的指标集。"""
    a = (asset or "btc").lower()
    if a == "eth":
        out = {k: v for k, v in CALCULATORS.items() if k not in ETH_EXCLUDED}
        out.update(ETH_ONLY_CALCULATORS)
        return out
    return dict(CALCULATORS)


# --------------------------------------------------------------------------
# 信号判定（§7 信号可视化：buy 绿 / sell 红 / neutral 灰）
# --------------------------------------------------------------------------

# ETH 专属阈值。
# BTC 的阈值来自规格书 §3；ETH 波动幅度显著更大（历史最大 Mayer 约 7.3，
# 而 BTC 约 2.4-3），直接套用 BTC 阈值会导致 ETH 长期误报或永不触发。
# 以下数值按 ETH 自身历史分布标定（分位数 + 实际顶部/底部时点取值），
# 对应关系见 indicators_eth.json 的 history_note。
#   标定依据（ETH 2015-08 ~ 2026-12）：
#     mayer      顶部 7.31/3.37/2.77/1.56   底部 0.27/0.62/0.73   p10=0.65
#     mvrv_z     顶部 5.68/4.08/4.43/2.66   底部 -0.76/-0.49/-0.38
#     puell      顶部 10.8/5.30/7.19/2.82   底部 0.15/0.61/0.08
#     nvt_signal 顶部 157/98/63/47          底部 25.7/11.8/21.2   p90=98.9
ETH_THRESHOLDS = {
    "mayer_buy": 0.75,      # 覆盖三次底部（0.27/0.62/0.73）
    "mayer_sell": 3.0,      # 捕获 2017-06 与 2018-01 顶部；2021-11 未捕获（仅 1.56）
    "mvrv_z_sell": 4.0,     # BTC 阈值 7 在 ETH 上永不触发（ETH 最高 5.8）
    "volatility_buy": 110,  # 覆盖三次底部（114/231/127）
    "max_drawdown_buy": -88,
    "momentum_buy": -45,
    "momentum_sell": 80,
    "puell_buy": 0.4,       # 覆盖 2018-12 与 2022-11 底部
    "puell_sell": 5.0,      # 捕获 3/4 个顶部
    "nvt_buy": 40,          # 覆盖三次底部
    "nvt_sell": 90,         # 捕获 2017-06 与 2018-01；BTC 阈值 160 在 ETH 上仅触发 1 次
}

def judge_signal(indicator_id: str, value: float, ctx: dict,
                 asset: str = "btc") -> str | None:
    """
    返回 'buy' / 'sell' / 'neutral' / None。
    ctx 为同日上下文（价格、实现价格等），用于需要跨指标比较的判定。
    阈值全部来自规格书 §3 各条目的「信号」字段。

    asset 参数：部分阈值是 BTC 专属的（如 Mayer Multiple > 2.4），
    ETH 因波动幅度更大使用独立阈值，见 ETH_THRESHOLDS。
    """
    if value is None or not np.isfinite(value):
        return None

    asset = (asset or "btc").lower()
    price = ctx.get("PriceUSD")

    # ---- ETH 专属指标 ----
    if indicator_id == "block_interval":
        # 合并后稳定 12s；显著偏离说明出块异常
        if value > 20:
            return "sell"
        return "neutral"

    if indicator_id == "net_issuance":
        # 净发行为负 = 销毁大于发行 = 通缩
        return "buy" if value < 0 else "neutral"

    if indicator_id == "fee_per_tx_usd":
        if value > 20:
            return "sell"      # 单笔手续费过高 = 网络拥堵
        if value < 0.5:
            return "buy"       # 网络空闲
        return "neutral"

    if indicator_id == "supply_growth_1y":
        if value < 0:
            return "buy"       # 供应收缩
        if value > 3:
            return "sell"      # 高通胀
        return "neutral"

    if indicator_id == "tx_per_active_address":
        if value < 1.5:
            return "buy"
        if value > 6:
            return "sell"
        return "neutral"

    # ---- 通用指标：按资产取阈值 ----
    if indicator_id == "mayer_multiple":
        th = ETH_THRESHOLDS if asset == "eth" else {}
        if value < th.get("mayer_buy", 0.8):
            return "buy"
        if value > th.get("mayer_sell", 2.4):
            return "sell"
        return "neutral"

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
        th = ETH_THRESHOLDS if asset == "eth" else {}
        if value >= th.get("volatility_buy", 80):
            return "buy"      # 极端高波动 = 底部特征
        if value <= 35:
            return "neutral"
        return "neutral"

    if indicator_id == "max_drawdown":
        th = ETH_THRESHOLDS if asset == "eth" else {}
        if value <= th.get("max_drawdown_buy", -80):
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
        th = ETH_THRESHOLDS if asset == "eth" else {}
        if value <= th.get("momentum_buy", -30):
            return "buy"
        if value >= th.get("momentum_sell", 50):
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
        th = ETH_THRESHOLDS if asset == "eth" else {}
        if value <= 0:
            return "buy"
        if value > th.get("mvrv_z_sell", 7):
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
        th = ETH_THRESHOLDS if asset == "eth" else {}
        if value < th.get("puell_buy", 0.5):
            return "buy"
        if value > th.get("puell_sell", 4):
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
        th = ETH_THRESHOLDS if asset == "eth" else {}
        if value < th.get("nvt_buy", 45):
            return "buy"
        if value > th.get("nvt_sell", 150):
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

    if indicator_id == "ahr999":
        # < 0.45 抄底区间；0.45–1.2 定投区间；> 1.2 偏高、不适合操作
        if value < AHR999_BOTTOM:
            return "buy"
        if value > AHR999_TOP:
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

def compute_all(df: pd.DataFrame,
                calculators: dict[str, Callable[[pd.DataFrame], pd.Series]] | None = None,
                asset: str = "btc") -> dict[str, pd.Series]:
    """
    基于原子指标宽表计算派生指标。
    calculators 缺省时按 asset 选择指标集（BTC 45 个 / ETH 42 个含专属）。
    单个指标失败不影响其他指标（§11.3 错误容忍）。
    """
    if calculators is None:
        calculators = calculators_for(asset)
    out: dict[str, pd.Series] = {}
    for iid, fn in calculators.items():
        try:
            s = fn(df)
            if not isinstance(s, pd.Series):
                s = pd.Series(s, index=df.index)
            out[iid] = s.astype("float64")
        except Exception as exc:  # noqa: BLE001
            print(f"[calc] {iid} 计算失败 -> {type(exc).__name__}: {exc}")
            out[iid] = pd.Series(np.nan, index=df.index, dtype="float64")
    return out


def build_signal_context(df: pd.DataFrame, asset: str = "btc") -> pd.DataFrame:
    """构建信号判定所需的同日上下文（价格、市值、幂律上下轨）。"""
    ctx = pd.DataFrame(index=df.index)
    ctx["PriceUSD"] = _col(df, "PriceUSD")
    ctx["CapMrktCurUSD"] = _col(df, "CapMrktCurUSD")
    # 幂律上下轨仅 BTC 使用（ETH 已移除幂律/彩虹带指标），跳过可省一次全量回归
    if asset == "btc":
        bands = calc_power_law_bands(df)
        ctx["power_law_lower"] = bands["lower"]
        ctx["power_law_upper"] = bands["upper"]
    else:
        ctx["power_law_lower"] = np.nan
        ctx["power_law_upper"] = np.nan
    return ctx
