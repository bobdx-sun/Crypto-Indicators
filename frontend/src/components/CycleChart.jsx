/**
 * CycleChart.jsx — 周期叠加图（「三线合一」）
 *
 * 与 Chart.jsx 的区别：X 轴不是日期，而是「距离锚点事件的月数」。
 * 每个周期一条线，锚点当日对齐到 x = 0，因此不同周期的曲线可以叠在一张图上比较。
 *
 * 视觉元素：
 *  - x = 0 竖线：锚点事件（BTC 减半 / ETH 发行骤降）
 *  - 水平参考线：MVRV = 1 / 3 等
 *  - 窗口阴影带：推文提到的关键月数区间（可关闭）
 */

import { useEffect, useMemo, useRef } from 'react'
import * as echarts from 'echarts'
import { formatAxis, formatTooltip } from '../format'

// 沿用原图的绿 / 蓝 / 红，第四个周期用琥珀色
const CYCLE_COLORS = ['#22c55e', '#5b8def', '#ef4444', '#f59e0b', '#a78bfa', '#14b8a6']

const WINDOW_FILL = 'rgba(148,163,184,0.10)'

export default function CycleChart({
  overlay,
  height = 460,
  logScale = false,
  showWindows = true,
}) {
  const containerRef = useRef(null)
  const chartRef = useRef(null)

  const option = useMemo(() => {
    const anchors = overlay?.anchors || []
    const unit = overlay?.unit || ''
    const xLabel = overlay?.x_axis_label || '距锚点月数'
    const minX = -(overlay?.months_before ?? 0)
    const maxX = overlay?.months_after ?? 72

    const series = anchors.map((a, idx) => {
      const color = CYCLE_COLORS[idx % CYCLE_COLORS.length]
      return {
        name: a.label,
        type: 'line',
        showSymbol: false,
        smooth: false,
        lineStyle: { width: 2, color },
        itemStyle: { color },
        // 带上真实日期，tooltip 里才能显示「这个月对应哪一天」
        data: (a.points || []).map((p) => ({
          value: [p.m, logScale && p.value <= 0 ? null : p.value],
          date: p.date,
        })),
        z: 3,
      }
    })

    // 锚点竖线 + 参考线 + 窗口带都挂在第一条序列上
    if (series.length) {
      // x = 0 竖线不显示标签：months_before=0 时它贴着 Y 轴，标签会压住图例。
      // 含义由图下方的 legend note 说明（竖线 = 锚点当日）。
      const markLineData = [{
        xAxis: 0,
        lineStyle: { color: '#94a3b8', width: 1.5, type: 'solid' },
        label: { show: false },
      }]
      ;(overlay?.reference_lines || []).forEach((r) => {
        markLineData.push({
          yAxis: r.value,
          lineStyle: { color: '#f59e0b', width: 1, type: 'dashed' },
          label: {
            formatter: r.short || r.label,
            color: '#fcd34d',
            fontSize: 11,
            position: 'insideEndTop',
          },
        })
      })

      series[0].markLine = {
        silent: true,
        symbol: 'none',
        data: markLineData,
      }

      if (showWindows && (overlay?.windows || []).length) {
        // 只画与当前 X 轴范围有交集的窗口带，避免把坐标轴外的区域也算进去
        const visibleWindows = overlay.windows.filter(
          (w) => w.to >= minX && w.from <= maxX
        )
        if (visibleWindows.length) {
          series[0].markArea = {
            silent: true,
            itemStyle: { color: WINDOW_FILL },
            label: {
              color: '#64748b',
              fontSize: 10,
              position: 'insideTop',
            },
            data: visibleWindows.map((w) => [
              { xAxis: Math.max(w.from, minX), name: w.label },
              { xAxis: Math.min(w.to, maxX) },
            ]),
          }
        }
      }
    }

    return {
      animation: false,
      backgroundColor: 'transparent',
      // top 留 52：图例在 top:0，窗口带的 insideTop 标签会贴着网格顶边，
      // 留 34 时第一个带的标签会横向溢出压到图例文字上。
      grid: { left: 64, right: 28, top: 52, bottom: 82 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(17,24,39,0.94)',
        borderColor: 'rgba(148,163,184,0.25)',
        textStyle: { color: '#e5e7eb', fontSize: 12 },
        axisPointer: { type: 'cross', crossStyle: { color: '#64748b' } },
        formatter: (params) => {
          if (!params || !params.length) return ''
          const m = params[0].value?.[0]
          const head = m === undefined
            ? ''
            : `<div style="font-weight:600;margin-bottom:4px">${xLabel}：${m > 0 ? '+' : ''}${Number(m).toFixed(1)}</div>`
          const lines = [head]
          for (const p of params) {
            const val = Array.isArray(p.value) ? p.value[1] : p.value
            if (val === null || val === undefined) continue
            const d = p.data?.date
            lines.push(
              `<div style="display:flex;justify-content:space-between;gap:16px">
                 <span>${p.marker}${p.seriesName}${d ? ` <span style="color:#64748b">${d}</span>` : ''}</span>
                 <span style="font-variant-numeric:tabular-nums">${formatTooltip(val, unit)}</span>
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
        data: anchors.map((a) => a.label),
      },
      xAxis: {
        type: 'value',
        name: xLabel,
        nameLocation: 'middle',
        nameGap: 30,
        nameTextStyle: { color: '#64748b', fontSize: 11 },
        min: minX,
        max: maxX,
        axisLine: { lineStyle: { color: '#334155' } },
        axisLabel: {
          color: '#94a3b8',
          formatter: (v) => (v > 0 ? `+${v}` : `${v}`),
        },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      yAxis: {
        type: logScale ? 'log' : 'value',
        name: overlay?.name_cn || '',
        nameTextStyle: { color: '#64748b', fontSize: 11, align: 'left' },
        scale: !logScale,
        axisLabel: { color: '#94a3b8', formatter: formatAxis },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.12)' } },
      },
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
  }, [overlay, logScale, showWindows])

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
      aria-label="周期叠加图"
    />
  )
}
