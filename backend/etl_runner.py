"""
etl_runner.py — 手动触发 ETL（页面上的「立即拉取最新数据」按钮）

设计要点：
  - 只给本机用：FastAPI 端点会校验请求来自 loopback，外网访问一律 403。
  - 同一时刻只允许一个 ETL 在跑，重复点击返回 409，不会并发写库。
  - 输出按 local_daily_update.bat 的格式追加进 logs/local_etl.log，
    这样每日检查（按最后一条 `===== start` 到 `===== done`）仍然识别得到。

用法（由 main.py 调用）：
    import etl_runner
    ok, payload = etl_runner.start("auto")
    state = etl_runner.get_state()
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_PATH = BASE_DIR / "logs" / "local_etl.log"
ASSETS = ("btc", "eth")

# 与 local_daily_update.bat 保持一致的输出格式
_START_FMT = "[%s] ===== start (python: %s) =====\n"
_ASSET_FMT = "[%s] --- %s --- \n"
_DONE_FMT = "[%s] ===== done ===== \n"
_ERR_FMT = "[%s] ===== end with error ===== \n"

_RE_SUMMARY = re.compile(r"拉取\s*(\d+)\s*行，写入原子\s*(\d+)\s*行")
_RE_DURATION = re.compile(r"用时\s*([\d.]+)s")

_lock = threading.Lock()
_state: dict[str, Any] = {
    "running": False,
    "mode": None,
    "started_at": None,
    "finished_at": None,
    "status": "idle",          # idle | running | success | failed
    "current_asset": None,
    "message": None,
    "assets": {},              # asset -> {status, rows_fetched, rows_written, duration_sec}
}


def _stamp() -> str:
    """与 .bat 里的 %DATE% %TIME% 类似的本地时间戳。"""
    now = datetime.now()
    return now.strftime("%Y/%m/%d %H:%M:%S") + f".{now.microsecond // 10000:02d}"


def get_state() -> dict[str, Any]:
    """当前任务状态（供前端轮询）。返回副本，避免调用方改到内部状态。"""
    with _lock:
        return {
            **_state,
            "assets": {k: dict(v) for k, v in _state["assets"].items()},
        }


def _append(text: str) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(text)


def _parse_summary(output: str) -> dict[str, Any]:
    """从 etl.py 输出里摘出「拉取/写入行数」和「用时」，方便前端直接展示。"""
    rows_fetched = rows_written = None
    duration = None
    m = _RE_SUMMARY.search(output)
    if m:
        rows_fetched, rows_written = int(m.group(1)), int(m.group(2))
    d = _RE_DURATION.search(output)
    if d:
        duration = float(d.group(1))
    return {"rows_fetched": rows_fetched, "rows_written": rows_written, "duration_sec": duration}


def _run(mode: str) -> None:
    """后台线程：依次跑 BTC / ETH，把输出写进 local_etl.log。"""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    failed_asset = None
    failed_reason = None

    _append(_START_FMT % (_stamp(), sys.executable))

    for asset in ASSETS:
        with _lock:
            _state["current_asset"] = asset
        _append(_ASSET_FMT % (_stamp(), asset))

        proc = subprocess.run(
            [sys.executable, str(BASE_DIR / "backend" / "etl.py"),
             "--asset", asset, "--mode", mode],
            cwd=str(BASE_DIR),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        output = (proc.stdout or "") + (proc.stderr or "")
        _append(output if output.endswith("\n") else output + "\n")

        summary = _parse_summary(output)
        ok = proc.returncode == 0
        with _lock:
            _state["assets"][asset] = {
                "status": "success" if ok else "failed",
                **summary,
            }

        if not ok:
            failed_asset = asset
            tail = [ln for ln in output.strip().splitlines() if ln.strip()]
            failed_reason = tail[-1] if tail else f"退出码 {proc.returncode}"
            _append("[%s] FAILED: %s ETL returned a non-zero exit code\n" % (_stamp(), asset))
            break

    _append((_ERR_FMT if failed_asset else _DONE_FMT) % _stamp())

    with _lock:
        _state["running"] = False
        _state["current_asset"] = None
        _state["finished_at"] = datetime.now().isoformat(timespec="seconds")
        if failed_asset:
            _state["status"] = "failed"
            _state["message"] = f"{failed_asset.upper()} 失败：{failed_reason}"
        else:
            _state["status"] = "success"
            _state["message"] = None


def start(mode: str = "auto") -> tuple[bool, dict[str, Any]]:
    """
    启动一次 ETL。返回 (是否成功启动, 给前端的状态体)。
    已有任务在跑时返回 (False, {...})，不重复启动。
    """
    mode = (mode or "auto").lower()
    if mode not in ("auto", "incr", "full"):
        return False, {"error": f"不支持的模式: {mode!r}（可选 auto / incr / full）"}

    with _lock:
        if _state["running"]:
            return False, {"error": "已有 ETL 正在运行", **_state}
        _state.update({
            "running": True,
            "mode": mode,
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "finished_at": None,
            "status": "running",
            "current_asset": None,
            "message": None,
            "assets": {},
        })

    threading.Thread(target=_run, args=(mode,), daemon=True).start()
    return True, get_state()
