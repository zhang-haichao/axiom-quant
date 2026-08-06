import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

import app.main as main_module
from app.data import DataStore
from app.main import app


def test_api_health_and_config():
    with TestClient(app) as client:
        assert client.get("/api/health").json()["status"] == "ok"
        config = client.get("/api/config").json()
        assert config["initial_capital"] == 100_000
        assert "1d" in config["intervals"]
        assert "tushare" in config["sources"]
        assert isinstance(config["tushare_configured"], bool)


def test_strategy_save_rejects_syntax_errors():
    with TestClient(app) as client:
        response = client.post("/api/strategies", json={"name": "bad", "code": "class Broken("})
        assert response.status_code == 400


def test_strategy_file_import():
    source = b"from app.strategy import Strategy\nclass Imported(Strategy):\n    def on_day(self, context, timestamp, current_bars):\n        return []\n"
    with TestClient(app) as client:
        response = client.post("/api/strategies/import", files={"file": ("imported.py", source, "text/x-python")})
        assert response.status_code == 200
        assert response.json()["name"] == "imported"


def test_strategy_catalog_metadata_and_user_crud(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "USER_STRATEGIES", tmp_path)
    source = """from app.strategy import Strategy
class UserMacd(Strategy):
    def on_day(self, context, timestamp, current_bars):
        return []
"""

    with TestClient(app) as client:
        catalog = client.get("/api/strategies").json()
        built_in = next(item for item in catalog["examples"] if item["name"] == "MACD 零轴 6/13/5")
        assert built_in["execution_mode"] == "per_symbol"
        assert built_in["editable"] is False

        saved = client.post(
            "/api/strategies",
            json={"name": "自定义 MACD", "description": "用户策略说明", "execution_mode": "portfolio", "code": source},
        )
        assert saved.status_code == 200
        listed = client.get("/api/strategies").json()["user"]
        assert listed[0]["name"] == "自定义 MACD"
        assert listed[0]["description"] == "用户策略说明"
        assert listed[0]["execution_mode"] == "portfolio"
        assert listed[0]["editable"] is True

        deleted = client.delete("/api/strategies/自定义 MACD")
        assert deleted.status_code == 200
        assert client.get("/api/strategies").json()["user"] == []
        assert client.delete("/api/strategies/MACD 零轴 6%2F13%2F5").status_code == 400


def test_backtest_api_accepts_strategy_and_cached_universe_without_symbol_codes(monkeypatch):
    submitted = {}

    def capture(payload):
        submitted.update(payload)
        return "batch-job"

    monkeypatch.setattr(main_module, "_submit", capture)
    with TestClient(app) as client:
        response = client.post(
            "/api/backtests",
            json={
                "strategy_name": "MACD 零轴 6/13/5",
                "universe_mode": "all",
                "start": "2024-08-06",
                "end": "2026-08-06",
                "interval": "1d",
            },
        )

    assert response.status_code == 200
    assert response.json() == {"job_id": "batch-job", "status": "queued"}
    assert submitted["strategy_name"] == "MACD 零轴 6/13/5"
    assert submitted["execution_mode"] == "per_symbol"
    assert submitted["universe_mode"] == "all"
    assert submitted["selected_symbols"] == []
    assert "symbols" not in submitted


def test_data_detail_and_download_endpoints(tmp_path, monkeypatch):
    dates = pd.date_range("2024-01-02", periods=60, freq="B")
    close = np.linspace(10, 11.5, len(dates))
    frame = pd.DataFrame({"date": dates, "open": close - 0.02, "high": close + 0.08, "low": close - 0.09, "close": close, "volume": 1_000_000})
    temporary_store = DataStore(tmp_path)
    temporary_store.save(frame, "600000", "1d", "akshare", kind="stock")
    monkeypatch.setattr(main_module, "data_store", temporary_store)

    with TestClient(app) as client:
        detail = client.get("/api/data/600000/1d")
        assert detail.status_code == 200
        assert detail.json()["instrument"]["name"] == "浦发银行"
        assert detail.json()["summary"]["rows"] == 60

        csv_download = client.get("/api/data/600000/1d/download?format=csv")
        assert csv_download.status_code == 200
        assert "text/csv" in csv_download.headers["content-type"]
        assert "Axiom_600000_1d.csv" in csv_download.headers["content-disposition"]

        json_download = client.get("/api/data/600000/1d/download?format=json")
        assert json_download.status_code == 200
        assert json_download.json()["dataset"]["symbol"] == "600000"
