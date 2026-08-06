from __future__ import annotations

import json
import os
import re
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .data import DataStore, MarketDataService
from .reports import save_report
from .scheduler import SchedulerService
from .storage import JobStore
from .strategy import MACD_ZERO_SOURCE, ROTATION_SOURCE, SMA_CROSS_SOURCE
from .worker import start_job

APP_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = Path(os.environ.get("QTRADE_DATA_DIR", str(APP_ROOT / "data")))
DATABASE_PATH = DATA_ROOT / "platform.db"
USER_STRATEGIES = APP_ROOT / "strategies" / "user"
USER_STRATEGIES.mkdir(parents=True, exist_ok=True)

@asynccontextmanager
async def lifespan(application: FastAPI):
    application.state.scheduler = SchedulerService(store, _submit)
    application.state.scheduler.start()
    yield
    application.state.scheduler.stop()


app = FastAPI(title="Axiom Quant", version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=APP_ROOT / "static"), name="static")
store = JobStore(DATABASE_PATH)
data_store = DataStore(DATA_ROOT)
data_service = MarketDataService(data_store)


class FetchRequest(BaseModel):
    symbols: list[str] = Field(min_length=1)
    start: str
    end: str
    interval: str = "1d"
    source: str = "akshare"
    allow_demo_fallback: bool = True
    kinds: dict[str, str] = Field(default_factory=dict)


class StrategyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=240)
    execution_mode: str = Field(default="portfolio", pattern="^(per_symbol|portfolio)$")
    code: str = Field(min_length=1)


class BacktestRequest(BaseModel):
    strategy_name: str = Field(min_length=1, max_length=60)
    universe_mode: str = Field(default="selected", pattern="^(selected|all|fixed)$")
    selected_symbols: list[str] = Field(default_factory=list)
    sample_size: int = Field(default=50, ge=1, le=10_000)
    data_source_filter: str | None = Field(default=None, pattern="^(tushare|akshare|baostock|synthetic-demo)$")
    start: str
    end: str
    interval: str = "1d"
    initial_capital: float = 100_000
    commission_rate: float = 0.0003
    min_commission: float = 5
    stamp_duty_rate: float = 0.001
    slippage_rate: float = 0.0005
    lot_size: int = 100
    t_plus_one: bool = True
    benchmark_symbol: str | None = "000300"


class ScheduleRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    interval_minutes: int = Field(default=1440, ge=1)
    payload: BacktestRequest


EXAMPLES = {
    "双均线择时": {
        "name": "双均线择时",
        "description": "5 日与 20 日均线交叉的逐股择时示例",
        "execution_mode": "per_symbol",
        "code": SMA_CROSS_SOURCE,
    },
    "多标的动量轮动": {
        "name": "多标的动量轮动",
        "description": "在整个股票池内按 20 日动量选出前两名并轮动持仓",
        "execution_mode": "portfolio",
        "code": ROTATION_SOURCE,
    },
    "MACD 零轴 6/13/5": {
        "name": "MACD 零轴 6/13/5",
        "description": "MACD 柱值大于 0 买入，小于 0 卖出；短 6、长 13、信号 5",
        "execution_mode": "per_symbol",
        "code": MACD_ZERO_SOURCE,
    },
}


def _safe_name(name: str) -> str:
    value = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", name, flags=re.UNICODE).strip("_")
    if not value:
        raise HTTPException(status_code=400, detail="策略名称无效")
    return value


def _strategy_source(name: str | None, source: str | None) -> str:
    if source:
        return source
    if not name:
        raise HTTPException(status_code=400, detail="需要 strategy_name 或 strategy_code")
    if name in EXAMPLES:
        return EXAMPLES[name]["code"]
    path = USER_STRATEGIES / f"{_safe_name(name)}.py"
    if not path.exists():
        raise HTTPException(status_code=404, detail="策略不存在")
    return path.read_text(encoding="utf-8")


def _strategy_definition(name: str) -> dict[str, Any]:
    if name in EXAMPLES:
        return EXAMPLES[name]
    path = USER_STRATEGIES / f"{_safe_name(name)}.py"
    if not path.exists():
        raise HTTPException(status_code=404, detail="策略不存在")
    metadata_path = path.with_suffix(".json")
    metadata: dict[str, Any] = {}
    if metadata_path.exists():
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            metadata = {}
    return {
        "name": metadata.get("name", name),
        "description": metadata.get("description", "用户 Python 策略"),
        "execution_mode": metadata.get("execution_mode", "portfolio"),
        "code": path.read_text(encoding="utf-8"),
    }


