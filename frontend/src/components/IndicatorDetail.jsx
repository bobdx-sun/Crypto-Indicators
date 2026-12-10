/**
 * IndicatorDetail.jsx — 指标详情页（§7：图表 + 元数据 + 历史表现 + 免责声明）
 *
 * 性能策略（§7）：首屏只加载最近 180 天；
 * 用户缩放到最左端或点「全部历史」时再异步拉取全量。
 */

import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, daysAgoISO } from '../api'
import { LAYER_LABELS, t } from '../i18n'
import { formatWithUnit } from '../format'
import Chart from './Chart'
import { CardDisclaimer } from './Disclaimer'

const RANGES = [
  { id: '180d', label: t('recent180'), days: 180 },
  { id: '3y', label: t('recent3y'), days: 365 * 3 },
  { id: 'all', label: t('fullHistory'), days: null },
]

export default function IndicatorDetail({ indicator, onBack, disclaimer }) {
  const [data, setData] = useState([])
  const [overlayOptions, setOverlayOptions] = useState([])
  const [overlaySeries, setOverlaySeries] = useState([])
  const [selectedOverlays, setSelectedOverlays] = useState([])
  const [logScale, setLogScale] = useState(false)
  const [range, setRange] = useState('180d')
  const [isFullHistory, setIsFullHistory] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const id = indicator.indicator_id

  // 切换指标时重置状态
  useEffect(() => {
    setData([])
    setSelectedOverlays([])
    setOverlaySeries([])
    setOverlayOptions([])
    setRange('180d')
    setIsFullHistory(false)
    setLogScale(false)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }, [id])

  // 加载时序数据
  const loadData = useCallback(
    async (rangeId) => {
      setLoading(true)
      setError(null)
      try {
        const days = RANGES.find((r) => r.id === rangeId)?.days
        const startDate = days ? daysAgoISO(days) : undefined
        const res = await api.getIndicatorData(id, { startDate })
        setData(res.data || [])
        setIsFullHistory(!days)
      } catch (e) {
        setError(e.message || t('loadFailed'))
      } finally {
        setLoading(false)
      }
    },
    [id]
  )

  useEffect(() => {
    loadData(range)
  }, [range, loadData])

  // 加载可叠加指标
  useEffect(() => {
    let cancelled = false
    api
      .getOverlays(id)
      .then((res) => {
        if (cancelled) return
        setOverlayOptions(res.available || [])
        setOverlaySeries(res.series || {})
      })
      .catch(() => {
        if (!cancelled) setOverlayOptions([])
      })
    return () => {
      cancelled = true
    }
  }, [id])

  const activeOverlays = useMemo(
    () =>
      selectedOverlays
        .map((oid) => {
          const opt = overlayOptions.find((o) => o.id === oid)
          const series = overlaySeries[oid]
          if (!opt || !series) return null
          return { id: oid, label: opt.label, data: series }
        })
        .filter(Boolean),
    [selectedOverlays, overlayOptions, overlaySeries]
  )

  const toggleOverlay = (oid) => {
    setSelectedOverlays((prev) =>
      prev.includes(oid) ? prev.filter((x) => x !== oid) : [...prev, oid]
    )
  }

  const latest = data.length ? data[data.length - 1] : null
  const layerInfo = LAYER_LABELS[indicator.layer]

  return (
    <div className="detail">
      <div className="detail-head">
        <button className="btn-back" onClick={onBack}>← 返回概览</button>
        <div className="detail-title">
          <h1>{indicator.name_cn}</h1>
          {indicator.name_en && <p className="detail-en">{indicator.name_en}</p>}
        </div>
      </div>

      <section className="card detail-chart-card">
        <div className="chart-toolbar">
          <div className="toolbar-group">
            <span className="toolbar-label">区间</span>
            {RANGES.map((r) => (
              <button
                key={r.id}
                className={`chip ${range === r.id ? 'chip-active' : ''}`}
                onClick={() => setRange(r.id)}
              >
                {r.label}
              </button>
            ))}
          </div>

          <div className="toolbar-group">
            <span className="toolbar-label">Y 轴</span>
            <button
              className={`chip ${logScale ? 'chip-active' : ''}`}
              onClick={() => setLogScale((v) => !v)}
            >
              {logScale ? t('logScale') : t('linearScale')}
            </button>
          </div>

          {overlayOptions.length > 0 && (
            <div className="toolbar-group">
              <span className="toolbar-label">{t('overlay')}</span>
              {overlayOptions.map((o) => (
                <button
                  key={o.id}
                  className={`chip ${selectedOverlays.includes(o.id) ? 'chip-active' : ''}`}
                  onClick={() => toggleOverlay(o.id)}
                >
                  {o.label}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="chart-status">
          <div className="status-item">
            <span className="status-label">{t('latestData')}</span>
            <strong>{latest ? formatWithUnit(latest.value, indicator.unit) : '—'}</strong>
          </div>
          <div className="status-item">
            <span className="status-label">{t('dataDate')}</span>
            <strong>{latest?.date || '—'}</strong>
          </div>
          <div className="status-item">
            <span className="status-label">信号</span>
            <strong className={`sig sig-${latest?.signal_status || 'none'}`}>
              {latest?.signal_status === 'buy'
                ? t('signalBuyTag')
                : latest?.signal_status === 'sell'
                  ? t('signalSellTag')
                  : latest?.signal_status === 'neutral'
                    ? t('signalNeutralTag')
                    : '—'}
            </strong>
          </div>
          {!isFullHistory && (
            <span className="status-note">当前仅加载最近 180 天，缩放到最左侧将自动加载全部历史</span>
          )}
        </div>

        {error && (
          <div className="alert alert-error">
            {t('loadFailed')}：{error}
            <button className="btn-inline" onClick={() => loadData(range)}>{t('retry')}</button>
          </div>
        )}

        {loading && <div className="chart-loading">{t('loading')}</div>}

        <Chart
          data={data}
          unit={indicator.unit}
          chartType={indicator.chart_type}
          yLabel={indicator.y_axis_label}
          logScale={logScale}
          overlays={activeOverlays}
          height={440}
          isFullHistory={isFullHistory}
          onNeedFullHistory={() => setRange('all')}
        />

        <div className="chart-legend-note">
          <span className="legend-dot buy" /> 买入信号触发位置
          <span className="legend-dot sell" /> 卖出信号触发位置
          <span className="legend-hint">（鼠标滚轮缩放、拖拽平移；双击图表可还原）</span>
        </div>
      </section>

      {indicator.extra_warn && (
        <div className="alert alert-warn">⚠ {indicator.extra_warn}</div>
      )}

      <section className="card detail-meta">
        <h2>指标说明</h2>
        <dl className="meta-list">
          <div className="meta-row">
            <dt>{t('layer')}</dt>
            <dd>
              <span className="layer-tag">{indicator.layer}</span>
              {layerInfo ? `${layerInfo.name} — ${layerInfo.desc}` : ''}
            </dd>
          </div>
          <div className="meta-row">
            <dt>{t('formula')}</dt>
            <dd><code>{indicator.formula || '—'}</code></dd>
          </div>
          <div className="meta-row">
            <dt>{t('deps')}</dt>
            <dd>
              {(indicator.deps || []).map((d) => (
                <code className="dep" key={d}>{d}</code>
              ))}
              {!indicator.deps?.length && '—'}
            </dd>
          </div>
          <div className="meta-row">
            <dt>{t('unit')}</dt>
            <dd>{indicator.unit || '无量纲'}</dd>
          </div>
          <div className="meta-row">
            <dt>{t('signalBuy')}</dt>
            <dd className="sig-text buy">{indicator.signal_buy || '无明确阈值'}</dd>
          </div>
          <div className="meta-row">
            <dt>{t('signalSell')}</dt>
            <dd className="sig-text sell">{indicator.signal_sell || '无明确阈值'}</dd>
          </div>
          <div className="meta-row">
            <dt>{t('caveat')}</dt>
            <dd className="caveat">{indicator.caveat || '—'}</dd>
          </div>
          <div className="meta-row">
            <dt>{t('historyNote')}</dt>
            <dd>{indicator.history_note || '—'}</dd>
          </div>
        </dl>

        <CardDisclaimer text={disclaimer} />
      </section>
    </div>
  )
}
