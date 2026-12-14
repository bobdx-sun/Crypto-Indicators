/**
 * CycleStatsPanel.jsx — 周期规律统计检验
 *
 * 两个面板，对应后端 cycle_stats.py：
 *
 *  A. 证伪面板 —— 「三线合一」看起来像规律，但只有 4 个周期、3 个历史配对，
 *     而且日线指标高度自相关。这里不做任何预测，只回答一个问题：
 *     看到的相似性，是否超出了随机水平？
 *
 *  C. 日线价格严格检验 —— 换用更长的价格序列（BTC 自 2010-07 起约 6000 天），
 *     看「按减半对齐」是否真的特殊、价格里是否真有 ~4 年周期、
 *     以及周期相位对前瞻收益有没有区分度。
 *
 * 刻意不输出「预测成功概率」：样本量根本支撑不了这种数字，
 * 显示出来只会误导交易决策。
 */

import { useEffect, useMemo, useRef, useState } from 'react'
import * as echarts from 'echarts'
import { api } from '../api'
import { t } from '../i18n'
import { CardDisclaimer } from './Disclaimer'

const num = (v, nd = 3) =>
  v === null || v === undefined || Number.isNaN(Number(v)) ? '—' : Number(v).toFixed(nd)

const pct = (v, nd = 1) =>
  v === null || v === undefined || Number.isNaN(Number(v))
    ? '—'
    : `${(Number(v) * 100).toFixed(nd)}%`

/** 判定徽标：显著 = 需要警惕（可能是数据挖掘），不显著 = 与随机无异 */
function Verdict({ value }) {
  if (!value || value === '无法判定') return <span className="verdict muted">无法判定</span>
  const sig = value === '显著'
  return <span className={`verdict ${sig ? 'warn' : 'ok'}`}>{value}</span>
}