def _public_job(job: dict[str, Any] | None) -> dict[str, Any] | None:
    if job is None:
        return None
    output = dict(job)
    payload = dict(output.get("payload") or {})
    payload.pop("strategy_code", None)
    output["payload"] = payload
    return output


def _public_schedule(row: dict[str, Any]) -> dict[str, Any]:
    output = dict(row)
    raw_payload = output.get("payload") or {}
    payload = json.loads(raw_payload) if isinstance(raw_payload, str) else dict(raw_payload)
    payload.pop("strategy_code", None)
    output["payload"] = payload
    return output


def _submit(payload: dict[str, Any]) -> str:
    job_id = store.create_job(payload)
    start_job(job_id, payload, str(DATA_ROOT), str(DATABASE_PATH))
    return job_id


@app.get("/")
def index() -> FileResponse:
    return FileResponse(APP_ROOT / "static" / "index.html")


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "app": "Axiom Quant", "data_root": str(DATA_ROOT), "demo_data_available": True}


@app.get("/api/config")
def config() -> dict[str, Any]:
    return {
        "initial_capital": 100_000,
        "default_source": "tushare" if data_service.providers["tushare"].configured() else "akshare",
        "sources": ["tushare", "akshare", "baostock", "synthetic"],
        "tushare_configured": data_service.providers["tushare"].configured(),
        "intervals": ["1d", "1m", "5m", "15m"],
        "instruments": ["stock", "etf", "index"],
    }


@app.get("/api/data/cache")
def data_cache() -> list[dict[str, Any]]:
    return data_store.inventory()


@app.get("/api/data/universe")
def data_universe(interval: str = "1d") -> list[dict[str, Any]]:
    return data_store.resolve_universe("all", interval)


@app.post("/api/data/fetch")
def fetch_data(request: FetchRequest) -> dict[str, Any]:
    try:
        fetch_payload = request.model_dump()
        fetch_payload["allow_fallback"] = fetch_payload.pop("allow_demo_fallback")
        results = data_service.fetch_many(**fetch_payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"results": [result.__dict__ for result in results], "cache": data_store.inventory()}


@app.get("/api/data/{symbol}/{interval}")
def data_detail(symbol: str, interval: str, limit: int = Query(default=1200, ge=50, le=10_000)) -> dict[str, Any]:
    try:
        return data_store.detail(symbol, interval, limit=limit)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/data/{symbol}/{interval}/download")
def download_data(symbol: str, interval: str, file_format: str = Query(default="csv", alias="format", pattern="^(csv|json)$")) -> Response:
    try:
        if file_format == "csv":
            path = data_store.export_path(symbol, interval)
            return FileResponse(path, media_type="text/csv; charset=utf-8", filename=f"Axiom_{symbol}_{interval}.csv")
        payload = data_store.detail(symbol, interval, limit=None)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    content = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    return Response(
        content=content,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="Axiom_{symbol}_{interval}.json"'},
    )


@app.get("/api/strategies")
def list_strategies() -> dict[str, Any]:
    user = []
    for path in sorted(USER_STRATEGIES.glob("*.py")):
        metadata_path = path.with_suffix(".json")
        metadata: dict[str, Any] = {}
        if metadata_path.exists():
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                metadata = {}
        user.append(
            {
                "name": metadata.get("name", path.stem),
                "description": metadata.get("description", "用户 Python 策略"),
                "execution_mode": metadata.get("execution_mode", "portfolio"),
                "type": "user",
                "editable": True,
                "code": path.read_text(encoding="utf-8"),
            }
        )
    examples = [{**item, "type": "example", "editable": False} for item in EXAMPLES.values()]
    return {"examples": examples, "user": user}


