/**
 * App.jsx — 应用主框架
 *
 * 布局（§7）：
 *   顶部导航栏（Logo + 分类下拉 + 搜索）
 *   主页：最新数据摘要卡片 + 抄底/逃顶得分
 *   详情：左列表 + 右详情（桌面双列，移动端单列折叠）
 */

import { useEffect, useMemo, useState } from 'react'
import { api, getAsset, setAsset } from './api'
import { t } from './i18n'
import { formatValue } from './format'
import Navbar from './components/Navbar'
import ScorePanel from './components/ScorePanel'
import SummaryGrid from './components/SummaryGrid'
import IndicatorList from './components/IndicatorList'
import IndicatorDetail from './components/IndicatorDetail'
import CycleOverlayPanel from './components/CycleOverlayPanel'
import Ahr999Panel from './components/Ahr999Panel'
import RefreshButton from './components/RefreshButton'
import { FooterDisclaimer } from './components/Disclaimer'

/** 周期叠加视图在 URL hash 中的占位符 */
const CYCLE_HASH = 'cycle'
/** AHR999 面板在 URL hash 中的占位符 */
const AHR_HASH = 'ahr999'

export default function App() {
  const [summary, setSummary] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const [search, setSearch] = useState('')
  const [layer, setLayer] = useState('')
  const [selectedId, setSelectedId] = useState(null)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  // 周期叠加视图（「三线合一」）与指标详情互斥
  const [cycleView, setCycleView] = useState(false)
  // AHR999 面板同样与上面两者互斥（仅 BTC 有该指标）
  const [ahrView, setAhrView] = useState(false)

  // 资产列表与当前资产
  const [assets, setAssets] = useState([])
  const [asset, setAssetState] = useState(getAsset())

  // 移动端默认折叠侧栏
  useEffect(() => {
    if (window.innerWidth < 900) setSidebarCollapsed(true)
  }, [])

  // 载入可用资产（决定是否显示切换器）
  useEffect(() => {
    api
      .getAssets()
      .then((res) => setAssets(res.assets || []))
      .catch(() => setAssets([]))
  }, [])

  // 支持 ?asset=eth 直达，便于分享特定资产的页面
  useEffect(() => {
    const p = new URLSearchParams(window.location.search)
    const a = (p.get('asset') || '').toLowerCase()
    if (a) {
      setAsset(a)
      setAssetState(a)
    }
  }, [])

  const loadSummary = async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await api.getSummary()
      setSummary(res)
    } catch (e) {
      setError(e.message || t('loadFailed'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadSummary()
  }, [asset])

  // 支持 URL hash 直达某个指标，便于分享与刷新保持状态
  useEffect(() => {
    const applyHash = () => {
      const h = window.location.hash.replace(/^#\/?/, '')
      // #cycle 或 #cycle/<锚点集 id>（如 #cycle/halving）都进周期叠加视图
      if (h === CYCLE_HASH || h.startsWith(`${CYCLE_HASH}/`)) {
        setCycleView(true)
        setAhrView(false)
        setSelectedId(null)
      } else if (h === AHR_HASH) {
        setAhrView(true)
        setCycleView(false)
        setSelectedId(null)
      } else if (h) {
        setAhrView(false)
        setCycleView(false)
        setSelectedId(h)
      }
    }
    applyHash()
    window.addEventListener('hashchange', applyHash)
    return () => window.removeEventListener('hashchange', applyHash)
  }, [])

  const selectIndicator = (id) => {
    setCycleView(false)
    setAhrView(false)
    setSelectedId(id)
    window.location.hash = id
  }

  const openCycleView = () => {
    setSelectedId(null)
    setAhrView(false)
    setCycleView(true)
    window.location.hash = CYCLE_HASH
  }

  const openAhrView = () => {
    setSelectedId(null)
    setCycleView(false)
    setAhrView(true)
    window.location.hash = AHR_HASH
  }

  const clearSelection = () => {
    setSelectedId(null)
    setCycleView(false)
    setAhrView(false)
    window.location.hash = ''
  }

  // 切换资产：清空选中项与筛选（两个资产的指标集不同，保留会指向不存在的指标）
  const handleAssetChange = (next) => {
    if (next === asset) return
    setAsset(next)
    setAssetState(next)
    setSelectedId(null)
    setCycleView(false)
    setAhrView(false)
    setLayer('')
    setSearch('')
    window.location.hash = ''
    // 同步 URL，便于直接分享该资产的页面
    const url = new URL(window.location.href)
    url.searchParams.set('asset', next)
    window.history.replaceState({}, '', url.toString())
  }

  const allIndicators = summary?.indicators || []

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return allIndicators.filter((ind) => {
      if (layer && ind.layer !== layer) return false
      if (!q) return true
      return (
        ind.name_cn?.toLowerCase().includes(q) ||
        ind.name_en?.toLowerCase().includes(q) ||
        ind.indicator_id?.toLowerCase().includes(q) ||
        ind.formula?.toLowerCase().includes(q)
      )
    })
  }, [allIndicators, search, layer])

  const selected = useMemo(
    () => allIndicators.find((i) => i.indicator_id === selectedId) || null,
    [allIndicators, selectedId]
  )

  // 最后一次运行时间：后端给的是带时区偏移的 ISO（本地跑是 +08:00，CI 导出是 +00:00），
  // 这里统一按访问者本地时区显示，线上线下看到的都是自己的本地时间。
  const updatedText = useMemo(() => {
    const ts = summary?.updated_at
    if (!ts) return null
    const d = new Date(ts)
    if (Number.isNaN(d.getTime())) return ts
    return d.toLocaleString('zh-CN', {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    })
  }, [summary?.updated_at])

  // 状态单独显示：失败的那次不能显示成「已更新」，正在跑的那次标成运行中。
  const updatedStatus = summary?.updated_status
  const statusLabel =
    updatedStatus === 'success'
      ? '成功'
      : updatedStatus === 'failed'
      ? '失败'
      : updatedStatus === 'running'
      ? '运行中'
      : null

  return (
    <div className="app">
      <Navbar
        search={search}
        onSearchChange={setSearch}
        layer={layer}
        onLayerChange={setLayer}
        onLogoClick={clearSelection}
        totalCount={allIndicators.length}
        assets={assets}
        asset={asset}
        onAssetChange={handleAssetChange}
        layers={summary?.layers}
      />

      {loading && <div className="page-loading">{t('loading')}</div>}

      {error && (
        <div className="page-error">
          <p>{t('loadFailed')}：{error}</p>
          <button className="btn" onClick={loadSummary}>{t('retry')}</button>
        </div>
      )}

      {!loading && !error && summary && (
        <main className="main">
          {/* 顶部状态条 */}
          <section className="hero">
            <div className="hero-stat">
              <span className="hero-label">
                {summary.asset_info?.symbol || 'BTC'} {t('price')}
              </span>
              <strong className="hero-price">
                ${summary.price_usd ? formatValue(summary.price_usd, 'USD') : '—'}
              </strong>
            </div>
            <div className="hero-stat">
              <span className="hero-label">{t('dataDate')}</span>
              <strong>{summary.date || '—'}</strong>
            </div>
            <div className="hero-stat">
              <span className="hero-label">指标数量</span>
              <strong>{summary.count}</strong>
            </div>
            <button
              className={`hero-btn${cycleView ? ' hero-btn-active' : ''}`}
              onClick={() => (cycleView ? clearSelection() : openCycleView())}
            >
              周期叠加（三线合一）
            </button>
            {asset === 'btc' && (
              <button
                className={`hero-btn${ahrView ? ' hero-btn-active' : ''}`}
                onClick={() => (ahrView ? clearSelection() : openAhrView())}
                title="ahr999 = (价格/200日定投成本) × (价格/指数增长估值)"
              >
                Ahr999 囤币指标
              </button>
            )}
            <RefreshButton
              onDone={() => {
                loadSummary()
                api
                  .getAssets()
                  .then((res) => setAssets(res.assets || []))
                  .catch(() => {})
              }}
            />
            <div className="hero-note">
              {updatedText
                ? `最后运行：${updatedText}${statusLabel ? `（${statusLabel}）` : ''}`
                : '暂无运行记录'}
            </div>
          </section>

          {ahrView ? (
            <Ahr999Panel asset={asset} disclaimer={summary.disclaimer_card} />
          ) : cycleView ? (
            <CycleOverlayPanel
              asset={asset}
              disclaimer={summary.disclaimer_card}
            />
          ) : selected ? (
            <div className="layout-detail">
              <IndicatorList
                indicators={filtered}
                selectedId={selectedId}
                onSelect={selectIndicator}
                collapsed={sidebarCollapsed}
                onToggleCollapse={() => setSidebarCollapsed((v) => !v)}
              />
              <div className="content">
                <IndicatorDetail
                  indicator={selected}
                  onBack={clearSelection}
                  disclaimer={summary.disclaimer_card}
                />
              </div>
            </div>
          ) : (
            <>
              <div className="score-row">
                <ScorePanel
                  type="bottom"
                  score={summary.bottom_score?.score ?? 0}
                  maxScore={summary.bottom_score?.max_score ?? 4}
                  conditions={summary.bottom_score?.conditions_met || []}
                />
                <ScorePanel
                  type="top"
                  score={summary.top_score?.score ?? 0}
                  maxScore={summary.top_score?.max_score ?? 4}
                  conditions={summary.top_score?.conditions_met || []}
                />
              </div>

              {filtered.length === 0 ? (
                <p className="empty-hint">没有匹配的指标，换个关键词试试。</p>
              ) : (
                <SummaryGrid
                  indicators={filtered}
                  onSelect={selectIndicator}
                  disclaimer={summary.disclaimer_card}
                  layers={summary.layers}
                />
              )}
            </>
          )}
        </main>
      )}

      <FooterDisclaimer text={summary?.disclaimer_footer} />
    </div>
  )
}
