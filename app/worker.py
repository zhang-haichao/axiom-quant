from __future__ import annotations

import logging
import threading
import time
import traceback
from pathlib import Path
from typing import Any

import multiprocessing as mp

from .backtest import BacktestConfig, run_batch_backtest
from .data import DataStore
from .reports import save_report
from .storage import JobStore
from .strategy import StrategyLoader

logger = logging.getLogger(__name__)


def _audit(data_root: str, job_id: str, message: str) -> str:
    path = Path(data_root) / "logs" / f"{job_id}.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    from datetime import datetime

    with path.open("a", encoding="utf-8") as stream:
        stream.write(f"{datetime.now().isoformat(timespec='seconds')} {message}\n")
    return str(path)


def execute_job(job_id: str, payload: dict[str, Any], data_root: str, database_path: str) -> None:
    store = JobStore(database_path)
    audit_path = _audit(data_root, job_id, "queued -> running")
    try:
        store.update_job(job_id, "running")
        data_store = DataStore(data_root)
        interval = payload.get("interval", "1d")
        start, end = payload["start"], payload["end"]
        mode = payload.get("universe_mode", "selected")
        selected_symbols = payload.get("selected_symbols") or payload.get("symbols") or []
        universe = data_store.resolve_universe(mode, interval, selected_symbols=selected_symbols, limit=payload.get("sample_size"))
        if payload.get("data_source_filter"):
            universe = [item for item in universe if item.get("source") == payload["data_source_filter"]]
        if not universe:
            raise ValueError("所选范围没有数据中心已下载的日线股票")
        symbols = [item["symbol"] for item in universe]
        data_sources = {item["symbol"]: item["source"] for item in universe}
        instruments = {item["symbol"]: item for item in universe}
        for symbol in symbols:
            _audit(data_root, job_id, f"data {symbol} source={data_sources[symbol]}")
        frames = {symbol: data_store.load(symbol, interval, start, end) for symbol in symbols}
        config = BacktestConfig(**(payload.get("config") or {}))
        strategy_factory = lambda: StrategyLoader.from_source(payload["strategy_code"])
        result = run_batch_backtest(frames, strategy_factory, config, payload.get("execution_mode", "portfolio"))
        result["universe"].update({"mode": mode, "sample_size": payload.get("sample_size"), "symbols": symbols})
        result["data_sources"] = data_sources
        result["strategy"] = {
            "name": payload.get("strategy_name", "未命名策略"),
            "execution_mode": payload.get("execution_mode", "portfolio"),
        }
        for item in result.get("symbol_results", []):
            instrument = instruments.get(item["symbol"], {})
            item.update({"name": instrument.get("name", item["symbol"]), "source": instrument.get("source", "unknown")})
        paths = save_report(job_id, result, Path(data_root) / "reports")
        summary = {"metrics": result["metrics"], "paths": paths, "audit_log": audit_path, "strategy": payload.get("strategy_name", "未命名策略"), "universe": result["universe"]}
        store.update_job(job_id, "completed", summary)
        _audit(data_root, job_id, "completed")
    except Exception as exc:  # Worker errors must be visible in the UI and logs.
        logger.exception("backtest job failed: %s", job_id)
        _audit(data_root, job_id, f"failed: {exc}")
        store.update_job(job_id, "failed", error=f"{exc}\n{traceback.format_exc()}")


def start_job(job_id: str, payload: dict[str, Any], data_root: str, database_path: str) -> mp.Process:
    context = mp.get_context("spawn")
    process = context.Process(target=execute_job, args=(job_id, payload, data_root, database_path), name=f"axiom-backtest-{job_id}")
    process.daemon = True
    process.start()
    threading.Thread(target=_monitor_process, args=(process, job_id, payload, data_root, database_path), name=f"axiom-watch-{job_id}", daemon=True).start()
    return process


def _monitor_process(process: mp.Process, job_id: str, payload: dict[str, Any], data_root: str, database_path: str) -> None:
    timeout_seconds = int(payload.get("worker_timeout_seconds", 300))
    memory_limit_mb = int(payload.get("worker_memory_mb", 1024))
    started = time.monotonic()
    while process.is_alive():
        if time.monotonic() - started > timeout_seconds:
            process.terminate()
            process.join(timeout=2)
            _audit(data_root, job_id, f"failed: Worker 超时（>{timeout_seconds}s）")
            JobStore(database_path).update_job(job_id, "failed", error=f"Worker 超时（>{timeout_seconds}s）")
            return
        try:
            import psutil

            rss_mb = psutil.Process(process.pid).memory_info().rss / 1024 / 1024
            if rss_mb > memory_limit_mb:
                process.terminate()
                process.join(timeout=2)
                _audit(data_root, job_id, f"failed: Worker 超过内存限制（>{memory_limit_mb}MB）")
                JobStore(database_path).update_job(job_id, "failed", error=f"Worker 超过内存限制（>{memory_limit_mb}MB）")
                return
        except (ImportError, psutil.NoSuchProcess if "psutil" in locals() else ProcessLookupError):
            pass
        time.sleep(0.5)