@app.post("/api/strategies")
def save_strategy(request: StrategyRequest) -> dict[str, Any]:
    try:
        compile(request.code, f"<strategy:{request.name}>", "exec")
    except SyntaxError as exc:
        raise HTTPException(status_code=400, detail=f"策略语法错误：第 {exc.lineno} 行 {exc.msg}") from exc
    path = USER_STRATEGIES / f"{_safe_name(request.name)}.py"
    path.write_text(request.code, encoding="utf-8")
    metadata = {"name": request.name, "description": request.description, "execution_mode": request.execution_mode}
    path.with_suffix(".json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return {**metadata, "type": "user", "editable": True, "code": request.code, "path": str(path), "saved": True}


@app.post("/api/strategies/import")
async def import_strategy(file: UploadFile = File(...)) -> dict[str, Any]:
    filename = file.filename or "strategy.py"
    if not filename.lower().endswith(".py"):
        raise HTTPException(status_code=400, detail="只支持 .py 策略文件")
    try:
        code = (await file.read()).decode("utf-8")
        compile(code, f"<strategy:{filename}>", "exec")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="策略文件必须是 UTF-8 编码") from exc
    except SyntaxError as exc:
        raise HTTPException(status_code=400, detail=f"策略语法错误：第 {exc.lineno} 行 {exc.msg}") from exc
    name = _safe_name(Path(filename).stem)
    path = USER_STRATEGIES / f"{name}.py"
    path.write_text(code, encoding="utf-8")
    metadata = {"name": name, "description": "从 Python 文件导入的策略", "execution_mode": "portfolio"}
    path.with_suffix(".json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"name": name, "path": str(path), "code": code, "saved": True}


@app.delete("/api/strategies/{name:path}")
def delete_strategy(name: str) -> dict[str, Any]:
    if name in EXAMPLES:
        raise HTTPException(status_code=400, detail="内置策略不可删除")
    path = USER_STRATEGIES / f"{_safe_name(name)}.py"
    if not path.exists():
        raise HTTPException(status_code=404, detail="用户策略不存在")
    path.unlink()
    metadata_path = path.with_suffix(".json")
    if metadata_path.exists():
        metadata_path.unlink()
    return {"name": name, "deleted": True}


@app.post("/api/backtests")
def create_backtest(request: BacktestRequest) -> dict[str, Any]:
    payload = request.model_dump()
    definition = _strategy_definition(payload["strategy_name"])
    payload["strategy_code"] = definition["code"]
    payload["execution_mode"] = definition["execution_mode"]
    payload["worker_timeout_seconds"] = 3600 if payload["universe_mode"] == "all" else 600
    payload["worker_memory_mb"] = 4096 if payload["universe_mode"] == "all" else 1024
    payload["config"] = {key: payload.pop(key) for key in ("initial_capital", "commission_rate", "min_commission", "stamp_duty_rate", "slippage_rate", "lot_size", "t_plus_one", "benchmark_symbol")}
    job_id = _submit(payload)
    return {"job_id": job_id, "status": "queued"}


@app.get("/api/backtests")
def list_backtests() -> list[dict[str, Any]]:
    return [_public_job(job) for job in store.list_jobs()]


@app.get("/api/backtests/{job_id}")
def get_backtest(job_id: str) -> dict[str, Any]:
    job = _public_job(store.get_job(job_id))
    if not job:
        raise HTTPException(status_code=404, detail="回测任务不存在")
    return job


@app.get("/api/backtests/{job_id}/report")
def get_report(job_id: str) -> dict[str, Any]:
    job = store.get_job(job_id)
    if not job or not job.get("result"):
        raise HTTPException(status_code=404, detail="报告尚未生成")
    path = Path(job["result"]["paths"]["json"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="报告文件不存在")
    return __import__("json").loads(path.read_text(encoding="utf-8"))


@app.get("/api/backtests/{job_id}/report.html")
def get_report_html(job_id: str) -> FileResponse:
    job = store.get_job(job_id)
    if not job or not job.get("result"):
        raise HTTPException(status_code=404, detail="报告尚未生成")
    path = Path(job["result"]["paths"]["html"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="报告文件不存在")
    return FileResponse(path)


@app.get("/api/schedules")
def list_schedules() -> list[dict[str, Any]]:
    return [_public_schedule(row) for row in store.list_schedules()]


@app.post("/api/schedules")
def create_schedule(request: ScheduleRequest) -> dict[str, Any]:
    payload = request.payload.model_dump()
    definition = _strategy_definition(payload["strategy_name"])
    payload["strategy_code"] = definition["code"]
    payload["execution_mode"] = definition["execution_mode"]
    payload["config"] = {key: payload.pop(key) for key in ("initial_capital", "commission_rate", "min_commission", "stamp_duty_rate", "slippage_rate", "lot_size", "t_plus_one", "benchmark_symbol")}
    schedule_id = store.create_schedule(request.name, request.interval_minutes, payload)
    return {"schedule_id": schedule_id, "schedules": [_public_schedule(row) for row in store.list_schedules()]}