/** 通用 ECharts 容器（与 CycleChart 相同的生命周期处理） */
function MiniChart({ option, height = 260, label }) {
  const ref = useRef(null)
  const chartRef = useRef(null)

  useEffect(() => {
    if (!ref.current) return undefined
    const chart = echarts.init(ref.current, null, { renderer: 'canvas' })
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

  return <div ref={ref} style={{ width: '100%', height: `${height}px` }} aria-label={label} />
}

export default function CycleStatsPanel({
  asset = 'btc',
  indicatorId = 'mvrv',
  anchorSet = null,
  monthsBefore = 0,
  monthsAfter = 72,
  disclaimer,
}) {
  const [falsify, setFalsify] = useState(null)
  const [price, setPrice] = useState(null)
  const [loading, setLoading] = useState(true)
  const [priceLoading, setPriceLoading] = useState(true)
  const [error, setError] = useState(null)
  const [widthIdx, setWidthIdx] = useState(0)
  const [horizonIdx, setHorizonIdx] = useState(2)

  // 证伪面板跟着当前指标 / 锚点集 / 显示范围走
  useEffect(() => {
    let alive = true
    setLoading(true)
    setError(null)
    api
      .getCycleFalsify({ indicatorId, monthsBefore, monthsAfter, anchorSet })
      .then((res) => {
        if (!alive) return
        setFalsify(res)
        setWidthIdx(0)
      })
      .catch((e) => alive && setError(e.message || t('loadFailed')))
      .finally(() => alive && setLoading(false))
    return () => {
      alive = false
    }
  }, [asset, indicatorId, anchorSet, monthsBefore, monthsAfter])

  // 价格检验只跟资产 / 锚点集有关
  useEffect(() => {
    let alive = true
    setPriceLoading(true)
    api
      .getPriceCycleTest({ anchorSet })
      .then((res) => {
        if (!alive) return
        setPrice(res)
        setHorizonIdx(2)
      })
      .catch(() => alive && setPrice(null))
      .finally(() => alive && setPriceLoading(false))
    return () => {
      alive = false
    }
  }, [asset, anchorSet])

  const widths = falsify?.widths || []
  const cur = widths[Math.min(widthIdx, Math.max(0, widths.length - 1))] || null
  const horizons = price?.phase_returns || []
  const curH = horizons[Math.min(horizonIdx, Math.max(0, horizons.length - 1))] || null

  // ---- 扫描曲线 + 随机带 ----
  const scanOption = useMemo(() => {
    if (!cur) return null
    const xs = cur.scan.start_m
    const band = xs
      .map((x, i) => [x, cur.null_band.p05[i], cur.null_band.p95[i]])
      .filter((d) => d[1] !== null && d[2] !== null)
    const line = xs.map((x, i) => [x, cur.scan.r[i]])
    const bandMap = new Map(band.map((d) => [d[0], d]))

    return {
      animation: false,
      backgroundColor: 'transparent',
      grid: { left: 58, right: 24, top: 30, bottom: 46 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(17,24,39,0.94)',
        borderColor: 'rgba(148,163,184,0.25)',
        textStyle: { color: '#e5e7eb', fontSize: 12 },
        formatter: (params) => {
          const lineParam = params.find((p) => p.seriesName === '观测 r')
          if (!lineParam) return ''
          const x = lineParam.value[0]
          const b = bandMap.get(x)
          const rows = [
            `<div style="font-weight:600;margin-bottom:4px">窗口起点：${x > 0 ? '+' : ''}${Number(x).toFixed(1)} 个月</div>`,
            `<div>观测平均相关 r = <b>${num(lineParam.value[1])}</b></div>`,
          ]
          if (b) {
            rows.push(
              `<div style="color:#94a3b8">随机带 p05–p95：${num(b[1])} ~ ${num(b[2])}</div>`
            )
          }
          return rows.join('')
        },
      },
      legend: {
        top: 0,
        left: 0,
        textStyle: { color: '#94a3b8', fontSize: 12 },
        itemWidth: 14,
        itemHeight: 8,
        data: ['观测 r', '随机带（p05–p95）'],
      },
      xAxis: {
        type: 'value',
        name: '窗口起点（距锚点月数）',
        nameLocation: 'middle',
        nameGap: 28,
        nameTextStyle: { color: '#64748b', fontSize: 11 },
        axisLine: { lineStyle: { color: '#334155' } },
        axisLabel: { color: '#94a3b8', formatter: (v) => (v > 0 ? `+${v}` : `${v}`) },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.08)' } },
      },
      yAxis: {
        type: 'value',
        min: -1,
        max: 1,
        name: '平均两两相关 r',
        nameTextStyle: { color: '#64748b', fontSize: 11, align: 'left' },
        axisLabel: { color: '#94a3b8' },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.12)' } },
      },
      series: [
        {
          name: '随机带（p05–p95）',
          type: 'custom',
          silent: true,
          data: band,
          encode: { x: 0, y: [1, 2] },
          renderItem: (params, apiObj) => {
            const p1 = apiObj.coord([apiObj.value(0), apiObj.value(1)])
            const p2 = apiObj.coord([apiObj.value(0), apiObj.value(2)])
            const w = 4
            return {
              type: 'rect',
              shape: {
                x: p1[0] - w / 2,
                y: Math.min(p1[1], p2[1]),
                width: w,
                height: Math.max(1, Math.abs(p1[1] - p2[1])),
              },
              style: { fill: 'rgba(148,163,184,0.22)' },
            }
          },
          z: 1,
        },
        {
          name: '观测 r',
          type: 'line',
          showSymbol: false,
          connectNulls: false,
          lineStyle: { width: 2, color: '#5b8def' },
          itemStyle: { color: '#5b8def' },
          data: line,
          z: 3,
          markLine: cur.best?.start_m !== null && cur.best?.start_m !== undefined
            ? {
                silent: true,
                symbol: 'none',
                data: [{ xAxis: cur.best.start_m }],
                lineStyle: { color: '#f59e0b', width: 1, type: 'dashed' },
                label: {
                  formatter: `最佳 ${num(cur.best.r, 2)}`,
                  color: '#fcd34d',
                  fontSize: 11,
                  position: 'insideEndTop',
                },
              }
            : undefined,
        },
      ],
    }
  }, [cur])

  // ---- 相位 → 前瞻收益柱状图 ----
  const phaseOption = useMemo(() => {
    if (!curH) return null
    const cats = curH.buckets.map((b) => `${b.from_m}–${b.to_m}月`)
    const vals = curH.buckets.map((b) =>
      b.mean_return === null || b.mean_return === undefined
        ? null
        : Number((b.mean_return * 100).toFixed(2))
    )
    return {
      animation: false,
      backgroundColor: 'transparent',
      grid: { left: 58, right: 24, top: 26, bottom: 46 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(17,24,39,0.94)',
        borderColor: 'rgba(148,163,184,0.25)',
        textStyle: { color: '#e5e7eb', fontSize: 12 },
        formatter: (params) => {
          const p = params[0]
          const b = curH.buckets[p.dataIndex]
          return [
            `<div style="font-weight:600;margin-bottom:4px">减半后 ${b.from_m}–${b.to_m} 个月</div>`,
            `<div>平均 ${curH.horizon_days} 天收益：<b>${vals[p.dataIndex] === null ? '—' : `${vals[p.dataIndex]}%`}</b></div>`,
            `<div style="color:#94a3b8">相对全样本均值：${pct(b.excess)}</div>`,
            `<div style="color:#94a3b8">样本天数：${b.n}</div>`,
          ].join('')
        },
      },
      xAxis: {
        type: 'category',
        data: cats,
        axisLine: { lineStyle: { color: '#334155' } },
        axisLabel: { color: '#94a3b8', fontSize: 11 },
      },
      yAxis: {
        type: 'value',
        name: `平均 ${curH.horizon_days} 天收益（%）`,
        nameTextStyle: { color: '#64748b', fontSize: 11, align: 'left' },
        axisLabel: { color: '#94a3b8', formatter: (v) => `${v}%` },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.12)' } },
      },
      series: [
        {
          type: 'bar',
          data: vals.map((v) => ({
            value: v,
            // 涨红跌绿（A股/中文市场惯例）
            itemStyle: { color: v === null ? '#475569' : v >= 0 ? '#ef4444' : '#22c55e' },
          })),
          barMaxWidth: 38,
          markLine: {
            silent: true,
            symbol: 'none',
            data: [{ yAxis: Number((curH.overall_return * 100).toFixed(2)) }],
            lineStyle: { color: '#94a3b8', type: 'dashed', width: 1 },
            label: { formatter: '全样本均值', color: '#94a3b8', fontSize: 11 },
          },
        },
      ],
    }
  }, [curH])

  const ac = falsify?.autocorr

  return (
    <div className="cycle-stats">
      {/* ================= A. 证伪面板 ================= */}
      <section className="card">
        <h2>周期规律统计检验（证伪面板）</h2>
        <p className="cycle-note">
          这<strong>不是</strong>预测工具。它只回答一个问题：叠加图里看到的相似性，
          是否超出了随机水平。做法是把每条曲线各自循环平移随机长度（保留它自身的自相关结构，
          只破坏跨周期对齐），<strong>用完全相同的扫描流程</strong>去跑随机数据，
          再看真实数据挑出的最佳窗口能不能排到前面。
        </p>

        {error && <div className="alert alert-error">{t('loadFailed')}：{error}</div>}
        {loading && <div className="chart-loading">{t('loading')}</div>}

        {!loading && !error && !falsify?.available && (
          <p className="empty-hint">{falsify?.reason || '该指标暂无可检验的数据。'}</p>
        )}

        {!loading && falsify?.available && (
          <>
            {/* 有效样本量 */}
            <h3 className="stats-h3">① 这个指标本身有多「平滑」</h3>
            <p className="cycle-note">
              日线{ac?.r1 !== null && ac?.r1 !== undefined ? `一阶自相关 ρ1 = ${num(ac.r1, 4)}` : ''}
              {ac?.r1_raw !== null && ac?.r1_raw !== undefined
                ? `（未截尾 ${num(ac.r1_raw, 3)} —— 序列最早期有几个极端点，会把未截尾的自相关整个拽低）`
                : ''}
              。用积分自相关时间 τ 折算后，窗口里真正独立的观测数是：
            </p>
            <div className="table-scroll">
              <table className="cycle-table">
                <thead>
                  <tr>
                    <th>窗口宽度</th>
                    <th>名义天数</th>
                    <th>自相关时间 τ</th>
                    <th>独立观测数 n_eff</th>
                    <th>说明</th>
                  </tr>
                </thead>
                <tbody>
                  {(ac?.items || []).map((it) => (
                    <tr key={it.width_days}>
                      <td>{it.width_days} 天</td>
                      <td className="num">{it.width_days}</td>
                      <td className="num">{num(it.tau, 1)}</td>
                      <td className="num">
                        <strong>{num(it.n_eff, 2)}</strong>
                      </td>
                      <td className="muted">
                        {it.n_eff < 1
                          ? '连 1 个独立观测都不到'
                          : it.n_eff < 3
                          ? '噪声主导'
                          : '勉强可用'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* 窗口宽度选择 + 扫描图 */}
            <h3 className="stats-h3">② 扫描窗口，看「最佳相关」是否超出随机</h3>
            <div className="chart-toolbar">
              <div className="toolbar-group">
                <span className="toolbar-label">窗口宽度</span>
                {widths.map((w, i) => (
                  <button
                    key={w.width_days}
                    className={`chip ${i === widthIdx ? 'chip-active' : ''}`}
                    onClick={() => setWidthIdx(i)}
                  >
                    {w.width_days} 天
                  </button>
                ))}
              </div>
            </div>

            {cur && scanOption && <MiniChart option={scanOption} height={280} label="窗口扫描相关曲线" />}

            {cur && (
              <div className="table-scroll">
                <table className="cycle-table">
                  <tbody>
                    <tr>
                      <th>扫描窗口数</th>
                      <td className="num">{cur.n_windows}</td>
                      <th>最佳窗口</th>
                      <td className="num">
                        {cur.best.start_m === null
                          ? '—'
                          : `起点 ${cur.best.start_m > 0 ? '+' : ''}${cur.best.start_m} 月，r = ${num(cur.best.r)}`}
                        （{cur.best.n_pairs} 个配对）
                      </td>
                    </tr>
                    <tr>
                      <th>随机数据扫描出的最优 r</th>
                      <td className="num">
                        均值 {num(cur.null.mean_best_r)}（p05–p95：{num(cur.null.p05_best_r)} ~{' '}
                        {num(cur.null.p95_best_r)}）
                      </td>
                      <th>置换 p 值</th>
                      <td className="num">
                        {num(cur.null.p_value)}（{cur.null.n_perm} 次） <Verdict value={cur.verdict} />
                      </td>
                    </tr>
                    <tr>
                      <th>时间错位对照</th>
                      <td className="num">
                        对齐 {num(cur.shift_control.aligned_r)} / +12 月{' '}
                        {num(cur.shift_control.plus_r)} / −12 月 {num(cur.shift_control.minus_r)}
                      </td>
                      <th>方向一致率</th>
                      <td className="num">
                        历史配对 {pct(cur.direction_agreement.pairwise)}（50% = 抛硬币）
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            )}
            <p className="cycle-note">
              「错位对照」里对齐几乎总是更好 —— 那只是因为指标本身很平滑，
              错开后相关必然掉下来，<strong>不能</strong>当作周期规律的证据。
              真正要看的是上面那个置换 p 值：它把「曲线很平滑」这件事也一起算进随机基准里了。
            </p>

            {/* 留一法样本外 */}
            <h3 className="stats-h3">③ 留一法：用历史周期预测被留出的那个周期</h3>
            <p className="cycle-note">
              每次留出一个周期，用其余周期挑出最佳窗口，再看被留出的周期在这个窗口里
              是否复现。候选窗口只取被留出周期<strong>有数据</strong>的范围。
            </p>
            <div className="table-scroll">
              <table className="cycle-table">
                <thead>
                  <tr>
                    <th>留出周期</th>
                    <th>训练挑出的窗口</th>
                    <th>训练 r</th>
                    <th>样本外 r</th>
                    <th>方向一致率</th>
                    <th>是否复现</th>
                  </tr>
                </thead>
                <tbody>
                  {(cur?.oos || []).map((o) => {
                    const ok = o.test_r !== null && o.train_r !== null && o.test_r >= o.train_r
                    return (
                      <tr key={o.held_out}>
                        <td>{o.label}</td>
                        <td className="num">
                          {o.train_start_m === null
                            ? '—'
                            : `${o.train_start_m > 0 ? '+' : ''}${o.train_start_m} 月`}
                        </td>
                        <td className="num">{num(o.train_r)}</td>
                        <td className="num">{num(o.test_r)}</td>
                        <td className="num">{pct(o.direction)}</td>
                        <td>
                          {o.test_r === null ? (
                            <span className="muted">无覆盖</span>
                          ) : (
                            <span className={`verdict ${ok ? 'ok' : 'no'}`}>
                              {ok ? '复现' : '未复现'}
                            </span>
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            {falsify.conclusion && (
              <div className="alert alert-warn">
                <strong>结论：</strong>
                {falsify.conclusion}
              </div>
            )}
          </>
        )}

        <CardDisclaimer text={disclaimer} />
      </section>

      {/* ================= C. 日线价格严格检验 ================= */}
      <section className="card">
        <h2>日线价格严格检验（换更长的数据）</h2>
        <p className="cycle-note">
          链上指标只有 {falsify?.n_cycles ?? '几'} 个周期，样本量是硬伤。价格序列长得多
          （{price?.price_range ? `${price.price_range.start} ~ ${price.price_range.end}，${price.price_range.n_days} 天` : '—'}
          ），可以做三类更严格的检验。
        </p>

        {priceLoading && <div className="chart-loading">{t('loading')}</div>}

        {!priceLoading && !price?.available && (
          <p className="empty-hint">暂无价格检验结果。</p>
        )}

        {price?.available && (
          <>
            <h3 className="stats-h3">① 安慰剂锚点：减半日期真的特殊吗</h3>
            <p className="cycle-note">
              统计量：{price.placebo.statistic}。
              零分布是「保持同样的间隔结构、只把整体起点随机挪动」的锚点组。
            </p>
            <div className="table-scroll">
              <table className="cycle-table">
                <thead>
                  <tr>
                    <th>对照</th>
                    <th>观测值</th>
                    <th>随机均值</th>
                    <th>随机 p95</th>
                    <th>p 值</th>
                    <th>判定</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>同样间隔的随机起点</td>
                    <td className="num">{num(price.placebo.observed)}</td>
                    <td className="num">{num(price.placebo.same_spacing.null_mean)}</td>
                    <td className="num">{num(price.placebo.same_spacing.null_p95)}</td>
                    <td className="num">{num(price.placebo.same_spacing.p_value)}</td>
                    <td>
                      <Verdict value={price.placebo.verdict} />
                      <span className="verdict-partial">
                        （观测值排在随机分布的 {num(price.placebo.same_spacing.percentile, 1)}% 分位）
                      </span>
                    </td>
                  </tr>
                  <tr>
                    <td>完全随机的日期</td>
                    <td className="num">{num(price.placebo.observed)}</td>
                    <td className="num">{num(price.placebo.random_dates.null_mean)}</td>
                    <td className="num">{num(price.placebo.random_dates.null_p95)}</td>
                    <td className="num">{num(price.placebo.random_dates.p_value)}</td>
                    <td>
                      <Verdict
                        value={
                          price.placebo.random_dates.p_value === null
                            ? '无法判定'
                            : price.placebo.random_dates.p_value < 0.05
                            ? '显著'
                            : '不显著'
                        }
                      />
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            <h3 className="stats-h3">② 谱检验：价格里真有 ~4 年周期吗</h3>
            {price.spectral?.available ? (
              <div className="table-scroll">
                <table className="cycle-table">
                  <tbody>
                    <tr>
                      <th>最强谱峰周期</th>
                      <td className="num">{num(price.spectral.peak_period_days, 0)} 天</td>
                      <th>相对 AR(1) 红噪声</th>
                      <td className="num">
                        p = {num(price.spectral.p_peak)}（{price.spectral.n_surrogates} 条替代序列）
                      </td>
                    </tr>
                    <tr>
                      <th>4 年附近频点</th>
                      <td className="num">
                        实际落在 {num(price.spectral.target_bin_period_days, 0)} 天，单点 p ={' '}
                        {num(price.spectral.p_target)}
                      </td>
                      <th>周期分辨率</th>
                      <td className="num">约 ±{num(price.spectral.period_resolution_days, 0)} 天</td>
                    </tr>
                    <tr>
                      <th>滞后 1461 天自相关</th>
                      <td className="num">{num(price.spectral.acf_at_target)}</td>
                      <th>在 700–2200 天各滞后中的分位</th>
                      <td className="num">{pct(price.spectral.acf_percentile)}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="empty-hint">{price.spectral?.reason || '谱检验不可用。'}</p>
            )}
            <p className="cycle-note">
              频率分辨率 = 周期²/样本数。{price.spectral?.available
                ? `这段 ${(price.spectral.n / 365.25).toFixed(0)} 年的数据在 4 年附近的分辨率约 ±${num(price.spectral.period_resolution_days, 0)} 天，`
                : ''}
              也就是说<strong>分不清 4 年和 4.5 年</strong>；「4 年那个频点单点 p 值」对零分布设定很敏感，
              不宜单独引用。
            </p>

            <h3 className="stats-h3">③ 相位 → 前瞻收益：减半后第 X 个月买入有优势吗</h3>
            <div className="chart-toolbar">
              <div className="toolbar-group">
                <span className="toolbar-label">持有期</span>
                {horizons.map((h, i) => (
                  <button
                    key={h.horizon_days}
                    className={`chip ${i === horizonIdx ? 'chip-active' : ''}`}
                    onClick={() => setHorizonIdx(i)}
                  >
                    {h.horizon_days} 天
                  </button>
                ))}
              </div>
            </div>

            {curH && phaseOption && (
              <MiniChart option={phaseOption} height={260} label="相位分桶前瞻收益" />
            )}

            {curH && (
              <div className="table-scroll">
                <table className="cycle-table">
                  <tbody>
                    <tr>
                      <th>分桶极差（最好 − 最差）</th>
                      <td className="num">{pct(curH.spread)}</td>
                      <th>锚点平移后的随机极差</th>
                      <td className="num">
                        均值 {pct(curH.null_spread_mean)}，p95 {pct(curH.null_spread_p95)}
                      </td>
                    </tr>
                    <tr>
                      <th>置换 p 值</th>
                      <td className="num">
                        {num(curH.p_value)}（{curH.n_perm} 次） <Verdict value={curH.verdict} />
                      </td>
                      <th>全样本平均收益</th>
                      <td className="num">{pct(curH.overall_return)}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            )}
            <p className="cycle-note">
              柱状图看起来往往很有规律（减半后 6–12 个月收益高、18–24 个月为负），
              但零分布是「把所有锚点整体平移随机天数」重算一遍 —— 只要价格本身有趋势和波动聚集，
              随机锚点也能得到差不多大的极差。判定栏才是结论。
            </p>

            {price.conclusion && (
              <div className="alert alert-warn">
                <strong>结论：</strong>
                {price.conclusion}
              </div>
            )}
          </>
        )}

        <CardDisclaimer text={disclaimer} />
      </section>
    </div>
  )
}
