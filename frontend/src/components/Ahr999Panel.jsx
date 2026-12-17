/**
 * Ahr999Panel.jsx — AHR999 囤币指标面板
 *
 * 指标由微博用户 ahr999（九神）在《囤比特币》中提出，用于辅助定投择机：
 *   ahr999 = (价格 / 200日定投成本) × (价格 / 指数增长估值)
 *     200日定投成本 = 近 200 日收盘价的几何平均
 *     指数增长估值   = 10^(5.84 × log10(币龄) − 17.01)，币龄自 2009-01-03 起算
 *
 * 区间：< 0.45 抄底；0.45–1.2 定投；> 1.2 偏高、不适合操作。
 *
 * 数据全部来自已有的派生指标接口（ahr999 / dca_cost_200d / ahr999_valuation），
 * 价格取自 overlays，因此实时模式与静态模式（GitHub Pages）都能直接用。
 */

import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { t } from '../i18n'
import { formatValue } from '../format'
import Ahr999Chart from './Ahr999Chart'
import { CardDisclaimer } from './Disclaimer'

const BOTTOM_THRESHOLD = 0.45
const DCA_THRESHOLD = 1.2

function zoneOf(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return null
  if (value < BOTTOM_THRESHOLD) return { key: 'bottom', label: '抄底区间', cls: 'buy' }
  if (value <= DCA_THRESHOLD) return { key: 'dca', label: '定投区间', cls: 'neutral' }
  return { key: 'high', label: '偏高，不适合操作', cls: 'sell' }
}

function lastValid(rows) {
  for (let i = (rows || []).length - 1; i >= 0; i -= 1) {
    if (rows[i].value !== null && rows[i].value !== undefined) return rows[i]
  }
  return null
}

