/**
 * i18n.js — 国际化扩展点（规格书 §11.7：先做中文版，预留 i18n 扩展）
 *
 * 目前仅提供 zh-CN。后续新增语言只需在 MESSAGES 里追加一个 locale，
 * 并把指标元数据改为从后端按 lang 返回即可，组件层无需改动。
 */

const MESSAGES = {
  'zh-CN': {
    siteTitle: '链上指标看板',
    siteSubtitle: 'BTC / ETH · 42 个链上指标 · 数据每日更新',
    searchPlaceholder: '搜索指标名称 / 英文名 / 公式…',
    allLayers: '全部分类',
    latestData: '最新数据',
    bottomScore: '抄底得分',
    topScore: '逃顶得分',
    price: '价格',
    indicatorList: '指标列表',
    loading: '加载中…',
    loadFailed: '加载失败',
    retry: '重试',
    noData: '暂无数据',
    logScale: '对数坐标',
    linearScale: '线性坐标',
    overlay: '叠加对比',
    none: '无',
    fullHistory: '全部历史',
    recent180: '近 180 天',
    recent3y: '近 3 年',
    formula: '计算公式',
    deps: '依赖原子指标',
    signalBuy: '买入 / 抄底信号',
    signalSell: '卖出 / 逃顶信号',
    caveat: '注意事项',
    historyNote: '历史表现',
    unit: '单位',
    layer: '所属层级',
    signalBuyTag: '买入信号',
    signalSellTag: '卖出信号',
    signalNeutralTag: '中性',
    conditionsMet: '满足条件',
    dataDate: '数据日期',
    backToTop: '回到顶部',
    expandAll: '展开全部',
    footerSource: '数据来源：Coin Metrics Community API',
  },
}

let currentLocale = 'zh-CN'

export function setLocale(locale) {
  if (MESSAGES[locale]) currentLocale = locale
}

export function getLocale() {
  return currentLocale
}

export function t(key, fallback) {
  return MESSAGES[currentLocale]?.[key] ?? fallback ?? key
}

export const LAYER_LABELS = {
  L1: { name: '价格/时间衍生', desc: '纯粹由价格序列导出的趋势与风险指标' },
  L2: { name: '供应/市值', desc: '总量、增发与稀缺性度量' },
  L3: { name: '实现市值族', desc: '持仓成本与浮盈浮亏，核心底部/顶部判别' },
  L4: { name: '矿工族', desc: '矿工收入、算力与投降信号' },
  L5: { name: '交易所流', desc: '筹码在交易所与链上之间的迁移' },
  L6: { name: '网络活动', desc: '链上使用强度与估值比率' },
}
