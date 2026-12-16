/**
 * api.js — 后端 API 封装
 *
 * 两种运行模式：
 *
 *  1. 实时模式（默认，本地 / Docker / 任何有 FastAPI 的环境）
 *     开发环境走 Vite 代理（/api -> 127.0.0.1:8000），
 *     生产环境由 FastAPI 同源托管，因此默认使用相对路径。
 *
 *  2. 静态模式（VITE_STATIC=1，GitHub Pages）
 *     线上没有后端。所有响应在构建期由 backend/export_static.py 预先算好，
 *     写成 frontend/public/api/ 下的 JSON。这里把「接口 + 参数」映射成文件路径，
 *     少量本该由后端做的过滤（日期范围、层级、limit）改在客户端做。
 *
 * 静态模式刻意只支持前端真正用到的参数组合：导出脚本里的常量
 * （MONTHS_BEFORE / MONTHS_AFTER / STEP / n_perm 等）与这里必须保持一致，
 * 否则会 404。
 */

const API_BASE = import.meta.env.VITE_API_BASE || '/api'

/** 静态模式开关：构建时注入 VITE_STATIC=1 */
const STATIC = import.meta.env.VITE_STATIC === '1'

/** 静态数据根路径。BASE_URL 可能是 '/' 或 '/Crypto-Indicators/'，末尾一定带 '/' */
const STATIC_BASE = `${import.meta.env.BASE_URL}api/`

async function request(path, params) {
  if (STATIC) return staticRequest(path, params || {})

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

// --------------------------------------------------------------------------
// 静态模式
// --------------------------------------------------------------------------

const staticCache = new Map()

/**
 * 读取一个静态 JSON。
 * cache=false 用于大文件（指标时序、overlays），避免逐个浏览指标时把内存撑满。
 */
async function loadJson(rel, { cache = true } = {}) {
  if (cache && staticCache.has(rel)) return staticCache.get(rel)
  const p = (async () => {
    const res = await fetch(STATIC_BASE + rel)
    if (!res.ok) {
      throw new Error(`静态数据缺失（${res.status}）：${rel}`)
    }
    return res.json()
  })()
  if (cache) {
    staticCache.set(rel, p)
    // 失败不要留在缓存里，否则后续重试永远拿到同一个 rejected promise
    p.catch(() => staticCache.delete(rel))
  }
  return p
}

/** 周期类接口的锚点集：前端传 null 时用该资产的默认集 */
async function resolveAnchorSet(asset, anchorSet) {
  if (anchorSet) return anchorSet
  const meta = await loadJson(`${asset}/cycle-meta.json`)
  return meta.default_anchor_set
}

function filterByDate(rows, startDate, endDate) {
  let out = rows
  if (startDate) out = out.filter((r) => r.date >= startDate)
  if (endDate) out = out.filter((r) => r.date <= endDate)
  return out
}

async function staticRequest(path, params) {
  const a = (params.asset || currentAsset).toLowerCase()

  if (path === '/assets') return loadJson('assets.json')

  if (path === '/indicators') {
    const data = await loadJson(`${a}/indicators.json`)
    if (!params.layer) return data
    const layer = String(params.layer).toUpperCase()
    const items = data.indicators.filter((i) => i.layer === layer)
    return { ...data, count: items.length, indicators: items }
  }

  if (path === '/summary') return loadJson(`${a}/summary.json`)
  if (path === '/bottom-score') return loadJson(`${a}/bottom-score.json`)
  if (path === '/top-score') return loadJson(`${a}/top-score.json`)
  if (path === '/health') return loadJson(`${a}/health.json`)

  if (path === '/etl-runs') {
    const data = await loadJson(`${a}/etl-runs.json`)
    const limit = Number(params.limit)
    if (!limit || limit >= data.runs.length) return data
    return { ...data, runs: data.runs.slice(0, limit) }
  }

  let m = path.match(/^\/indicators\/([^/]+)$/)
  if (m) return loadJson(`${a}/indicators/${m[1]}.json`)

  m = path.match(/^\/indicators\/([^/]+)\/data$/)
  if (m) {
    const full = await loadJson(`${a}/indicators/${m[1]}/data.json`, { cache: false })
    // 导出的是全量日线，日期过滤在这里做
    let rows = filterByDate(full.data || [], params.start_date, params.end_date)
    if (params.limit) rows = rows.slice(-Number(params.limit))
    return { ...full, count: rows.length, data: rows }
  }

  m = path.match(/^\/overlays\/([^/]+)$/)
  if (m) {
    const id = m[1]
    const ov = await loadJson(`${a}/overlays.json`, { cache: false })
    // 与后端一致：price_usd 永远保留；其余候选若与当前指标同名则剔除
    const keep = ov.available.filter((o) => o.id !== id || o.id === 'price_usd')
    const series = {}
    for (const o of keep) {
      const rows = filterByDate(ov.series[o.id] || [], params.start_date, params.end_date)
      if (rows.length) series[o.id] = rows
    }
    const available = keep.filter((o) => series[o.id])
    return { asset: a, indicator_id: id, available, series }
  }

  if (path === '/cycle-overlay' || path === '/cycle-falsify') {
    const dir = path === '/cycle-overlay' ? 'cycle-overlay' : 'cycle-falsify'
    const set = await resolveAnchorSet(a, params.anchor_set)
    const ind = params.indicator_id || 'mvrv'
    const before = Number(params.months_before ?? 0)
    const after = Number(params.months_after ?? 72)
    return loadJson(`${a}/${dir}/${ind}__${set}__${before}__${after}.json`, { cache: false })
  }

  if (path === '/price-cycle-test') {
    const set = await resolveAnchorSet(a, params.anchor_set)
    return loadJson(`${a}/price-cycle-test/${set}.json`, { cache: false })
  }

  throw new Error(`静态模式未实现的接口：${path}`)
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

/** 是否运行在静态模式（组件可据此隐藏「重新计算」之类的交互） */
export const isStaticMode = STATIC

// --------------------------------------------------------------------------
// 手动触发 ETL（仅实时模式；静态站没有后端，按钮会改成跳转 GitHub Actions）
// --------------------------------------------------------------------------

async function postJson(path) {
  const res = await fetch(`${API_BASE}${path}`, { method: 'POST' })
  if (!res.ok) {
    let detail = `HTTP ${res.status}`
    try {
      const body = await res.json()
      detail = body.detail || detail
    } catch {
      /* 响应不是 JSON，保留状态码 */
    }
    const err = new Error(detail)
    err.status = res.status
    throw err
  }
  return res.json()
}

/** 触发一次 BTC + ETH 的 ETL。已有任务在跑时后端返回 409（err.status === 409）。 */
export async function runEtl(mode = 'auto') {
  if (STATIC) throw new Error('静态模式没有后端，无法触发 ETL')
  return postJson(`/etl/run?mode=${encodeURIComponent(mode)}`)
}

/** 轮询手动触发的 ETL 进度 */
export async function getEtlStatus() {
  if (STATIC) throw new Error('静态模式没有后端')
  const res = await fetch(`${API_BASE}/etl/status`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export const api = {
  /** 可用资产列表（前端据此决定是否显示切换器） */
  getAssets: () => request('/assets'),

  /** 所有指标元数据 */
  getIndicators: (layer) => request('/indicators', { layer, asset: currentAsset }),

  /** 单个指标元数据 */
  getIndicator: (id) => request(`/indicators/${id}`, { asset: currentAsset }),

  /**
   * 单指标时序数据。
   * 注意：静态模式只支持 daily（导出的是全量日线），frequency 传 weekly/monthly 会被忽略。
   */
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