export default function Ahr999Panel({ asset = 'btc', disclaimer }) {
  const [ahr, setAhr] = useState([])
  const [price, setPrice] = useState([])
  const [cost, setCost] = useState([])
  const [valuation, setValuation] = useState([])
  const [logScale, setLogScale] = useState(true)
  const [showValuation, setShowValuation] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  // 当前缩放窗口（毫秒时间戳）；null = 全量
  const [range, setRange] = useState(null)
  // 手动复位缩放窗口的计数（并入 resetKey，变化时图表回到全量）
  const [resetToken, setResetToken] = useState(0)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    setRange(null)
    try {
      // 四份数据并行拉取；价格不在派生指标里，从 overlays 取
      const [ahrRes, costRes, valRes, ovRes] = await Promise.all([
        api.getIndicatorData('ahr999'),
        api.getIndicatorData('dca_cost_200d'),
        api.getIndicatorData('ahr999_valuation'),
        api.getOverlays('ahr999'),
      ])
      setAhr(ahrRes.data || [])
      setCost(costRes.data || [])
      setValuation(valRes.data || [])
      setPrice(ovRes.series?.price_usd || [])
    } catch (e) {
      setError(e.message || t('loadFailed'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  // 三档区间的天数统计（与公开页面的「X 天」口径一致：按有效交易日计）。
  // range 非空时只统计当前缩放窗口内的交易日，因此拖动/缩放图表后数字会跟着变。
  const stats = useMemo(() => {
    const allValid = ahr.filter((d) => d.value !== null && d.value !== undefined)
    const valid = range
      ? allValid.filter((d) => {
          const ts = Date.parse(d.date)
          return Number.isFinite(ts) && ts >= range.startTs && ts <= range.endTs
        })
      : allValid
    const above = valid.filter((d) => d.value > DCA_THRESHOLD).length
    const mid = valid.filter(
      (d) => d.value >= BOTTOM_THRESHOLD && d.value <= DCA_THRESHOLD
    ).length
    const below = valid.filter((d) => d.value < BOTTOM_THRESHOLD).length
    const total = valid.length
    const pct = (n) => (total ? `${((n / total) * 100).toFixed(1)}%` : '—')
    return {
      total,
      above,
      mid,
      below,
      abovePct: pct(above),
      midPct: pct(mid),
      belowPct: pct(below),
      start: valid.length ? valid[0].date : null,
      end: valid.length ? valid[valid.length - 1].date : null,
      windowed: Boolean(range),
      allTotal: allValid.length,
    }
  }, [ahr, range])

  const latestAhr = useMemo(() => lastValid(ahr), [ahr])
  const latestPrice = useMemo(() => lastValid(price), [price])
  const latestCost = useMemo(() => lastValid(cost), [cost])
  const latestValuation = useMemo(() => lastValid(valuation), [valuation])
  const zone = zoneOf(latestAhr?.value)

  // 拟合系数来自比特币全历史，ETH 没有对应含义（后端也不为 ETH 计算该指标）
  if (asset !== 'btc') {
    return (
      <div className="ahr-panel">
        <section className="card">
          <p className="empty-hint">
            AHR999 囤币指标的拟合系数来自比特币全历史，仅适用于 BTC，请切换资产后查看。
          </p>
        </section>
      </div>
    )
  }

  return (
    <div className="ahr-panel">
      <section className="card">
        <div className="ahr-head">
          <h1>比特币 Ahr999 指标</h1>
          <p className="ahr-sub">
            隐含「短期定投收益率」与「价格相对长期估值的偏离度」两个比值的乘积
          </p>
        </div>

        <div className="chart-toolbar">
          <div className="toolbar-group">
            <span className="toolbar-label">Y 轴</span>
            <button
              className={`chip ${logScale ? 'chip-active' : ''}`}
              onClick={() => setLogScale((v) => !v)}
            >
              {logScale ? t('logScale') : t('linearScale')}
            </button>
          </div>
          <div className="toolbar-group">
            <span className="toolbar-label">拟合估值线</span>
            <button
              className={`chip ${showValuation ? 'chip-active' : ''}`}
              onClick={() => setShowValuation((v) => !v)}
              title="指数增长估值 = 10^(5.84 × log10(币龄) − 17.01)，ahr999 的第二个分母"
            >
              {showValuation ? '显示' : '隐藏'}
            </button>
          </div>
          <div className="toolbar-group">
            <span className="toolbar-label">时间窗口</span>
            <button
              className="chip"
              onClick={() => setResetToken((n) => n + 1)}
              disabled={!range}
              title="把缩放窗口还原到全量历史"
            >
              重置窗口
            </button>
          </div>
        </div>

        <div className="chart-status">
          <div className="status-item">
            <span className="status-label">当前 ahr999</span>
            <strong className={zone ? `sig-${zone.cls}` : ''}>
              {latestAhr ? latestAhr.value.toFixed(4) : '—'}
            </strong>
          </div>
          <div className="status-item">
            <span className="status-label">所处区间</span>
            <strong className={zone ? `sig-${zone.cls}` : ''}>{zone ? zone.label : '—'}</strong>
          </div>
          <div className="status-item">
            <span className="status-label">BTC 价格</span>
            <strong>${latestPrice ? formatValue(latestPrice.value, 'USD') : '—'}</strong>
          </div>
          <div className="status-item">
            <span className="status-label">200日定投成本</span>
            <strong>${latestCost ? formatValue(latestCost.value, 'USD') : '—'}</strong>
          </div>
          <div className="status-item">
            <span className="status-label">指数增长估值</span>
            <strong>${latestValuation ? formatValue(latestValuation.value, 'USD') : '—'}</strong>
          </div>
          <div className="status-item">
            <span className="status-label">{t('dataDate')}</span>
            <strong>{latestAhr?.date || '—'}</strong>
          </div>
        </div>

        {error && (
          <div className="alert alert-error">
            {t('loadFailed')}：{error}
            <button className="btn-inline" onClick={load}>{t('retry')}</button>
          </div>
        )}

        {loading && <div className="chart-loading">{t('loading')}</div>}

        <Ahr999Chart
          ahr={ahr}
          price={price}
          cost={cost}
          valuation={valuation}
          logScale={logScale}
          showValuation={showValuation}
          height={520}
          resetKey={`${ahr.length}:${ahr[0]?.date || ''}:${ahr[ahr.length - 1]?.date || ''}:${resetToken}`}
          onRangeChange={setRange}
        />

        <div className="chart-legend-note">
          <span className="legend-line ahr-bottom" /> 抄底线 = 0.45
          <span className="legend-line ahr-dca" /> 定投线 = 1.2
          <span className="legend-hint">
            （左轴 = ahr999，右轴 = 价格与定投成本；鼠标滚轮缩放、拖拽平移）
          </span>
        </div>

        {/* 三档区间天数统计（跟随当前缩放窗口） */}
        <div className="ahr-stats">
          <div className="ahr-stat">
            <span className="ahr-stat-label">ahr999囤币指标 &gt; 1.2</span>
            <strong className="sig-sell">{stats.above}天</strong>
            <span className="ahr-stat-sub">占比 {stats.abovePct}</span>
          </div>
          <div className="ahr-stat">
            <span className="ahr-stat-label">ahr999囤币指标 0.45 – 1.2</span>
            <strong className="sig-neutral">{stats.mid}天</strong>
            <span className="ahr-stat-sub">占比 {stats.midPct}</span>
          </div>
          <div className="ahr-stat">
            <span className="ahr-stat-label">ahr999囤币指标 &lt; 0.45</span>
            <strong className="sig-buy">{stats.below}天</strong>
            <span className="ahr-stat-sub">占比 {stats.belowPct}</span>
          </div>
        </div>
        <p className="cycle-note">
          {stats.total
            ? `统计区间：${stats.start} ~ ${stats.end}，共 ${stats.total} 个有效交易日`
            : '当前时间窗口内没有有效数据'}
          {stats.windowed
            ? `（已按图表缩放窗口统计，全量共 ${stats.allTotal} 天；拖动下方滑块或点「重置窗口」可还原）`
            : '（全量区间；需 200 个交易日样本，2011 年 2 月之前无值）。'}
        </p>

        <CardDisclaimer text={disclaimer} />
      </section>

      <section className="card">
        <h2>指标说明</h2>
        <dl className="meta-list">
          <div className="meta-row">
            <dt>计算公式</dt>
            <dd>
              <code>ahr999 = (价格 / 200日定投成本) × (价格 / 指数增长估值)</code>
            </dd>
          </div>
          <div className="meta-row">
            <dt>200日定投成本</dt>
            <dd>
              近 200 日收盘价的几何平均。用几何平均而非算术平均，是因为每天定投固定金额时
              低价买到的币更多，几何平均更接近真实定投成本。
            </dd>
          </div>
          <div className="meta-row">
            <dt>指数增长估值</dt>
            <dd>
              <code>10^(5.84 × log10(币龄) − 17.01)</code>，币龄 = 距 2009-01-03 的天数。
              系数为原作者 2019 年发表的拟合结果，此处固定使用、不做每月重拟合。
            </dd>
          </div>
          <div className="meta-row">
            <dt>区间含义</dt>
            <dd>
              <span className="sig-text buy">&lt; 0.45 抄底</span>；
              <span className="sig-text">0.45 – 1.2 定投</span>；
              <span className="sig-text sell">&gt; 1.2 偏高，不适合操作</span>
            </dd>
          </div>
          <div className="meta-row">
            <dt>历史表现</dt>
            <dd>
              低于 0.45 的区间对应 2015、2018–19、2020-03、2022 年熊市底部；
              2013、2017、2021 三次顶部读数远高于 1.2。
            </dd>
          </div>
          <div className="meta-row">
            <dt>{t('caveat')}</dt>
            <dd className="caveat">
              拟合线随币龄单调上移，越往后的周期读数天然越低，0.45 的抄底信号正在衰减；
              顶部信号在近两轮已明显弱化。它是定投参考，不是择时开关，
              也无法预测监管、宏观等突发冲击。
            </dd>
          </div>
        </dl>
      </section>
    </div>
  )
}
