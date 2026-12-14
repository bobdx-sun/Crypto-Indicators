/**
 * cycleTooltip.js — 周期叠加图悬停提示的纯逻辑
 *
 * 抽出来是为了能脱离浏览器直接用 Node 验证：
 * 「同一个 m 下，每条线各自对应哪一天、有值就显示值、没值留空但日期仍要显示」。
 *
 * 背景：ECharts 的 trigger:'axis' 只会把「在该 x 处有数据点」的序列放进 params。
 * 像 h4（2024 减半）目前只走到 m≈31.7，在那之后 ECharts 根本不会提到它 ——
 * 但用户恰恰想看「别的线在这个拐点上，对应 2024 减半后的哪一天」，
 * 所以这里不用 params 遍历，而是按锚点逐条推算。
 */

// 与后端 cycle_overlay.MONTH_DAYS 保持一致
export const MONTH_DAYS = 30.4375

// 在某条线上找「离 m 最近的数据点」的容差（月）。
// step=3 时点间隔约 0.1 月；极值保留降采样后最大间隔约 0.2 月，0.26 足够覆盖。
export const NEAR_TOL = 0.26

/** m 个月后的日期（按 UTC 计算，避免本地时区把日期偏移一天） */
export function addMonths(isoDate, m) {
  if (!isoDate) return null
  const base = new Date(`${isoDate}T00:00:00Z`)
  if (Number.isNaN(base.getTime())) return null
  const d = new Date(base.getTime() + Math.round(m * MONTH_DAYS) * 86400000)
  return d.toISOString().slice(0, 10)
}

/** 找离 m 最近的数据点；超出容差视为「这条线在这里还没有数据」 */
export function findNear(points, m) {
  let best = null
  let bestDist = Infinity
  for (const p of points || []) {
    const dist = Math.abs(p.m - m)
    if (dist < bestDist) {
      bestDist = dist
      best = p
    }
  }
  return bestDist <= NEAR_TOL ? best : null
}

/**
 * 按同一个 m 算出所有锚点的「对应日期 + 数值」。
 *
 * @param {Array} anchors  后端返回的 anchors（含 date / label / points / is_current）
 * @param {number} m       悬停处的月数
 * @param {string|null} dataEnd  数据最新日期，用于标记「未来」
 * @returns {Array<{id,label,color_index,is_current,date,has_value,value,is_future}>}
 */
export function buildTooltipRows(anchors, m, dataEnd) {
  const list = anchors || []
  // 后端的 is_current 语义是「锚点已发生」（anchor_date <= data_end），四个减半全为 true，
  // 不能拿来标「最新周期」。这里取日期最大的那个锚点作为最新周期。
  let latestDate = null
  for (const a of list) {
    if (a.date && (latestDate === null || a.date > latestDate)) latestDate = a.date
  }

  return list.map((a, idx) => {
    const hit = findNear(a.points, m)
    // 有数据点就用真实日期；没有就按「锚点日期 + m 个月」推算
    const date = hit ? hit.date : addMonths(a.date, m)
    const value = hit ? hit.value : null
    const hasValue = value !== null && value !== undefined && !Number.isNaN(value)
    const isFuture = Boolean(date && dataEnd && date > dataEnd)
    return {
      id: a.id,
      label: a.label,
      color_index: idx,
      is_current: Boolean(latestDate && a.date === latestDate),
      date,
      has_value: hasValue,
      value: hasValue ? value : null,
      is_future: isFuture,
    }
  })
}

/** HTML 转义（label / 日期来自后端，防御性处理） */
function esc(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

/**
 * tooltip 数值格式化。
 *
 * 不用 format.js 的 formatTooltip：它保留 6 位小数，MVRV 这类比率会显示成
 * 1.369674x，四行数字挤在一起反而难比对。这里保留 4 位小数并去掉尾零，
 * 大数仍用千分位（不缩写成 1.23B —— tooltip 里要看具体值）。
 */
export function formatCycleValue(value, unit) {
  if (value === null || value === undefined || Number.isNaN(value)) return ''
  const abs = Math.abs(value)
  let num
  if (abs >= 1e6) {
    num = value.toLocaleString('en-US', { maximumFractionDigits: 0 })
  } else if (abs >= 1) {
    num = value.toFixed(4).replace(/\.?0+$/, '')
  } else if (abs === 0) {
    num = '0'
  } else {
    num = value.toFixed(4).replace(/0+$/, '').replace(/\.$/, '')
  }
  if (unit === '%') return `${num}%`
  if (unit === 'x') return `${num}x`
  return unit ? `${num} ${unit}` : num
}

/**
 * 渲染悬停提示的 HTML。
 *
 * 用 <table> 而不是 flex：flex + min-width 在数字位数不同时列会错位，
 * 表格能保证「周期 / 对应日期 / 数值」三列严格对齐。
 *
 * @param {object} o
 * @param {Array}  o.anchors
 * @param {number} o.m
 * @param {string} o.xLabel      X 轴名称
 * @param {string} o.valueName   数值列名（指标中文名）
 * @param {string} o.unit        单位
 * @param {string|null} o.dataEnd
 * @param {string[]} o.colors    每条线的配色
 * @param {(v:number, unit:string)=>string} o.formatValue
 */
export function renderTooltipHtml({
  anchors,
  m,
  xLabel,
  valueName,
  unit,
  dataEnd,
  colors,
  formatValue = formatCycleValue,
}) {
  const mNum = Number(m)
  if (!Number.isFinite(mNum)) return ''

  const rows = buildTooltipRows(anchors, mNum, dataEnd)
  const head =
    `<div style="font-weight:600;margin-bottom:6px">${esc(xLabel)}：` +
    `${mNum > 0 ? '+' : ''}${mNum.toFixed(1)}</div>`

  const th =
    `<tr style="color:#64748b;font-size:11px">` +
    `<th style="text-align:left;font-weight:400;padding:0 14px 3px 0">周期</th>` +
    `<th style="text-align:left;font-weight:400;padding:0 14px 3px 0">对应日期</th>` +
    `<th style="text-align:right;font-weight:400;padding:0 0 3px 0">${esc(valueName || '数值')}</th>` +
    `</tr>`

  const trs = rows.map((r) => {
    const color = colors[r.color_index % colors.length]
    const dot = `<span style="display:inline-block;width:8px;height:8px;` +
      `border-radius:50%;background:${color};margin-right:6px"></span>`
    const curTag = r.is_current
      ? '<span style="color:#f59e0b;margin-left:4px">当前</span>'
      : ''
    const futureTag = r.is_future
      ? '<span style="color:#f59e0b;margin-left:4px">未来</span>'
      : ''
    const dateColor = r.is_future ? '#f59e0b' : '#94a3b8'

    return (
      `<tr>` +
      `<td style="padding:2px 14px 2px 0;white-space:nowrap">` +
      `${dot}${esc(r.label)}${curTag}</td>` +
      `<td style="padding:2px 14px 2px 0;white-space:nowrap;color:${dateColor};` +
      `font-variant-numeric:tabular-nums">${esc(r.date) || '—'}${futureTag}</td>` +
      `<td style="padding:2px 0;text-align:right;white-space:nowrap;` +
      `font-variant-numeric:tabular-nums">` +
      `${r.has_value ? esc(formatValue(r.value, unit)) : ''}</td>` +
      `</tr>`
    )
  })

  return (
    head +
    `<table style="border-collapse:collapse">` +
    `<thead>${th}</thead><tbody>${trs.join('')}</tbody></table>`
  )
}
