"""
database.py — 数据库连接与操作封装（SQLite）

对应规格书 §4 数据库 Schema 设计。
设计要点：
  - raw_metrics          原子指标（Coin Metrics 原始字段）长表
  - derived_indicators   派生指标长表（不重复存储原始数据，§3）
  - indicators           指标元数据注册表（由 indicators.json 导入）
  - etl_runs             ETL 运行日志（§9 监控：记录每次拉取行数与耗时）

SQLite 在并发写入时容易出现 database is locked，
因此统一开启 WAL 模式 + busy_timeout。
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

# --------------------------------------------------------------------------
# 路径与常量
# --------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DEFAULT_DB_PATH = DATA_DIR / "btc_indicators.db"

# 允许通过环境变量覆盖（Docker / CI 场景）
DB_PATH = Path(os.environ.get("BTC_DB_PATH", DEFAULT_DB_PATH))

# --------------------------------------------------------------------------
# 多资产支持（BTC / ETH）
# --------------------------------------------------------------------------
# 设计取舍：每个资产使用独立的 SQLite 文件，而不是在表里加 asset 列。
# 原因：
#   1. 现有 BTC 库结构零改动 —— 不存在迁移失败导致线上库损坏的风险；
#   2. 两个资产的 ETL 可以互不干扰地独立运行（定时任务错峰即可）；
#   3. 指标元数据本身就按资产不同（ETH 没有算力类指标），独立文件更直观。
# 代价：无法用一条 SQL 跨资产查询 —— 本项目没有这个需求。

SUPPORTED_ASSETS = ("btc", "eth")
DEFAULT_ASSET = "btc"


def db_path_for(asset: str = DEFAULT_ASSET) -> Path:
    """
    返回某资产的数据库路径。

    环境变量优先级：
      1. BTC_DB_PATH / ETH_DB_PATH  —— 指定资产的显式路径（Docker compose 用）
      2. INDICATORS_DB_DIR          —— 指定目录（容器内数据卷）
      3. 默认 data/{asset}_indicators.db

    BTC 额外保留旧行为：未设置 BTC_DB_PATH 时使用 BTC_DB_PATH 的历史默认值，
    保证现有部署不受影响。
    """
    a = (asset or DEFAULT_ASSET).lower()
    if a not in SUPPORTED_ASSETS:
        raise ValueError(f"不支持的资产: {asset!r}（可选: {', '.join(SUPPORTED_ASSETS)}）")

    explicit = os.environ.get(f"{a.upper()}_DB_PATH")
    if explicit:
        return Path(explicit)

    data_dir = os.environ.get("INDICATORS_DB_DIR")
    if data_dir:
        return Path(data_dir) / f"{a}_indicators.db"

    return DATA_DIR / f"{a}_indicators.db"


def asset_has_data(asset: str = DEFAULT_ASSET) -> bool:
    """该资产的库是否已存在且有派生指标数据（用于前端判断是否展示切换器）。"""
    path = db_path_for(asset)
    if not path.exists():
        return False
    try:
        conn = _connect(path)
        try:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM derived_indicators"
            ).fetchone()
            return bool(row and row["n"] > 0)
        finally:
            conn.close()
    except sqlite3.Error:
        return False

SCHEMA_SQL = """
-- §4.1 原子数据表 ---------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw_metrics (
    date   DATE        NOT NULL,
    metric VARCHAR(64) NOT NULL,   -- 字段名，如 'PriceUSD'
    value  DOUBLE PRECISION,
    PRIMARY KEY (date, metric)
);

-- §4.2 派生数据表 ---------------------------------------------------------
CREATE TABLE IF NOT EXISTS derived_indicators (
    date          DATE         NOT NULL,
    indicator_id  VARCHAR(128) NOT NULL,  -- 如 'realised_price'
    value         DOUBLE PRECISION,
    signal_status VARCHAR(16),            -- 'buy' / 'sell' / 'neutral' / null
    PRIMARY KEY (date, indicator_id)
);

-- §4.3 指标注册表（元数据）-----------------------------------------------
CREATE TABLE IF NOT EXISTS indicators (
    indicator_id  VARCHAR(128) PRIMARY KEY,
    name_cn       VARCHAR(128) NOT NULL,
    name_en       VARCHAR(128),
    formula       TEXT,
    deps          TEXT,                   -- JSON 数组
    layer         VARCHAR(8),
    signal_buy    TEXT,
    signal_sell   TEXT,
    caveat        TEXT,
    history_note  TEXT,
    chart_type    VARCHAR(32),
    y_axis_label  VARCHAR(64),
    unit          VARCHAR(32),
    display_order INTEGER,
    is_active     BOOLEAN DEFAULT 1,
    extra_warn    TEXT
);

-- §9 监控：ETL 运行日志 ---------------------------------------------------
CREATE TABLE IF NOT EXISTS etl_runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TIMESTAMP NOT NULL,
    finished_at   TIMESTAMP,
    mode          VARCHAR(32),           -- 'full' / 'incremental'
    rows_fetched  INTEGER DEFAULT 0,
    rows_written  INTEGER DEFAULT 0,
    duration_sec  REAL,
    status        VARCHAR(16),           -- 'success' / 'failed'
    message       TEXT
);

