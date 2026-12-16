/**
 * RefreshButton.jsx — 「立即拉取最新数据」按钮
 *
 * 两种形态：
 *
 *  1. 实时模式（本机 FastAPI）：POST /api/etl/run，后台跑 BTC + ETH 的 ETL，
 *     每 2 秒轮询 /api/etl/status，跑完回调 onDone() 让页面重新拉摘要。
 *     同一时刻只允许一个任务，重复点击会收到 409，按钮显示「正在运行」。
 *
 *  2. 静态模式（GitHub Pages）：线上没有后端，ETL 只能由 GitHub Actions 跑。
 *     按钮改成跳转 Actions 的 workflow 页面，在那里点「Run workflow」
 *     （需要已登录 GitHub；token 不能放进公开静态站，所以不做直连触发）。
 */

import { useEffect, useRef, useState } from 'react'
import { isStaticMode, runEtl, getEtlStatus } from '../api'

/** 静态站上手动更新数据的入口（GitHub Actions 的 workflow 页面） */
const ACTIONS_URL =
  'https://github.com/bobdx-sun/Crypto-Indicators/actions/workflows/daily_update.yml'

const POLL_MS = 2000

function summarize(state) {
  const parts = []
  for (const [asset, info] of Object.entries(state.assets || {})) {
    const sym = asset.toUpperCase()
    if (info.status === 'success') {
      const rows = info.rows_fetched ?? 0
      parts.push(`${sym} +${rows} 行`)
    } else {
      parts.push(`${sym} 失败`)
    }
  }
  return parts.join('，')
}

export default function RefreshButton({ onDone }) {
  const [phase, setPhase] = useState('idle') // idle | running | success | failed
  const [note, setNote] = useState('')
  const timer = useRef(null)

  // 卸载时停掉轮询
  useEffect(() => () => clearInterval(timer.current), [])

  if (isStaticMode) {
    return (
      <a
        className="refresh-btn"
        href={ACTIONS_URL}
        target="_blank"
        rel="noopener noreferrer"
        title="线上站点的数据由 GitHub Actions 每天更新；点此前往手动触发 Run workflow"
      >
        手动更新数据 ↗
      </a>
    )
  }

  const stop = () => {
    clearInterval(timer.current)
    timer.current = null
  }

  const start = async () => {
    if (phase === 'running') return
    setPhase('running')
    setNote('正在拉取…')
    try {
      await runEtl('auto')
    } catch (e) {
      if (e.status === 409) {
        // 已经有任务在跑：直接接着轮询，不算错误
        setNote('已有任务在运行，等待完成…')
      } else {
        setPhase('failed')
        setNote(e.message || '触发失败')
        return
      }
    }

    stop()
    timer.current = setInterval(async () => {
      try {
        const st = await getEtlStatus()
        if (st.running) {
          setNote(st.current_asset ? `正在拉取 ${st.current_asset.toUpperCase()}…` : '正在拉取…')
          return
        }
        stop()
        if (st.status === 'success') {
          setPhase('success')
          setNote(`已更新：${summarize(st) || '无新数据'}`)
        } else {
          setPhase('failed')
          setNote(st.message || 'ETL 失败')
        }
        onDone?.()
      } catch (e) {
        stop()
        setPhase('failed')
        setNote(e.message || '查询进度失败')
      }
    }, POLL_MS)
  }

  const label = phase === 'running' ? '拉取中…' : '立即拉取最新数据'

  return (
    <span className="refresh-wrap">
      <button
        type="button"
        className={`refresh-btn${phase === 'running' ? ' is-running' : ''}`}
        onClick={start}
        disabled={phase === 'running'}
        title="从 Coin Metrics 拉取 BTC / ETH 的最新数据并重算派生指标（约 1 分钟）"
      >
        {label}
      </button>
      {note && (
        <span className={`refresh-note refresh-note-${phase}`} role="status">
          {note}
        </span>
      )}
    </span>
  )
}
