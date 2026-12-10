/**
 * SummaryGrid.jsx — 主页最新数据摘要卡片（§7）
 */

import { LAYER_LABELS, t } from '../i18n'
import { formatWithUnit } from '../format'
import { CardDisclaimer } from './Disclaimer'

function signalLabel(status) {
  if (status === 'buy') return { text: t('signalBuyTag'), cls: 'tag-buy' }
  if (status === 'sell') return { text: t('signalSellTag'), cls: 'tag-sell' }
  if (status === 'neutral') return { text: t('signalNeutralTag'), cls: 'tag-neutral' }
  return null
}

export default function SummaryGrid({ indicators, onSelect, disclaimer, layers }) {
  // 层级说明由后端按资产返回（ETH 的 L4 语义不同），缺省回落到本地定义
  const layerLabels = layers || LAYER_LABELS

  // 按层级分组展示
  const groups = {}
  for (const ind of indicators) {
    const key = ind.layer || '其他'
    if (!groups[key]) groups[key] = []
    groups[key].push(ind)
  }

  return (
    <div className="summary">
      {Object.entries(groups).map(([layerId, items]) => (
        <section className="summary-layer" key={layerId}>
          <h2 className="section-title">
            <span className="layer-tag">{layerId}</span>
            {layerLabels[layerId]?.name || layerId}
            <span className="section-count">{items.length} 个指标</span>
          </h2>
          <div className="card-grid">
            {items.map((ind) => {
              const sig = signalLabel(ind.signal_status)
              return (
                <article
                  className="card ind-card"
                  key={ind.indicator_id}
                  onClick={() => onSelect(ind.indicator_id)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault()
                      onSelect(ind.indicator_id)
                    }
                  }}
                >
                  <header className="ind-card-head">
                    <h3 title={ind.name_cn}>{ind.name_cn}</h3>
                    {sig && <span className={`tag ${sig.cls}`}>{sig.text}</span>}
                  </header>

                  <div className="ind-card-value">
                    {formatWithUnit(ind.value, ind.unit)}
                  </div>

                  {ind.signal_buy && (
                    <p className="ind-card-line">
                      <span className="line-label buy">买</span>
                      {ind.signal_buy}
                    </p>
                  )}
                  {ind.signal_sell && (
                    <p className="ind-card-line">
                      <span className="line-label sell">卖</span>
                      {ind.signal_sell}
                    </p>
                  )}

                  {ind.extra_warn && <p className="ind-card-warn">⚠ {ind.extra_warn}</p>}

                  <CardDisclaimer text={disclaimer} />
                </article>
              )
            })}
          </div>
        </section>
      ))}
    </div>
  )
}