CREATE INDEX IF NOT EXISTS idx_raw_metric_date  ON raw_metrics(metric, date);
CREATE INDEX IF NOT EXISTS idx_derived_id_date  ON derived_indicators(indicator_id, date);
CREATE INDEX IF NOT EXISTS idx_indicators_layer ON indicators(layer, display_order);
"""


# --------------------------------------------------------------------------
# 连接管理
# --------------------------------------------------------------------------

def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    # WAL：读不阻塞写；busy_timeout：遇到锁自动等待而不是立刻报错
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=30000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def get_conn(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """事务性连接：正常退出提交，异常回滚。"""
    conn = _connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    """创建全部表结构（幂等）。"""
    with get_conn(db_path) as conn:
        conn.executescript(SCHEMA_SQL)


# --------------------------------------------------------------------------
# 原子数据读写
# --------------------------------------------------------------------------

def upsert_raw_metrics(rows: Sequence[tuple[str, str, float | None]],
                       db_path: Path | None = None) -> int:
    """
    批量写入原子指标。
    rows: [(date_iso, metric, value), ...]
    冲突时覆盖（Coin Metrics 会回填历史修正值）。
    """
    if not rows:
        return 0
    with get_conn(db_path) as conn:
        conn.executemany(
            "INSERT INTO raw_metrics(date, metric, value) VALUES (?, ?, ?) "
            "ON CONFLICT(date, metric) DO UPDATE SET value = excluded.value",
            rows,
        )
    return len(rows)


def get_max_raw_date(db_path: Path | None = None) -> str | None:
    """返回 raw_metrics 中最大的日期（§5.2 增量起点）。"""
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT MAX(date) AS d FROM raw_metrics").fetchone()
    return row["d"] if row and row["d"] else None


def load_raw_dataframe(db_path: Path | None = None):
    """
    读出全部原子指标并透视为宽表 DataFrame（index=date, columns=metric）。
    派生指标计算全程在内存中基于该宽表完成。
    """
    import pandas as pd

    with get_conn(db_path) as conn:
        df = pd.read_sql_query(
            "SELECT date, metric, value FROM raw_metrics ORDER BY date", conn
        )
    if df.empty:
        return pd.DataFrame()
    df["date"] = pd.to_datetime(df["date"])
    wide = df.pivot_table(index="date", columns="metric", values="value", aggfunc="last")
    return wide.sort_index()


# --------------------------------------------------------------------------
# 派生数据读写
# --------------------------------------------------------------------------

def replace_derived(indicator_id: str,
                    records: Iterable[tuple[str, float | None, str | None]],
                    db_path: Path | None = None) -> int:
    """
    全量替换某个派生指标的数据。
    派生指标依赖滚动窗口（如 SMA365、std 全历史），
    增量重算时直接整体重写比逐日 patch 更安全、更简单。
    """
    rows = [(d, indicator_id, v, s) for d, v, s in records]
    with get_conn(db_path) as conn:
        conn.execute("DELETE FROM derived_indicators WHERE indicator_id = ?", (indicator_id,))
        conn.executemany(
            "INSERT INTO derived_indicators(date, indicator_id, value, signal_status) "
            "VALUES (?, ?, ?, ?)",
            rows,
        )
    return len(rows)


def get_indicator_series(indicator_id: str,
                         start_date: str | None = None,
                         end_date: str | None = None,
                         db_path: Path | None = None) -> list[dict[str, Any]]:
    """§6 单指标时序查询。"""
    sql = ("SELECT date, value, signal_status FROM derived_indicators "
           "WHERE indicator_id = ?")
    params: list[Any] = [indicator_id]
    if start_date:
        sql += " AND date >= ?"
        params.append(start_date)
    if end_date:
        sql += " AND date <= ?"
        params.append(end_date)
    sql += " ORDER BY date"
    with get_conn(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [{"date": r["date"], "value": r["value"], "signal_status": r["signal_status"]}
            for r in rows]


def get_latest_date(db_path: Path | None = None) -> str | None:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT MAX(date) AS d FROM derived_indicators").fetchone()
    return row["d"] if row and row["d"] else None


def get_latest_snapshot(db_path: Path | None = None) -> list[dict[str, Any]]:
    """
    最新一天所有指标的值与信号状态（§6 /api/summary）。

    Coin Metrics 各字段更新进度不一致（价格可能已到今天，而 MVRV 只到昨天），
    若统一取全局 MAX(date)，会出现整屏 NULL。
    因此这里对每个指标各自取「最新一个非空值」及其日期。
    """
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT i.indicator_id, i.name_cn, i.name_en, i.layer, i.unit,
                   i.chart_type, i.y_axis_label, i.formula, i.deps,
                   i.signal_buy, i.signal_sell,
                   i.caveat, i.history_note, i.extra_warn, i.display_order,
                   d.value, d.signal_status, d.date
            FROM indicators i
            LEFT JOIN derived_indicators d
                   ON d.indicator_id = i.indicator_id
                  AND d.date = (
                        SELECT MAX(d2.date) FROM derived_indicators d2
                         WHERE d2.indicator_id = i.indicator_id
                           AND d2.value IS NOT NULL
                  )
            WHERE i.is_active = 1
            ORDER BY i.display_order
            """
        ).fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------
