/**
 * api.js — 后端 API 封装
 *
 * 开发环境走 Vite 代理（/api -> 127.0.0.1:8000），
 * 生产环境由 FastAPI 同源托管，因此默认使用相对路径。
 */

const API_BASE = import.meta.env.VITE_API_BASE || '/api'

async function request(path, params) {
  const url = new URL(API_BASE + path, window.location.origin)
  if (params) {
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, v)
    })
  }
  const res = await fetch(url.toString())
  if (!res.ok) {
    let detail = `HTTP ${res.status}`
    try {
      const body = await res.json()
      detail = body.detail || detail
    } catch {
      /* 响应不是 JSON，保留状态码 */
    }
    throw new Error(detail)
  }
  return res.json()
}

/**
 * 当前资产（btc | eth）。
 * 用模块级状态 + 订阅回调，让所有 API 调用自动带上 asset，
 * 免得在每个组件里层层透传。
 */
let currentAsset = 'btc'
const listeners = new Set()

export function getAsset() {
  return currentAsset
}

export function setAsset(asset) {
  const a = (asset || 'btc').toLowerCase()
  if (a === currentAsset) return
  currentAsset = a
  listeners.forEach((fn) => fn(a))
}

export function onAssetChange(fn) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

export const api = {
  /** 可用资产列表（前端据此决定是否显示切换器） */
  getAssets: () => request('/assets'),

  /** 所有指标元数据 */
  getIndicators: (layer) => request('/indicators', { layer, asset: currentAsset }),

  /** 单个指标元数据 */
  getIndicator: (id) => request(`/indicators/${id}`, { asset: currentAsset }),

  /** 单指标时序数据 */
  getIndicatorData: (id, { startDate, endDate, frequency, limit } = {}) =>
    request(`/indicators/${id}/data`, {
      asset: currentAsset,
      start_date: startDate,
      end_date: endDate,
      frequency,
      limit,
    }),

  /** 首页摘要（最新一天全部指标 + 得分） */
  getSummary: () => request('/summary', { asset: currentAsset }),

  getBottomScore: () => request('/bottom-score', { asset: currentAsset }),
  getTopScore: () => request('/top-score', { asset: currentAsset }),

  /** 可叠加的对比序列（价格 / 实现价格 / 200周均线 等） */
  getOverlays: (id, { startDate, endDate } = {}) =>
    request(`/overlays/${id}`, {
      asset: currentAsset,
      start_date: startDate,
      end_date: endDate,
    }),

  getHealth: () => request('/health', { asset: currentAsset }),
  getEtlRuns: (limit = 14) => request('/etl-runs', { limit, asset: currentAsset }),

  /** 周期叠加（「三线合一」）：按距锚点月数对齐的多周期曲线 */
  getCycleOverlay: ({
    indicatorId = 'mvrv',
    monthsBefore = 0,
    monthsAfter = 72,
    step = 3,
    anchorSet = null,
  } = {}) =>
    request('/cycle-overlay', {
      asset: currentAsset,
      indicator_id: indicatorId,
      months_before: monthsBefore,
      months_after: monthsAfter,
      step,
      ...(anchorSet ? { anchor_set: anchorSet } : {}),
    }),

  /**
   * 证伪面板：对周期叠加做统计检验（有效样本量 / 扫描 + 置换 / 错位对照 / 样本外）。
   * 置换检验比较慢，首次请求可能要几秒。
   */
  getCycleFalsify: ({
    indicatorId = 'mvrv',
    monthsBefore = 0,
    monthsAfter = 72,
    widths = null,
    nPerm = 500,
    anchorSet = null,
  } = {}) =>
    request('/cycle-falsify', {
      asset: currentAsset,
      indicator_id: indicatorId,
      months_before: monthsBefore,
      months_after: monthsAfter,
      n_perm: nPerm,
      ...(widths ? { widths: widths.join(',') } : {}),
      ...(anchorSet ? { anchor_set: anchorSet } : {}),
    }),

  /** 日线价格严格检验（安慰剂锚点 / 谱检验 / 相位→前瞻收益） */
  getPriceCycleTest: ({
    horizons = null,
    nPerm = 1000,
    nSurr = 300,
    anchorSet = null,
  } = {}) =>
    request('/price-cycle-test', {
      asset: currentAsset,
      n_perm: nPerm,
      n_surr: nSurr,
      ...(horizons ? { horizons: horizons.join(',') } : {}),
      ...(anchorSet ? { anchor_set: anchorSet } : {}),
    }),
}

/** 最近 N 天的 ISO 日期字符串（用于首屏只加载 180 天，§7 性能） */
export function daysAgoISO(days) {
  const d = new Date()
  d.setDate(d.getDate() - days)
  return d.toISOString().slice(0, 10)
}
