/**
 * CycleOverlayPanel.jsx — 周期叠加（「三线合一」）面板
 *
 * 把同一指标按「距锚点事件的月数」对齐后叠加，用于检验
 * 「历史是否会重复」这类周期规律。
 *
 * BTC 锚点 = 4 次减半；ETH 锚点 = 3 次发行骤降事件（无减半机制）。
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { t } from '../i18n'
import { formatWithUnit } from '../format'
import CycleChart from './CycleChart'
import CycleStatsPanel from './CycleStatsPanel'
import { CardDisclaimer } from './Disclaimer'

const RANGES = [
  { id: '36', label: '后 36 个月', after: 36 },
  { id: '48', label: '后 48 个月', after: 48 },
  { id: '72', label: '后 72 个月', after: 72 },
]

/** 从 #cycle/<锚点集 id> 读出锚点集，支持深链分享 */
function readAnchorSetFromHash() {
  const h = window.location.hash.replace(/^#\/?/, '')
  if (!h.startsWith('cycle/')) return null
  return h.split('/')[1] || null
}

export default function CycleOverlayPanel({ asset = 'btc', disclaimer }) {
  const [indicatorId, setIndicatorId] = useState('mvrv')
  const [range, setRange] = useState('72')
  const [logScale, setLogScale] = useState(false)
  const [showWindows, setShowWindows] = useState(true)
  // 原图 X 轴从 0 开始，只画锚点之后。锚点前那段默认关闭：
  // h1 减半前 18 个月里藏着 2011-06-04 的 MVRV 7.74（全历史最高），
  // 画进去会把 Y 轴撑高、把三条主峰压扁。
  const [showBefore, setShowBefore] = useState(false)
  // 锚点集：null = 用后端默认（BTC 减半 / ETH 发行骤降）。
  // ETH 额外提供「BTC 减半」集，用来观察 ETH 是否跟随 BTC 的四年周期。
  // 初值取自 URL hash（#cycle/halving），便于深链分享。
  const [anchorSet, setAnchorSet] = useState(readAnchorSetFromHash)

  // 切锚点集时同步 hash
  const chooseAnchorSet = (id) => {
    setAnchorSet(id)
    window.location.hash = id ? `cycle/${id}` : 'cycle'
  }
  const [overlay, setOverlay] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await api.getCycleOverlay({
        indicatorId,
        monthsBefore: showBefore ? 18 : 0,
        monthsAfter: RANGES.find((r) => r.id === range)?.after ?? 72,
        step: 3,
        anchorSet,
      })
      setOverlay(res)
    } catch (e) {
      setError(e.message || t('loadFailed'))
      setOverlay(null)
    } finally {
      setLoading(false)
    }
  }, [indicatorId, range, showBefore, anchorSet])

  useEffect(() => {
    load()
  }, [load])

  // 切换资产时回到默认指标与默认锚点集
  // （两个资产的可叠加指标集、可用锚点集都可能不同）。
  // 必须跳过首次挂载，否则会把 #cycle/halving 的深链初值冲掉。
  const prevAssetRef = useRef(asset)
  useEffect(() => {
    if (prevAssetRef.current === asset) return
    prevAssetRef.current = asset
    setIndicatorId('mvrv')
    setAnchorSet(null)
  }, [asset])

  const options = overlay?.options || []
  const anchors = overlay?.anchors || []
  const windows = overlay?.windows || []
  const anchorSets = overlay?.anchor_sets || []
  const currentAnchorSet = overlay?.anchor_set || null
  const monthsAfter = RANGES.find((r) => r.id === range)?.after ?? 72

  return (
    <div className="cycle-panel">
      <section className="card">
        <div className="chart-toolbar">
          {anchorSets.length > 1 && (
            <div className="toolbar-group">
              <span className="toolbar-label">锚点</span>
              {anchorSets.map((s) => (
                <button
                  key={s.id}
                  className={`chip ${currentAnchorSet === s.id ? 'chip-active' : ''}`}
                  onClick={() => chooseAnchorSet(s.id)}
                  title={s.note || s.x_axis_label}
                >
                  {s.anchor_name}
                </button>
              ))}
            </div>
          )}

          <div className="toolbar-group">
            <span className="toolbar-label">指标</span>
            {options.map((o) => (
              <button
                key={o.id}
                className={`chip ${indicatorId === o.id ? 'chip-active' : ''}`}
                onClick={() => setIndicatorId(o.id)}
              >
                {o.name_cn}
              </button>
            ))}
          </div>

          <div className="toolbar-group">
            <span className="toolbar-label">范围</span>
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

          {windows.length > 0 && (
            <div className="toolbar-group">
              <span className="toolbar-label">窗口带</span>
              <button
                className={`chip ${showWindows ? 'chip-active' : ''}`}
                onClick={() => setShowWindows((v) => !v)}
              >
                {showWindows ? '显示' : '隐藏'}
              </button>
            </div>
          )}

          <div className="toolbar-group">
            <span className="toolbar-label">锚点前</span>
            <button
              className={`chip ${showBefore ? 'chip-active' : ''}`}
              onClick={() => setShowBefore((v) => !v)}
              title="原图只画减半之后。打开后额外显示锚点前 18 个月（会抬高 Y 轴）"
            >
              {showBefore ? '显示 18 个月' : '隐藏'}
            </button>
          </div>
        </div>

        <div className="chart-status">
          <div className="status-item">
            <span className="status-label">锚点</span>
            <strong>{overlay?.anchor_name || '—'}</strong>
          </div>
          <div className="status-item">
            <span className="status-label">周期数</span>
            <strong>{anchors.length}</strong>
          </div>
          <div className="status-item">
            <span className="status-label">数据区间</span>
            <strong>
              {overlay?.data_range
                ? `${overlay.data_range.start} ~ ${overlay.data_range.end}`
                : '—'}
            </strong>
          </div>
        </div>

        {error && (
          <div className="alert alert-error">
            {t('loadFailed')}：{error}
            <button className="btn-inline" onClick={load}>{t('retry')}</button>
          </div>
        )}

        {loading && <div className="chart-loading">{t('loading')}</div>}

        {!loading && !error && anchors.length === 0 && (
          <p className="empty-hint">该指标暂无可叠加的周期数据。</p>
        )}

        {overlay && anchors.length > 0 && (
          <CycleChart
            overlay={overlay}
            logScale={logScale}
            showWindows={showWindows}
            height={460}
          />
        )}

        <div className="chart-legend-note">
          <span className="legend-line anchor" /> 竖线 = {overlay?.anchor_name || '锚点'}当日（x = 0）
          {(overlay?.reference_lines || []).length > 0 && (
            <>
              <span className="legend-line ref" /> 虚线 ={' '}
              {overlay.reference_lines.map((r) => r.label).join('；')}
            </>
          )}
          <span className="legend-hint">（鼠标滚轮缩放、拖拽平移；双击图表可还原）</span>
        </div>

        <CardDisclaimer text={disclaimer} />
      </section>

      {/* 锚点说明 */}
      <section className="card">
        <h2>锚点事件</h2>
        <div className="table-scroll">
          <table className="cycle-table">
          <thead>
            <tr>
              <th>周期</th>
              <th>日期</th>
              <th>说明</th>
              <th>锚点前可用</th>
              <th>锚点后可用</th>
            </tr>
          </thead>
          <tbody>
            {anchors.map((a) => (
              <tr key={a.id}>
                <td>{a.label}</td>
                <td className="num">{a.date}</td>
                <td>{a.note || '—'}</td>
                <td className="num">{a.months_before_avail} 个月</td>
                <td className="num">{a.months_after_avail} 个月</td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
        {overlay?.anchor_note && (
          <p className="cycle-note">{overlay.anchor_note}</p>
        )}
      </section>

      {/* 窗口校验：推文断言 vs 实际数据 */}
      {windows.length > 0 && (
        <section className="card">
          <h2>关键窗口校验</h2>
          <p className="cycle-note">
            「预期」来自网传规律（原图三条标注均在减半<strong>后</strong>：
            11–12 个月 MVRV &gt; 3；29–33 个月 &lt; 1；54–58 个月 &gt; 3）。
            下表是本库真实数据在该窗口内的极值，用来检验这些规律是否成立。
            「锚点前 11–12 个月」是我们额外加的检验，原图没有这一条。
          </p>
          {windows.map((w) => (
            <div className="cycle-window" key={w.id}>
              <h3>
                {w.label}
                <span className="cycle-expect">
                  预期 {w.expect === 'above' ? '>' : '<'} {w.threshold}
                </span>
              </h3>
              <div className="table-scroll">
                <table className="cycle-table">
                <thead>
                  <tr>
                    <th>周期</th>
                    <th>窗口内最高</th>
                    <th>窗口内最低</th>
                    <th>样本天数</th>
                    <th>是否成立</th>
                  </tr>
                </thead>
                <tbody>
                  {anchors.map((a) => {
                    const r = w.results?.[a.id]
                    if (!r || !r.n) {
                      return (
                        <tr key={a.id}>
                          <td>{a.label}</td>
                          <td className="num">—</td>
                          <td className="num">—</td>
                          <td className="num">0</td>
                          <td className="muted">数据未覆盖</td>
                        </tr>
                      )
                    }
                    return (
                      <tr key={a.id}>
                        <td>{a.label}</td>
                        <td className="num">{formatWithUnit(r.max, overlay?.unit)}</td>
                        <td className="num">{formatWithUnit(r.min, overlay?.unit)}</td>
                        <td className="num">{r.n}</td>
                        <td>
                          <span className={`verdict ${r.met ? 'ok' : 'no'}`}>
                            {r.met ? '成立' : '不成立'}
                          </span>
                          {!r.covered && (
                            <span className="verdict-partial">（窗口未走完）</span>
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
              </div>
            </div>
          ))}
        </section>
      )}

      {/* 统计检验：证伪面板 + 日线价格严格检验 */}
      <CycleStatsPanel
        asset={asset}
        indicatorId={indicatorId}
        anchorSet={anchorSet}
        monthsBefore={showBefore ? 18 : 0}
        monthsAfter={monthsAfter}
        disclaimer={disclaimer}
      />
    </div>
  )
}
