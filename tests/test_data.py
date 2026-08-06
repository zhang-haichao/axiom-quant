import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from app.data import DataStore, TushareProvider, normalize_ohlcv, tushare_code


def test_normalize_ohlcv_standardizes_columns_and_dates():
    raw = pd.DataFrame(
        {
            "日期": ["2024-01-02", "2024-01-03"],
            "开盘": [10, 11],
            "最高": [11, 12],
            "最低": [9, 10],
            "收盘": [10.5, 11.5],
            "成交量": [100, 200],
        }
    )
    normalized = normalize_ohlcv(raw, "600000")
    assert list(normalized.columns) == ["date", "open", "high", "low", "close", "volume", "symbol"]
    assert normalized["date"].iloc[0] == pd.Timestamp("2024-01-02")
    assert normalized["symbol"].unique().tolist() == ["600000"]


def test_data_store_exposes_readable_inventory_and_rich_detail(tmp_path):
    dates = pd.date_range("2024-01-02", periods=80, freq="B")
    close = np.linspace(10, 12, len(dates))
    frame = pd.DataFrame(
        {
            "date": dates,
            "open": close - 0.05,
            "high": close + 0.12,
            "low": close - 0.10,
            "close": close,
            "volume": np.linspace(1_000_000, 2_000_000, len(dates)),
        }
    )
    store = DataStore(tmp_path)
    store.save(frame, "600000", "1d", "akshare", kind="stock")

    inventory = store.inventory()
    assert inventory[0]["name"] == "浦发银行"
    assert inventory[0]["kind_label"] == "A 股股票"
    assert inventory[0]["period_return"] > 0
    assert inventory[0]["data_completeness"] == 1

    detail = store.detail("600000", "1d")
    assert detail["instrument"]["name"] == "浦发银行"
    assert detail["summary"]["max_drawdown"] == 0
    assert detail["records"][-1]["ma20"] is not None
    assert detail["records"][-1]["change_pct"] > 0


def test_data_store_resolves_only_downloaded_stocks_with_stable_range_modes(tmp_path):
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2024-01-02", periods=3, freq="B"),
            "open": [10, 11, 12],
            "high": [11, 12, 13],
            "low": [9, 10, 11],
            "close": [10, 11, 12],
            "volume": [1000, 1100, 1200],
        }
    )
    store = DataStore(tmp_path)
    store.save(frame, "600000", "1d", "tushare", kind="stock")
    store.save(frame, "000001", "1d", "tushare", kind="stock")
    store.save(frame, "300750", "1d", "tushare", kind="stock")
    store.save(frame, "510300", "1d", "tushare", kind="etf")

    assert [item["symbol"] for item in store.resolve_universe("all", "1d")] == ["000001", "300750", "600000"]
    assert [item["symbol"] for item in store.resolve_universe("fixed", "1d", limit=2)] == ["000001", "300750"]
    assert [item["symbol"] for item in store.resolve_universe("selected", "1d", selected_symbols=["600000", "510300", "missing"])] == ["600000"]


def test_tushare_code_adds_the_correct_exchange_suffix():
    assert tushare_code("600000", "stock") == "600000.SH"
    assert tushare_code("300750", "stock") == "300750.SZ"
    assert tushare_code("920001", "stock") == "920001.BJ"
    assert tushare_code("510300", "etf") == "510300.SH"
    assert tushare_code("000300", "index") == "000300.SH"
    assert tushare_code("399006", "index") == "399006.SZ"


def test_tushare_provider_fetches_daily_data_and_normalizes_volume(monkeypatch):
    calls = []

    class FakePro:
        def daily(self, **parameters):
            calls.append(parameters)
            return pd.DataFrame({"trade_date": ["20240807", "20240806"], "open": [10.2, 10.0], "high": [10.4, 10.3], "low": [10.1, 9.9], "close": [10.3, 10.2], "vol": [1234.5, 1000.0]})

    monkeypatch.setenv("TUSHARE_TOKEN", "test-token")
    monkeypatch.setitem(sys.modules, "tushare", SimpleNamespace(pro_api=lambda token: FakePro()))
    result = TushareProvider().fetch("600000", "2024-08-01", "2024-08-07", "1d", "stock")

    assert calls[0]["ts_code"] == "600000.SH"
    assert calls[0]["start_date"] == "20240801"
    assert result["date"].is_monotonic_increasing
    assert result["volume"].iloc[-1] == 123450


def test_tushare_provider_requires_server_side_token(monkeypatch):
    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="TUSHARE_TOKEN"):
        TushareProvider().fetch("600000", "2024-08-01", "2024-08-07", "1d", "stock")
