/**
 * Ahr999Chart.jsx — AHR999 囤币指标图
 *
 * 展示形式参考 CoinGlass 的「比特币 Ahr999 指标」：
 *   - 左轴（对数）：ahr999 囤币指标 + 抄底线 0.45 + 定投线 1.2
 *   - 右轴（对数）：BTC 价格 + 200 日定投成本（可选叠加指数增长估值）
 *   - 抄底线以下用淡紫色底纹标出「抄底区间」
 *
 * 两条阈值线做成真实的折线序列（而不是 markLine），这样它们会出现在图例里，
 * 也能和价格线一样被点击隐藏。
 */

import { useEffect, useMemo, useRef } from 'react'
import * as echarts from 'echarts'

const COLOR_AHR = '#5b8def'
const COLOR_PRICE = '#f59e0b'
const COLOR_COST = '#e2e8f0'
const COLOR_VALUATION = '#a78bfa'
const COLOR_BOTTOM_LINE = '#ef4444'  // 抄底线 0.45
const COLOR_DCA_LINE = '#22c55e'     // 定投线 1.2

const BOTTOM_THRESHOLD = 0.45
const DCA_THRESHOLD = 1.2

/** 价格类序列的刻度：$0.1 / $10 / $1万 / $100万 */
function formatUsdAxis(value) {
  const abs = Math.abs(value)
  if (abs >= 1e6) return `$${(value / 1e6).toFixed(0)}M`
  if (abs >= 1e4) return `$${(value / 1e4).toFixed(0)}万`
  if (abs >= 1e3) return `$${(value / 1e3).toFixed(0)}K`
  if (abs >= 1) return `$${Number(value.toFixed(0))}`
  return `$${Number(value.toPrecision(1))}`
}

function formatUsd(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return `$${Number(value).toLocaleString('en-US', { maximumFractionDigits: 2 })}`
}

/** 过滤掉空值；对数坐标下还要剔除非正值，否则 ECharts 会断线 */
function toPoints(rows, logScale) {
  return (rows || [])
    .filter((d) => d.value !== null && d.value !== undefined && (!logScale || d.value > 0))
    .map((d) => [d.date, d.value])
}

