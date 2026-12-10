/**
 * Navbar.jsx — 顶部导航栏（§7 全局布局：Logo + 指标分类下拉 + 搜索框）
 */

import { LAYER_LABELS, t } from '../i18n'

export default function Navbar({
  search,
  onSearchChange,
  layer,
  onLayerChange,
  onLogoClick,
  totalCount,
}) {
  return (
    <header className="navbar">
      <div className="navbar-inner">
        <button className="brand" onClick={onLogoClick} title="回到首页">
          <span className="brand-mark" aria-hidden="true">₿</span>
          <span className="brand-text">
            <strong>{t('siteTitle')}</strong>
            <small>{t('siteSubtitle')}</small>
          </span>
        </button>

        <div className="navbar-controls">
          <label className="control">
            <span className="sr-only">指标分类</span>
            <select
              value={layer}
              onChange={(e) => onLayerChange(e.target.value)}
              aria-label="指标分类"
            >
              <option value="">{t('allLayers')}（{totalCount}）</option>
              {Object.entries(LAYER_LABELS).map(([id, info]) => (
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
