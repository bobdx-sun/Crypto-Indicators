/**
 * Navbar.jsx — 顶部导航栏（§7 全局布局：Logo + 资产切换 + 指标分类下拉 + 搜索框）
 */

import { LAYER_LABELS, t } from '../i18n'

export default function Navbar({
  search,
  onSearchChange,
  layer,
  onLayerChange,
  onLogoClick,
  totalCount,
  assets = [],
  asset = 'btc',
  onAssetChange,
  layers,
}) {
  // 层级说明由后端按资产返回（ETH 的 L4 语义不同），缺省回落到本地定义
  const layerLabels = layers || LAYER_LABELS
  // 只展示已就绪的资产；仅一个资产时不显示切换器
  const readyAssets = assets.filter((a) => a.available)
  const showSwitcher = readyAssets.length > 1
  const current = readyAssets.find((a) => a.id === asset)

  return (
    <header className="navbar">
      <div className="navbar-inner">
        <button className="brand" onClick={onLogoClick} title="回到首页">
          <span className="brand-mark" aria-hidden="true">
            {current?.symbol === 'ETH' ? 'Ξ' : '₿'}
          </span>
          <span className="brand-text">
            <strong>{t('siteTitle')}</strong>
            <small>{t('siteSubtitle')}</small>
          </span>
        </button>

        <div className="navbar-controls">
          {showSwitcher && (
            <div className="asset-switch" role="group" aria-label="选择资产">
              {readyAssets.map((a) => (
                <button
                  key={a.id}
                  type="button"
                  className={`asset-btn${a.id === asset ? ' active' : ''}`}
                  onClick={() => onAssetChange(a.id)}
                  aria-pressed={a.id === asset}
                  title={`${a.name_cn}（${a.name_en}）`}
                >
                  {a.symbol}
                </button>
              ))}
            </div>
          )}

          <label className="control">
            <span className="sr-only">指标分类</span>
            <select
              value={layer}
              onChange={(e) => onLayerChange(e.target.value)}
              aria-label="指标分类"
            >
              <option value="">{t('allLayers')}（{totalCount}）</option>
              {Object.entries(layerLabels).map(([id, info]) => (
                <option key={id} value={id}>
                  {id} · {info.name}
                </option>
              ))}
            </select>
          </label>

          <label className="control control-search">
            <span className="sr-only">搜索指标</span>
            <input
              type="search"
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder={t('searchPlaceholder')}
              aria-label="搜索指标"
            />
          </label>
        </div>
      </div>
    </header>
  )
}
