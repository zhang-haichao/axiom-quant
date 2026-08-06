import json

import pandas as pd

from app.data import DataStore
from app.storage import JobStore
from app.strategy import MACD_ZERO_SOURCE
from app.worker import execute_job


def test_worker_runs_fixed_cached_universe_and_writes_named_batch_report(tmp_path):
    dates = pd.date_range("2024-01-02", periods=50, freq="B")
    for symbol, closes in {
        "600000": [10 + index * 0.05 for index in range(50)],
        "000001": [12 - index * 0.03 for index in range(50)],
        "300750": [20 + ((index % 10) - 5) * 0.1 for index in range(50)],
    }.items():
        frame = pd.DataFrame(
            {
                "date": dates,
                "open": closes,
                "high": [value + 0.1 for value in closes],
                "low": [value - 0.1 for value in closes],
                "close": closes,
                "volume": [1_000_000] * len(closes),
            }
        )
        DataStore(tmp_path).save(frame, symbol, "1d", "tushare", kind="stock")

    database_path = tmp_path / "platform.db"
    store = JobStore(database_path)
    payload = {
        "strategy_name": "MACD 零轴 6/13/5",
        "strategy_code": MACD_ZERO_SOURCE,
        "execution_mode": "per_symbol",
        "universe_mode": "fixed",
        "selected_symbols": [],
        "sample_size": 2,
        "start": "2024-01-02",
        "end": "2024-03-31",
        "interval": "1d",
        "config": {"initial_capital": 100_000, "benchmark_symbol": None},
    }
    job_id = store.create_job(payload)

    execute_job(job_id, payload, str(tmp_path), str(database_path))

    job = store.get_job(job_id)
    assert job["status"] == "completed"
    report = json.loads((tmp_path / "reports" / f"{job_id}.json").read_text(encoding="utf-8"))
    assert report["metrics"]["sample_count"] == 2
    assert report["universe"]["mode"] == "fixed"
    assert [item["symbol"] for item in report["symbol_results"]] == ["000001", "300750"]
    assert [item["name"] for item in report["symbol_results"]] == ["平安银行", "宁德时代"]
    html = (tmp_path / "reports" / f"{job_id}.html").read_text(encoding="utf-8")
    assert "逐股结果" in html
    assert "平安银行" in html
