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

export const api = {
  /** 所有指标元数据 */
  getIndicators: (layer) => request('/indicators', { layer }),

  /** 单个指标元数据 */
  getIndicator: (id) => request(`/indicators/${id}`),

  /** 单指标时序数据 */
  getIndicatorData: (id, { startDate, endDate, frequency, limit } = {}) =>
    request(`/indicators/${id}/data`, {
      start_date: startDate,
      end_date: endDate,
      frequency,
      limit,
    }),

  /** 首页摘要（最新一天全部指标 + 得分） */
  getSummary: () => request('/summary'),

  getBottomScore: () => request('/bottom-score'),
  getTopScore: () => request('/top-score'),

  /** 可叠加的对比序列（价格 / 实现价格 / 200周均线 等） */
  getOverlays: (id, { startDate, endDate } = {}) =>
    request(`/overlays/${id}`, { start_date: startDate, end_date: endDate }),

  getHealth: () => request('/health'),
  getEtlRuns: (limit = 14) => request('/etl-runs', { limit }),
}

/** 最近 N 天的 ISO 日期字符串（用于首屏只加载 180 天，§7 性能） */
export function daysAgoISO(days) {
  const d = new Date()
  d.setDate(d.getDate() - days)
  return d.toISOString().slice(0, 10)
}
