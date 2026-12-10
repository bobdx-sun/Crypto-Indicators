#!/usr/bin/env bash
# update_data.sh — 数据更新便捷入口（规格书 §10 交付物 1）
#
#   ./update_data.sh            自动判断全量 / 增量
#   ./update_data.sh full       强制全量重拉
#   ./update_data.sh check      仅做数据完整性检查
#
# 依赖：python3、requirements.txt 中的包。

set -euo pipefail

cd "$(dirname "$0")"
MODE="${1:-auto}"

case "$MODE" in
  auto|full|incr)
    python backend/etl.py --mode "$MODE"
    ;;
  check)
    python backend/etl.py --check
    ;;
  recalc)
    python backend/etl.py --recalc-only
    ;;
  *)
    echo "用法: $0 [auto|full|incr|check|recalc]" >&2
    exit 1
    ;;
esac
