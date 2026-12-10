/**
 * format.js — 数值格式化工具
 */

/** 按量级自适应：价格/市值等跨多个数量级的数值 */
export function formatValue(value, unit) {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  const abs = Math.abs(value)

  if (unit === '%') return `${value.toFixed(2)}%`

  if (abs >= 1e12) return `${(value / 1e12).toFixed(2)}T`
  if (abs >= 1e9) return `${(value / 1e9).toFixed(2)}B`
  if (abs >= 1e6) return `${(value / 1e6).toFixed(2)}M`
  if (abs >= 1e3) return value.toLocaleString('en-US', { maximumFractionDigits: 2 })
  if (abs >= 1) return value.toFixed(4).replace(/\.?0+$/, '')
  if (abs === 0) return '0'
  return value.toPrecision(4)
}

/** 带单位的完整显示 */
export function formatWithUnit(value, unit) {
  const v = formatValue(value, unit)
  if (v === '—') return v
  if (!unit || unit === '%' || unit === 'x') return unit === 'x' ? `${v}x` : v
  return `${v} ${unit}`
}

/** 紧凑坐标轴刻度 */
export function formatAxis(value) {
  const abs = Math.abs(value)
  if (abs >= 1e12) return `${(value / 1e12).toFixed(1)}T`
  if (abs >= 1e9) return `${(value / 1e9).toFixed(1)}B`
  if (abs >= 1e6) return `${(value / 1e6).toFixed(1)}M`
  if (abs >= 1e3) return `${(value / 1e3).toFixed(1)}K`
  if (abs >= 1) return String(Number(value.toFixed(2)))
  return String(Number(value.toPrecision(2)))
}

/** 悬停提示用的完整精度 */
export function formatTooltip(value, unit) {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  const num = Number(value).toLocaleString('en-US', { maximumFractionDigits: 6 })
  if (unit === '%') return `${num}%`
  if (unit === 'x') return `${num}x`
  return unit ? `${num} ${unit}` : num
}

export function formatDate(dateStr) {
  if (!dateStr) return '—'
  return dateStr.slice(0, 10)
}
