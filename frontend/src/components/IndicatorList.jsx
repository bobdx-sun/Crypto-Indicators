/**
 * IndicatorList.jsx — 左侧指标列表（按层级分组，§7 桌面双列 / 移动端折叠）
 */

import { LAYER_LABELS, t } from '../i18n'
import { formatWithUnit } from '../format'

function SignalDot({ status }) {
  if (!status) return <span className="dot dot-none" title="无信号阈值" />
  const cls = status === 'buy' ? 'dot-buy' : status === 'sell' ? 'dot-sell' : 'dot-neutral'
  const label = status === 'buy' ? t('signalBuyTag') : status === 'sell' ? t('signalSellTag') : t('signalNeutralTag')
  return <span className={`dot ${cls}`} title={label} aria-label={label} />
}

export default function IndicatorList({
  indicators,
  selectedId,
  onSelect,
  collapsed,
  onToggleCollapse,
}) {
  // 按层级分组
  const groups = {}
  for (const ind of indicators) {
    const key = ind.layer || '其他'
    if (!groups[key]) groups[key] = []
    groups[key].push(ind)
  }
  const orderedKeys = Object.keys(LAYER_LABELS).filter((k) => groups[k]?.length)

  return (
    <aside className={`sidebar ${collapsed ? 'sidebar-collapsed' : ''}`}>
      <button className="sidebar-toggle" onClick={onToggleCollapse} aria-expanded={!collapsed}>
        <span>{t('indicatorList')}</span>
        <span className="sidebar-count">{indicators.length}</span>
        <span className="sidebar-chevron" aria-hidden="true">{collapsed ? '▸' : '▾'}</span>
      </button>

      {!collapsed && (
        <nav className="sidebar-body">
          {orderedKeys.map((layerId) => (
            <div className="layer-group" key={layerId}>
              <div className="layer-head">
                <span className="layer-tag">{layerId}</span>
                <span className="layer-name">{LAYER_LABELS[layerId]?.name}</span>
              </div>
              <ul className="layer-items">
                {groups[layerId].map((ind) => (
                  <li key={ind.indicator_id}>
                    <button
                      className={`item ${selectedId === ind.indicator_id ? 'item-active' : ''}`}
                      onClick={() => onSelect(ind.indicator_id)}
                    >
                      <SignalDot status={ind.signal_status} />
                      <span className="item-name">{ind.name_cn}</span>
                      <span className="item-value">{formatWithUnit(ind.value, ind.unit)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
          {indicators.length === 0 && <p className="empty-hint">{t('noData')}</p>}
        </nav>
      )}
    </aside>
  )
}