export default function Ahr999Chart({
  ahr = [],
  price = [],
  cost = [],
  valuation = [],
  logScale = true,
  showValuation = false,
  height = 520,
}) {
  const containerRef = useRef(null)
  const chartRef = useRef(null)

  const option = useMemo(() => {
    const ahrPts = toPoints(ahr, logScale)
    const pricePts = toPoints(price, logScale)
    const costPts = toPoints(cost, logScale)
    const valuationPts = toPoints(valuation, logScale)

    // 阈值线只需要首尾两个点，横跨整个 X 轴
    const firstDate = ahrPts.length ? ahrPts[0][0] : null
    const lastDate = ahrPts.length ? ahrPts[ahrPts.length - 1][0] : null
    const thresholdSeries = firstDate
      ? [
          {
            name: '抄底线',
            type: 'line',
            yAxisIndex: 0,
            data: [[firstDate, BOTTOM_THRESHOLD], [lastDate, BOTTOM_THRESHOLD]],
            showSymbol: false,
            lineStyle: { width: 1.5, color: COLOR_BOTTOM_LINE },
            itemStyle: { color: COLOR_BOTTOM_LINE },
            z: 2,
          },
          {
            name: '定投线',
            type: 'line',
            yAxisIndex: 0,
            data: [[firstDate, DCA_THRESHOLD], [lastDate, DCA_THRESHOLD]],
            showSymbol: false,
            lineStyle: { width: 1.5, color: COLOR_DCA_LINE },
            itemStyle: { color: COLOR_DCA_LINE },
            z: 2,
          },
        ]
      : []

    // 抄底区间底纹：从数据最小值一直涂到 0.45
    const ahrValues = ahrPts.map((p) => p[1])
    const minAhr = ahrValues.length ? Math.min(...ahrValues) : BOTTOM_THRESHOLD
    const areaBottom = logScale
      ? Math.max(0.001, Math.min(minAhr, BOTTOM_THRESHOLD) * 0.8)
      : Math.min(minAhr, BOTTOM_THRESHOLD)

    const series = [
      {
        name: '200日定投成本',
        type: 'line',
        yAxisIndex: 1,
        data: costPts,
        showSymbol: false,
        lineStyle: { width: 1.4, color: COLOR_COST },
        itemStyle: { color: COLOR_COST },
        z: 3,
      },
      {
        name: 'BTC价格',
        type: 'line',
        yAxisIndex: 1,
        data: pricePts,
        showSymbol: false,
        lineStyle: { width: 1.8, color: COLOR_PRICE },
        itemStyle: { color: COLOR_PRICE },
        z: 4,
      },
      {
        name: 'ahr999囤币指标',
        type: 'line',
        yAxisIndex: 0,
        data: ahrPts,
        showSymbol: false,
        lineStyle: { width: 1.6, color: COLOR_AHR },
        itemStyle: { color: COLOR_AHR },
        markArea: ahrPts.length
          ? {
              silent: true,
              itemStyle: { color: 'rgba(139, 92, 246, 0.10)' },
              data: [[{ yAxis: areaBottom }, { yAxis: BOTTOM_THRESHOLD }]],
            }
          : undefined,
        z: 5,
      },
      ...(showValuation
        ? [
            {
              name: '指数增长估值',
              type: 'line',
              yAxisIndex: 1,
              data: valuationPts,
              showSymbol: false,
              lineStyle: { width: 1.4, type: 'dashed', color: COLOR_VALUATION },
              itemStyle: { color: COLOR_VALUATION },
              z: 3,
            },
          ]
        : []),
      ...thresholdSeries,
    ]

    return {
      animation: false,
      backgroundColor: 'transparent',
      grid: { left: 64, right: 76, top: 40, bottom: 72 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(17,24,39,0.94)',
        borderColor: 'rgba(148,163,184,0.25)',
        textStyle: { color: '#e5e7eb', fontSize: 12 },
        axisPointer: { type: 'cross', crossStyle: { color: '#64748b' } },
        formatter: (params) => {
          if (!params || !params.length) return ''
          const date = params[0].axisValueLabel || params[0].name
          const lines = [`<div style="font-weight:600;margin-bottom:4px">${date}</div>`]
          for (const p of params) {
            // 阈值线是常数，悬停时没有必要重复展示
            if (p.seriesName === '抄底线' || p.seriesName === '定投线') continue
            const val = Array.isArray(p.value) ? p.value[1] : p.value
            if (val === null || val === undefined) continue
            const text =
              p.seriesName === 'ahr999囤币指标'
                ? Number(val).toFixed(4)
                : formatUsd(val)
            lines.push(
              `<div style="display:flex;justify-content:space-between;gap:16px">
                 <span>${p.marker}${p.seriesName}</span>
                 <span style="font-variant-numeric:tabular-nums">${text}</span>
               </div>`
            )
          }
          return lines.join('')
        },
      },
      legend: {
        top: 0,
        left: 0,
        textStyle: { color: '#94a3b8', fontSize: 12 },
        itemWidth: 14,
        itemHeight: 8,
        data: series.map((s) => s.name),
      },
      xAxis: {
        type: 'time',
        axisLine: { lineStyle: { color: '#334155' } },
        axisLabel: { color: '#94a3b8', hideOverlap: true },
        splitLine: { show: false },
      },
      yAxis: [
        {
          type: logScale ? 'log' : 'value',
          name: 'ahr999',
          nameTextStyle: { color: '#64748b', fontSize: 11, align: 'left' },
          scale: !logScale,
          axisLabel: { color: '#94a3b8' },
          splitLine: { lineStyle: { color: 'rgba(148,163,184,0.12)' } },
        },
        {
          type: logScale ? 'log' : 'value',
          name: 'BTC 价格',
          position: 'right',
          nameTextStyle: { color: '#64748b', fontSize: 11, align: 'right' },
          scale: !logScale,
          axisLabel: { color: '#94a3b8', formatter: formatUsdAxis },
          splitLine: { show: false },
        },
      ],
      dataZoom: [
        { type: 'inside', start: 0, end: 100, zoomOnMouseWheel: true, moveOnMouseMove: true },
        {
          type: 'slider',
          height: 22,
          bottom: 12,
          borderColor: 'transparent',
          backgroundColor: 'rgba(148,163,184,0.08)',
          fillerColor: 'rgba(91,141,239,0.22)',
          handleStyle: { color: '#5b8def' },
          textStyle: { color: '#94a3b8' },
          dataBackground: { lineStyle: { color: '#475569' }, areaStyle: { color: '#1e293b' } },
        },
      ],
      series,
    }
  }, [ahr, price, cost, valuation, logScale, showValuation])

  useEffect(() => {
    if (!containerRef.current) return
    const chart = echarts.init(containerRef.current, null, { renderer: 'canvas' })
    chartRef.current = chart
    const onResize = () => chart.resize()
    window.addEventListener('resize', onResize)
    return () => {
      window.removeEventListener('resize', onResize)
      chart.dispose()
      chartRef.current = null
    }
  }, [])

  useEffect(() => {
    if (chartRef.current) chartRef.current.setOption(option, { notMerge: true })
  }, [option])

  return (
    <div
      ref={containerRef}
      style={{ width: '100%', height: `${height}px` }}
      aria-label="AHR999 囤币指标图"
    />
  )
}
