/**
 * ScorePanel.jsx — 抄底 / 逃顶得分卡片（§6 得分规则）
 */

import { t } from '../i18n'

function ConditionRow({ cond }) {
  const state = !cond.available ? 'unknown' : cond.met ? 'met' : 'unmet'
  const icon = state === 'met' ? '✓' : state === 'unmet' ? '✕' : '?'
  return (
    <li className={`cond cond-${state}`}>
      <span className="cond-icon" aria-hidden="true">{icon}</span>
      <span className="cond-label">{cond.label}</span>
      <code className="cond-rule">{cond.rule}</code>
    </li>
  )
}

export default function ScorePanel({ type, score, maxScore, conditions = [] }) {
  const isBottom = type === 'bottom'
  const ratio = maxScore ? score / maxScore : 0

  return (
    <section className={`card score-card ${isBottom ? 'score-bottom' : 'score-top'}`}>
      <div className="score-head">
        <h3>{isBottom ? t('bottomScore') : t('topScore')}</h3>
        <div className="score-value">
          <strong>{score}</strong>
          <span>/ {maxScore}</span>
        </div>
      </div>

      <div className="score-bar" role="progressbar" aria-valuenow={score} aria-valuemin={0} aria-valuemax={maxScore}>
        <div className="score-bar-fill" style={{ width: `${ratio * 100}%` }} />
      </div>

      <ul className="cond-list">
        {conditions.map((c) => (
          <ConditionRow key={c.rule} cond={c} />
        ))}
      </ul>

      <p className="score-hint">
        {isBottom
          ? '得分越高，说明越多底部特征同时成立（历史规律总结，非投资建议）'
          : '得分越高，说明越多顶部特征同时成立（历史规律总结，非投资建议）'}
      </p>
    </section>
  )
}
