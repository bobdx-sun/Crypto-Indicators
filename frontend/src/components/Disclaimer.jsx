/**
 * Disclaimer.jsx — 免责声明（§8：每个指标卡片下方必须显示）
 */

export function CardDisclaimer({ text }) {
  return (
    <p className="disclaimer disclaimer-card">
      {text || '⚠️ 本指标仅为历史规律总结，不构成任何投资建议。加密货币市场具有高度不确定性，过去的表现不代表未来结果。'}
    </p>
  )
}

export function FooterDisclaimer({ text }) {
  return (
    <footer className="site-footer">
      <p className="disclaimer disclaimer-footer">
        {text || '数据来源：Coin Metrics Community API。本站不提供任何形式的财务建议，所有内容仅供参考学习。交易风险自负。'}
      </p>
    </footer>
  )
}
