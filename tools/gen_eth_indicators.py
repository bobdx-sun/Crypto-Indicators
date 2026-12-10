"""
一次性脚本：生成 backend/indicators_eth.json

做法：从 BTC 的 indicators.json 派生，剔除 ETH 不适用的指标，
按 ETH 语义改写元数据（矿工→质押/费用销毁、单位 BTC→ETH、阈值说明），
最后追加 ETH 专属指标。

运行：python tools/gen_eth_indicators.py
产物 indicators_eth.json 是正式交付物，本脚本仅用于生成，无需在运行时调用。
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SRC = HERE / "backend" / "indicators.json"
DST = HERE / "backend" / "indicators_eth.json"

# 与 indicators_calc.ETH_EXCLUDED 保持一致
EXCLUDED = {
    "hashrate", "hash_ribbon", "hashrate_momentum",
    "stock_to_flow", "s2f_deviation", "rainbow_chart", "power_law_support",
}

# ---- ETH 元数据覆盖 ----
# 只写需要改的字段；未列出的字段沿用 BTC 版。
OVERRIDES: dict[str, dict] = {
    "ma_200w": {
        "name_cn": "200周均线",
        "caveat": "ETH 历史仅约 10 年（2015-08 起），样本远少于 BTC 的 15 年；"
                  "需 1400 天（约 3.8 年）才有首值，早期数据不足时为空",
        "history_note": "2018-12 与 2022-11 两次熊市底部价格均在该线附近获得支撑",
    },
    "mayer_multiple": {
        "caveat": "BTC 阈值（<0.8 买 / >2.4 卖）不适用于 ETH —— ETH 波动更大，"
                  "历史 Mayer 最高曾达 7.3；本表按 ETH 自身分布标定为 <0.75 / >3.0。"
                  "注意：2021-11 顶部 Mayer 仅 1.56，该指标未能捕获",
        "signal_buy": "Mayer < 0.75（ETH 自身历史底部区）",
        "signal_sell": "Mayer > 3.0（ETH 自身历史顶部区）",
        "history_note": "2017-06 与 2018-01 顶部 Mayer 分别为 7.31 / 3.37，均超过 3.0；"
                        "2018-12、2020-03、2022-11 底部分别为 0.27 / 0.62 / 0.73，均低于 0.75。"
                        "2021-11 顶部仅 1.56，未被捕获",
    },
    "pi_cycle_top": {
        "caveat": "111D/350D×2 的交叉参数为 BTC 标定，ETH 上仅捕获过 2 次顶部；"
                  "已存比值，>1 表示 111D 上穿 350D×2",
        "history_note": "2017-06 与 2021-05 顶部比值分别为 1.24 / 1.06，成功捕获；"
                        "2018-01 与 2021-11 顶部仅 0.93 / 0.73，未能捕获",
        "extra_warn": "该指标在 ETH 上仅捕获 2/4 次周期顶部（2018-01 与 2021-11 漏报），可靠性低于 BTC",
    },
    "volatility_30d": {
        "signal_buy": "≥ 110%（ETH 极端高波动，历史底部特征）",
        "caveat": "ETH 波动率显著高于 BTC，BTC 阈值（≥80%）在 ETH 上会长期误报",
    },
    "max_drawdown": {
        "signal_buy": "≤ -88%（ETH 历史最大回撤超过 BTC）",
        "caveat": "ETH 从 2018-01 高点回撤曾超 90%，深于 BTC 的 -80%",
    },
    "price_momentum_30d": {
        "signal_buy": "≤ -45%",
        "signal_sell": "≥ 80%",
        "caveat": "ETH 30 日涨跌幅幅度大于 BTC，阈值按 ETH 分布放宽",
    },
    "circulating_supply": {
        "unit": "ETH",
        "y_axis_label": "ETH",
        "caveat": "ETH 无硬顶供应上限，与 BTC 2100 万枚的固定上限不同；"
                  "合并后供应可能因销毁而通缩",
    },
    "inflation_rate": {
        "caveat": "合并（2022-09-15）前为 PoW 挖矿发行，合并后为质押奖励，"
                  "两者口径不同、不可直接比较；合并后该值大幅下降",
        "history_note": "合并前长期在 4%~8% 区间；合并后降至 1% 以下，并因 EIP-1559 销毁偶尔转负",
    },
    "avg_market_cap": {
        "caveat": "起点取 ETH 首个有市值数据的 2015-08-08（BTC 为 2010-07-18），"
                  "因此与 BTC 的绝对值不可直接比较",
    },
    "realised_cap": {
        "caveat": "Coin Metrics 对 ETH 的实现市值口径基于其地址标签，"
                  "与 Glassnode 的实体调整口径存在差异",
    },
    "mvrv": {
        "signal_buy": "MVRV < 1.0（价格跌破实现价格，历史底部）",
        "signal_sell": "MVRV > 3.5",
        "caveat": "阈值沿用 BTC；ETH 上 MVRV 历史上曾达到更高水平，顶部信号可能偏早",
    },
    "mvrv_zscore": {
        "signal_buy": "≤ 0（市场处于实现市值下方，历史底部）",
        "signal_sell": "> 4.0（ETH 自身历史顶部区）",
        "caveat": "标准差用扩展窗口（从起点到当日），ETH 样本自 2015-08 起，比 BTC 短；"
                  "随样本延长，历史极值会变化。BTC 的逃顶阈值 7 在 ETH 上永不触发"
                  "（ETH 历史最高仅 5.8），故按 ETH 分布标定为 4.0",
        "history_note": "2017-06、2018-01、2021-05 顶部分别为 5.68 / 4.08 / 4.43，均超过 4.0；"
                        "2018-12、2020-03、2022-11 底部分别为 -0.76 / -0.49 / -0.38，均 ≤ 0。"
                        "2021-11 顶部仅 2.66，未被捕获",
    },
    "nupl": {
        "history_note": "2018-12、2022-11 底部 NUPL 均跌破 0（投降区）；"
                        "2018-01、2021-11 顶部均高于 0.75（ euphoria 区）",
    },
    "miner_revenue_usd": {
        "name_cn": "验证者收入（USD）",
        "name_en": "Validator Revenue (USD)",
        "formula": "IssTotUSD + FeeTotNtv * PriceUSD",
        "signal_buy": None,
        "signal_sell": None,
        "caveat": "ETH 已无「矿工」：合并前为 PoW 矿工收入，合并后为质押验证者收入"
                  "（区块奖励 + 优先费）。EIP-1559 的基础费被销毁，不计入验证者收入。"
                  "合并前后口径不同，不可直接比较",
        "history_note": "合并后收入结构从「区块奖励为主」转为「奖励 + 优先费」，"
                        "并随网络活动度波动加大",
        "unit": "USD",
    },
    "puell_multiple": {
        "name_cn": "Puell Multiple（发行收入倍数）",
        "signal_buy": "< 0.4（发行收入远低于年均，熊市底部）",
        "signal_sell": "> 5.0（发行收入远超年均，周期顶部）",
        "caveat": "该指标原为 BTC 矿工抛压设计。ETH 上 IssTotUSD 在合并后是质押奖励，"
                  "语义已变；且 ETH 波动更大，故阈值按 ETH 分布放宽为 0.4 / 5.0。"
                  "合并前后口径不同",
        "history_note": "2018-12 与 2022-11 底部分别为 0.15 / 0.08，均低于 0.4；"
                        "2017-06、2018-01、2021-05 顶部分别为 10.78 / 5.30 / 7.19，均高于 5.0。"
                        "2021-11 顶部仅 2.82，未被捕获",
    },
    "fee_ratio": {
        "caveat": "ETH 上手续费占比长期高于 BTC —— EIP-1559 之后基础费被销毁，"
                  "且合并后发行量下降，导致该比值结构性抬升；与 BTC 对比无意义",
        "signal_sell": "≥ 30%（手续费占比过高 = 网络拥堵/投机过热）",
    },
    "exchange_netflow_btc": {
        "name_cn": "交易所净流入（ETH）",
        "name_en": "Exchange Netflow (ETH)",
        "unit": "ETH",
        "y_axis_label": "ETH",
        "signal_buy": "净流入 < 0（净流出，筹码离开交易所）",
        "signal_sell": "净流入 > 0（筹码流入交易所，潜在抛压）",
    },
    "exchange_reserve": {
        "name_cn": "交易所储备（ETH）",
        "name_en": "Exchange Reserve (ETH)",
        "unit": "ETH",
        "y_axis_label": "ETH",
    },
    "netflow_7d_ma": {
        "name_cn": "交易所 7 日净流入均值（ETH）",
        "name_en": "Exchange Netflow 7D MA (ETH)",
        "unit": "ETH",
        "y_axis_label": "ETH",
    },
    "nvt_signal": {
        "signal_buy": "< 40（链上交易相对市值活跃，历史底部）",
        "signal_sell": "> 90（链上交易相对市值冷清，历史顶部）",
        "caveat": "ETH 交易量结构与 BTC 不同（大量为合约交互与 L2 结算），"
                  "NVT 绝对值与 BTC 不可直接比较；BTC 阈值 160 在 ETH 上仅触发过 1 次，"
                  "故按 ETH 分布标定为 40 / 90",
        "history_note": "2018-12、2020-03、2022-11 底部分别为 25.7 / 11.8 / 21.2，均低于 40；"
                        "2017-06 与 2018-01 顶部分别为 157 / 98，均高于 90。"
                        "2021-11 顶部仅 63，未被捕获",
    },
    "addresses_with_balance": {
        "caveat": "ETH 地址数约 2.1 亿，远多于 BTC，且包含大量智能合约地址，"
                  "与 BTC 口径不可直接比较",
    },
    "transaction_count": {
        "caveat": "ETH 交易包含大量合约调用与 L2 结算，与 BTC 的纯转账交易口径不同",
    },
}

# ---- ETH 专属新增指标 ----
ETH_ONLY = [
    {
        "indicator_id": "block_count",
        "name_cn": "每日出块数",
        "name_en": "Daily Block Count",
        "formula": "BlkCnt",
        "deps": ["BlkCnt"],
        "layer": "L4",
        "signal_buy": None,
        "signal_sell": None,
        "caveat": "合并前出块数随算力波动（约 5,800-6,500 块/日），"
                  "合并后固定为每天 7,200 块（12 秒一个 slot）。两者不可直接比较",
        "history_note": "合并后出块数恒定，该指标在合并后已无信息量，仅用于回看历史",
        "chart_type": "line",
        "y_axis_label": "块",
        "unit": "块",
        "display_order": 4700,
        "is_active": True,
    },
    {
        "indicator_id": "block_interval",
        "name_cn": "平均出块间隔",
        "name_en": "Average Block Interval",
        "formula": "86400 / BlkCnt",
        "deps": ["BlkCnt"],
        "layer": "L4",
        "signal_buy": None,
        "signal_sell": "> 20 秒（出块异常缓慢，网络不稳定）",
        "caveat": "合并前约 13-14 秒且波动大；合并后稳定 12 秒。"
                  "合并后该值基本恒定，信号意义有限，主要用于观察网络稳定性",
        "history_note": "合并前常在 13-15 秒波动；合并后稳定在 12 秒附近",
        "chart_type": "line",
        "y_axis_label": "秒",
        "unit": "秒",
        "display_order": 4800,
        "is_active": True,
    },
    {
        "indicator_id": "fee_per_tx_usd",
        "name_cn": "单笔交易平均手续费",
        "name_en": "Average Fee per Transaction (USD)",
        "formula": "(FeeTotNtv * PriceUSD) / TxCnt",
        "deps": ["FeeTotNtv", "PriceUSD", "TxCnt"],
        "layer": "L4",
        "signal_buy": "< 0.5 USD（网络空闲）",
        "signal_sell": "> 20 USD（网络拥堵，投机过热）",
        "caveat": "Gas 价格飙升时该值会急涨，是网络拥堵的直接体现；"
                  "但拥堵不等于顶部（牛市中期也常拥堵）",
        "history_note": "2018-01、2021-05、2021-11 等投机高峰均出现明显尖峰",
        "chart_type": "line",
        "y_axis_label": "USD",
        "unit": "USD",
        "display_order": 4900,
        "is_active": True,
    },
    {
        "indicator_id": "net_issuance",
        "name_cn": "近似净发行量",
        "name_en": "Approximate Net Issuance",
        "formula": "IssTotNtv - FeeTotNtv",
        "deps": ["IssTotNtv", "FeeTotNtv"],
        "layer": "L2",
        "signal_buy": "净发行 < 0（销毁大于发行 = 通缩）",
        "signal_sell": None,
        "caveat": "重要：社区版无 SplyBurntNtv（精确销毁量）字段，"
                  "这里用「发行 - 全部手续费」近似。实际只有 EIP-1559 的基础费被销毁，"
                  "优先费归验证者，因此真实净发行量高于本近似值（通缩程度被高估）",
        "history_note": "合并后发行量骤降，网络活跃时该值常为负（通缩）",
        "chart_type": "line",
        "y_axis_label": "ETH",
        "unit": "ETH",
        "display_order": 2700,
        "is_active": True,
    },
    {
        "indicator_id": "supply_growth_1y",
        "name_cn": "年度供应增长率",
        "name_en": "1-Year Supply Growth",
        "formula": "SplyCur / SplyCur.shift(365) - 1",
        "deps": ["SplyCur"],
        "layer": "L2",
        "signal_buy": "< 0（供应收缩，通缩）",
        "signal_sell": "> 3%（高通胀）",
        "caveat": "ETH 供应无硬顶，与 BTC 的固定 2100 万上限完全不同；"
                  "合并后该值大幅下降并在活跃期转负",
        "history_note": "合并前长期为正（通胀）；合并后降至 1% 以下并多次转负",
        "chart_type": "line",
        "y_axis_label": "%",
        "unit": "%",
        "display_order": 2800,
        "is_active": True,
    },
    {
        "indicator_id": "tx_per_active_address",
        "name_cn": "人均交易笔数",
        "name_en": "Transactions per Active Address",
        "formula": "TxCnt / AdrActCnt",
        "deps": ["TxCnt", "AdrActCnt"],
        "layer": "L6",
        "signal_buy": "< 1.5（活跃地址多但交易少，投机降温）",
        "signal_sell": "> 6（单地址高频交易，过热）",
        "caveat": "ETH 大量交易来自智能合约与 L2 结算，该比值结构性高于 BTC，"
                  "与 BTC 不可直接比较",
        "history_note": "投机高峰期该比值明显抬升，熊市期间回落",
        "chart_type": "line",
        "y_axis_label": "笔",
        "unit": "笔",
        "display_order": 6900,
        "is_active": True,
    },
    {
        "indicator_id": "staking_like_ratio",
        "name_cn": "年化发行率（质押收益率近似）",
        "name_en": "Annualized Issuance Rate (Staking Yield Proxy)",
        "formula": "(IssTotNtv * 365) / SplyCur",
        "deps": ["IssTotNtv", "SplyCur"],
        "layer": "L4",
        "signal_buy": None,
        "signal_sell": None,
        "caveat": "ETH 转 PoS 后 IssTotNtv 全部来自质押奖励，故该值近似等于质押年化收益率。"
                  "合并前该值为 PoW 挖矿发行率，两者不可比较。"
                  "社区版无质押量字段，无法计算真实质押率",
        "history_note": "合并前约 4%-8%（挖矿发行）；合并后降至约 0.5%-1%（质押奖励）",
        "chart_type": "line",
        "y_axis_label": "%",
        "unit": "%",
        "display_order": 5000,
        "is_active": True,
    },
]


def main() -> None:
    src = json.loads(SRC.read_text(encoding="utf-8"))
    out: list[dict] = []

    for item in src:
        iid = item["indicator_id"]
        if iid in EXCLUDED:
            continue
        merged = dict(item)
        merged.update(OVERRIDES.get(iid, {}))
        out.append(merged)

    out.extend(ETH_ONLY)
    out.sort(key=lambda x: x.get("display_order", 9999))

    DST.write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(f"BTC 原指标数: {len(src)}")
    print(f"剔除: {len(src) - len([i for i in src if i['indicator_id'] not in EXCLUDED])} 个 -> "
          f"{sorted(EXCLUDED)}")
    print(f"ETH 专属新增: {len(ETH_ONLY)} 个")
    print(f"ETH 指标总数: {len(out)}  ->  {DST}")


if __name__ == "__main__":
    main()
