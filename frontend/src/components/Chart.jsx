/**
 * Chart.jsx — ECharts 图表封装（规格书 §7 图表通用设置）
 *
 * 支持：
 *  - X 轴日期缩放与平移（dataZoom: inside + slider）
 *  - Y 轴对数 / 线性切换
 *  - 叠加其他指标（第二 Y 轴，避免量纲冲突）
 *  - 自动标注历史信号触发位置（买入绿 / 卖出红）
 *  - 悬停显示数值与日期
 *  - Canvas 渲染
 */

import { useEffect, useMemo, useRef } from 'react'
import * as echarts from 'echarts'
import { formatAxis, formatTooltip } from '../format'

const COLOR_MAIN = '#5b8def'
const COLOR_BUY = '#22c55e'   // 买入 = 绿色（§7）
const COLOR_SELL = '#ef4444'  // 卖出 = 红色
const OVERLAY_COLORS = ['#f59e0b', '#a78bfa', '#14b8a6', '#f472b6', '#94a3b8']

/** 取出信号「发生切换」的位置作为标注点，避免逐日铺满导致无法阅读 */
function extractSignalMarks(data) {
  const buys = []
  const sells = []
  let prev = null
  for (const d of data) {
    const s = d.signal_status
    if (s === 'buy' && prev !== 'buy' && d.value !== null) buys.push([d.date, d.value])
    if (s === 'sell' && prev !== 'sell' && d.value !== null) sells.push([d.date, d.value])
    if (s) prev = s
  }
  return { buys, sells }
}

export default function Chart({
  data = [],
  unit = '',
  chartType = 'line',
  yLabel = '',
  logScale = false,
  overlays = [],
  height = 420,
  onNeedFullHistory,
  isFullHistory = false,
}) {
  const containerRef = useRef(null)
  const chartRef = useRef(null)

  // 对数坐标下必须剔除 <= 0 的值，否则 ECharts 会断线或报错
  const cleanMain = useMemo(
    () => data.filter((d) => d.value !== null && (!logScale || d.value > 0)),
    [data, logScale]
  )

  const option = useMemo(() => {
    const { buys, sells } = extractSignalMarks(data)

    const series = [
      {
        name: '数值',
        type: chartType === 'bar' ? 'bar' : 'line',
        data: cleanMain.map((d) => [d.date, d.value]),
        showSymbol: false,
        smooth: false,
        lineStyle: { width: 2, color: COLOR_MAIN },
        itemStyle: { color: COLOR_MAIN },
        areaStyle:
          chartType === 'area'
            ? {
                color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                  { offset: 0, color: 'rgba(91,141,239,0.35)' },
                  { offset: 1, color: 'rgba(91,141,239,0.02)' },
                ]),
              }
            : undefined,
        yAxisIndex: 0,
        z: 3,
      },
      // 信号标注：买入
      {
        name: '买入信号',
        type: 'scatter',
        data: buys,
        symbol: 'pin',
        symbolSize: 26,
        itemStyle: { color: COLOR_BUY },
        label: { show: false },
        yAxisIndex: 0,
        z: 5,
      },
      // 信号标注：卖出
      {
        name: '卖出信号',
        type: 'scatter',
        data: sells,
        symbol: 'pin',
        symbolSize: 26,
        itemStyle: { color: COLOR_SELL },
        label: { show: false },
        yAxisIndex: 0,
        z: 5,
      },
    ]

    // 叠加序列走第二 Y 轴
    overlays.forEach((ov, idx) => {
      const pts = (ov.data || [])
        .filter((d) => d.value !== null && (!logScale || d.value > 0))
        .map((d) => [d.date, d.value])
      if (!pts.length) return
      series.push({
        name: ov.label,
        type: 'line',
        data: pts,
        showSymbol: false,
        lineStyle: { width: 1.5, type: 'dashed', color: OVERLAY_COLORS[idx % OVERLAY_COLORS.length] },
        itemStyle: { color: OVERLAY_COLORS[idx % OVERLAY_COLORS.length] },
        yAxisIndex: 1,
        z: 2,
      })
    })

    const hasOverlay = series.length > 3

    return {
      animation: false,
      backgroundColor: 'transparent',
      grid: { left: 64, right: hasOverlay ? 68 : 24, top: 28, bottom: 64 },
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
            if (p.value === null || p.value === undefined) continue
            const val = Array.isArray(p.value) ? p.value[1] : p.value
            if (val === null || val === undefined) continue
            const u = p.seriesName === '数值' ? unit : ''
            lines.push(
              `<div style="display:flex;justify-content:space-between;gap:16px">
                 <span>${p.marker}${p.seriesName}</span>
                 <span style="font-variant-numeric:tabular-nums">${formatTooltip(val, u)}</span>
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
        data: ['数值', '买入信号', '卖出信号', ...overlays.map((o) => o.label)],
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
          name: yLabel || unit || '',
          nameTextStyle: { color: '#64748b', fontSize: 11, align: 'left' },
          scale: !logScale,
          axisLabel: { color: '#94a3b8', formatter: formatAxis },
          splitLine: { lineStyle: { color: 'rgba(148,163,184,0.12)' } },
        },
        {
          type: logScale ? 'log' : 'value',
          show: hasOverlay,
          scale: !logScale,
          axisLabel: { color: '#94a3b8', formatter: formatAxis },
          splitLine: { show: false },
        },
      ],
      dataZoom: [
        { type: 'inside', start: 0, end: 100, zoomOnMouseWheel: true, moveOnMouseMove: true },
        {
          type: 'slider',
          height: 22,
          bottom: 14,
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
  }, [cleanMain, data, chartType, unit, yLabel, logScale, overlays])

  // 初始化 / 销毁
  useEffect(() => {
    if (!containerRef.current) return
    const chart = echarts.init(containerRef.current, null, { renderer: 'canvas' })
    chartRef.current = chart

    const onResize = () => chart.resize()
    window.addEventListener('resize', onResize)

    // 缩放到最左侧且尚未加载全量历史时，触发异步加载更多（§7 性能）
    const onDataZoom = () => {
      const opt = chart.getOption()
      const dz = opt.dataZoom?.[0]
      if (!dz) return
      if (dz.start <= 1 && onNeedFullHistory && !isFullHistory) {
        onNeedFullHistory()
      }
    }
    chart.on('datazoom', onDataZoom)

    return () => {
      window.removeEventListener('resize', onResize)
      chart.off('datazoom', onDataZoom)
      chart.dispose()
      chartRef.current = null
    }
  }, [onNeedFullHistory, isFullHistory])

  useEffect(() => {
    if (chartRef.current) {
      chartRef.current.setOption(option, { notMerge: true })
    }
  }, [option])

  return (
    <div
      ref={containerRef}
      style={{ width: '100%', height: `${height}px` }}
      aria-label="指标历史图表"
    />
  )
}