# 元数据注册表
# --------------------------------------------------------------------------

def sync_indicators_meta(meta_list: Sequence[dict[str, Any]],
                         db_path: Path | None = None) -> int:
    """把 indicators.json 同步进 indicators 表（幂等 upsert）。"""
    if not meta_list:
        return 0
    payload = [
        (
            m["indicator_id"],
            m.get("name_cn", m["indicator_id"]),
            m.get("name_en"),
            m.get("formula"),
            json.dumps(m.get("deps", []), ensure_ascii=False),
            m.get("layer"),
            m.get("signal_buy"),
            m.get("signal_sell"),
            m.get("caveat"),
            m.get("history_note"),
            m.get("chart_type", "line"),
            m.get("y_axis_label"),
            m.get("unit"),
            m.get("display_order", 9999),
            1 if m.get("is_active", True) else 0,
            m.get("extra_warn"),
        )
        for m in meta_list
    ]
    with get_conn(db_path) as conn:
        conn.executemany(
            """
            INSERT INTO indicators(indicator_id, name_cn, name_en, formula, deps, layer,
                                   signal_buy, signal_sell, caveat, history_note, chart_type,
                                   y_axis_label, unit, display_order, is_active, extra_warn)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(indicator_id) DO UPDATE SET
                name_cn=excluded.name_cn, name_en=excluded.name_en, formula=excluded.formula,
                deps=excluded.deps, layer=excluded.layer, signal_buy=excluded.signal_buy,
                signal_sell=excluded.signal_sell, caveat=excluded.caveat,
                history_note=excluded.history_note, chart_type=excluded.chart_type,
                y_axis_label=excluded.y_axis_label, unit=excluded.unit,
                display_order=excluded.display_order, is_active=excluded.is_active,
                extra_warn=excluded.extra_warn
            """,
            payload,
        )
    return len(payload)


def list_indicators(db_path: Path | None = None) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM indicators WHERE is_active = 1 ORDER BY display_order"
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["deps"] = json.loads(d["deps"] or "[]")
        except (TypeError, json.JSONDecodeError):
            d["deps"] = []
        d["is_active"] = bool(d["is_active"])
        out.append(d)
    return out


def get_indicator_meta(indicator_id: str, db_path: Path | None = None) -> dict | None:
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM indicators WHERE indicator_id = ?", (indicator_id,)
        ).fetchone()
    if not row:
        return None
    d = dict(row)
    try:
        d["deps"] = json.loads(d["deps"] or "[]")
    except (TypeError, json.JSONDecodeError):
        d["deps"] = []
    d["is_active"] = bool(d["is_active"])
    return d


# --------------------------------------------------------------------------
# ETL 运行日志（§9 监控）
# --------------------------------------------------------------------------

def log_etl_start(mode: str, db_path: Path | None = None) -> int:
    with get_conn(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO etl_runs(started_at, mode, status) VALUES (?, ?, 'running')",
            (datetime.now().isoformat(timespec="seconds"), mode),
        )
        return cur.lastrowid


def log_etl_finish(run_id: int, *, status: str, rows_fetched: int = 0,
                   rows_written: int = 0, duration_sec: float = 0.0,
                   message: str | None = None,
                   db_path: Path | None = None) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            """
            UPDATE etl_runs
               SET finished_at = ?, status = ?, rows_fetched = ?, rows_written = ?,
                   duration_sec = ?, message = ?
             WHERE id = ?
            """,
            (datetime.now().isoformat(timespec="seconds"), status, rows_fetched,
             rows_written, round(duration_sec, 2), message, run_id),
        )


def get_recent_runs(limit: int = 14, db_path: Path | None = None) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM etl_runs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_last_run(db_path: Path | None = None) -> dict[str, Any] | None:
    """最近一次 ETL 运行（不论成败），用于页面上的「最后运行于」。

    不筛 status：页面上要显示的是「最近一次跑的时间」。状态单独由 status 字段
    带出去，前端据此标注成功/失败，避免把失败的那次说成「已更新」。
    """
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM etl_runs ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row) if row else None


# --------------------------------------------------------------------------
# CLI：python database.py init
# --------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    cmd = sys.argv[1] if len(sys.argv) > 1 else "init"
    if cmd == "init":
        init_db()
        print(f"[database] 表结构已就绪 -> {DB_PATH}")
    elif cmd == "info":
        init_db()
        with get_conn() as conn:
            for t in ("raw_metrics", "derived_indicators", "indicators", "etl_runs"):
                n = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                print(f"{t:22s} {n:>10,} 行")
        print(f"最新日期: {get_latest_date()}")
    else:
        raise SystemExit(f"未知命令: {cmd}（可用: init / info）")
