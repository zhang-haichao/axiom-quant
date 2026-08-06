from __future__ import annotations

import logging
import threading
import time
import traceback
from pathlib import Path
from typing import Any

import multiprocessing as mp

from .backtest import BacktestConfig, run_backtest
from .data import DataStore, MarketDataService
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
        service = MarketDataService(data_store)
        symbols = [str(symbol).strip() for symbol in payload["symbols"] if str(symbol).strip()]
        interval = payload.get("interval", "1d")
        start, end = payload["start"], payload["end"]
        kinds = payload.get("kinds") or {}
        data_sources: dict[str, str] = {}
        for symbol in symbols:
            try:
                cached = data_store.load(symbol, interval, start, end)
                metadata = data_store.metadata(symbol, interval) or {}
                if cached.empty or (payload.get("source") != "synthetic" and metadata.get("source") == "synthetic-demo"):
                    raise FileNotFoundError
            except FileNotFoundError:
                service.fetch_many(symbols=[symbol], start=start, end=end, interval=interval, source=payload.get("source", "akshare"), allow_fallback=payload.get("allow_demo_fallback", True), kinds=kinds)
            data_sources[symbol] = (data_store.metadata(symbol, interval) or {}).get("source", "unknown")
            _audit(data_root, job_id, f"data {symbol} source={data_sources[symbol]}")
        frames = {symbol: data_store.load(symbol, interval, start, end) for symbol in symbols}
        strategy = StrategyLoader.from_source(payload["strategy_code"])
        config = BacktestConfig(**(payload.get("config") or {}))
        result = run_backtest(frames, strategy, config).to_dict()
        result["data_sources"] = data_sources
        paths = save_report(job_id, result, Path(data_root) / "reports")
        summary = {"metrics": result["metrics"], "paths": paths, "audit_log": audit_path, "strategy": getattr(strategy, "name", strategy.__class__.__name__)}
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
