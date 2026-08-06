from __future__ import annotations

import json
import math
import os
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


ALIASES = {
    "date": ["date", "日期", "time", "时间", "datetime", "时间戳"],
    "open": ["open", "开盘", "开盘价"],
    "high": ["high", "最高", "最高价"],
    "low": ["low", "最低", "最低价"],
    "close": ["close", "收盘", "收盘价"],
    "volume": ["volume", "成交量", "vol", "成交额"],
}

INSTRUMENT_KIND_LABELS = {"stock": "A 股股票", "etf": "ETF 基金", "index": "市场指数"}

# 常用研究标的用于离线环境下的可读名称；联网下载时会用 AKShare 继续补全。
KNOWN_INSTRUMENTS: dict[str, dict[str, Any]] = {
    "600000": {"name": "浦发银行", "kind": "stock", "industry": "银行"},
    "600519": {"name": "贵州茅台", "kind": "stock", "industry": "白酒"},
    "601318": {"name": "中国平安", "kind": "stock", "industry": "保险"},
    "601398": {"name": "工商银行", "kind": "stock", "industry": "银行"},
    "000001": {"name": "平安银行", "kind": "stock", "industry": "银行"},
    "000002": {"name": "万科 A", "kind": "stock", "industry": "房地产"},
    "000333": {"name": "美的集团", "kind": "stock", "industry": "家用电器"},
    "000858": {"name": "五粮液", "kind": "stock", "industry": "白酒"},
    "002594": {"name": "比亚迪", "kind": "stock", "industry": "汽车"},
    "300059": {"name": "东方财富", "kind": "stock", "industry": "证券"},
    "300750": {"name": "宁德时代", "kind": "stock", "industry": "电池"},
    "510050": {"name": "上证 50 ETF", "kind": "etf"},
    "510300": {"name": "沪深 300 ETF", "kind": "etf"},
    "510500": {"name": "中证 500 ETF", "kind": "etf"},
    "159915": {"name": "创业板 ETF", "kind": "etf"},
    "588000": {"name": "科创 50 ETF", "kind": "etf"},
    "000300": {"name": "沪深 300", "kind": "index"},
    "000905": {"name": "中证 500", "kind": "index"},
    "000852": {"name": "中证 1000", "kind": "index"},
    "399001": {"name": "深证成指", "kind": "index"},
    "399006": {"name": "创业板指", "kind": "index"},
}


def infer_instrument_kind(symbol: str) -> str:
    value = str(symbol)
    known = KNOWN_INSTRUMENTS.get(value)
    if known:
        return str(known["kind"])
    if value in {"000300", "000905", "000852", "399001", "399006", "399905"}:
        return "index"
    if value.startswith(("51", "56", "58", "15", "16")):
        return "etf"
    return "stock"


def _finite_number(value: Any, digits: int | None = None) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return round(number, digits) if digits is not None else number


def _exchange_name(symbol: str, kind: str) -> str:
    if kind == "index":
        return "深证指数" if str(symbol).startswith("399") else "中证指数"
    return "上海证券交易所" if str(symbol).startswith(("5", "6", "9")) else "深圳证券交易所"


def _board_name(symbol: str, kind: str) -> str:
    value = str(symbol)
    if kind == "etf":
        return "场内基金"
    if kind == "index":
        return "宽基/市场指数"
    if value.startswith("688"):
        return "科创板"
    if value.startswith("30"):
        return "创业板"
    if value.startswith(("4", "8", "9")):
        return "北交所"
    return "沪深主板"


class InstrumentCatalog:
    """提供代码到可读名称/类型的本地目录，并在可用时用 AKShare 补全。"""

    def __init__(self, root: str | Path) -> None:
        self.path = Path(root) / "instruments.json"
        self.entries: dict[str, dict[str, Any]] = {key: dict(value) for key, value in KNOWN_INSTRUMENTS.items()}
        if self.path.exists():
            try:
                cached = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(cached, dict):
                    for symbol, item in cached.items():
                        if isinstance(item, dict):
                            self.entries[str(symbol)] = {**self.entries.get(str(symbol), {}), **item}
            except (json.JSONDecodeError, OSError):
                pass

    def resolve(self, symbol: str, kind: str | None = None, refresh: bool = False) -> dict[str, Any]:
        value = str(symbol).strip()
        actual_kind = kind or infer_instrument_kind(value)
        entry = {
            "symbol": value,
            "name": f"待识别{INSTRUMENT_KIND_LABELS.get(actual_kind, '标的')}",
            "kind": actual_kind,
            "kind_label": INSTRUMENT_KIND_LABELS.get(actual_kind, "研究标的"),
            "exchange": _exchange_name(value, actual_kind),
            "board": _board_name(value, actual_kind),
        }
        entry.update(self.entries.get(value, {}))
        entry["symbol"] = value
        entry["kind"] = actual_kind
        entry["kind_label"] = INSTRUMENT_KIND_LABELS.get(actual_kind, "研究标的")
        entry.setdefault("exchange", _exchange_name(value, actual_kind))
        entry.setdefault("board", _board_name(value, actual_kind))
        if refresh and not entry.get("profile_updated_at"):
            enriched = self._fetch_remote_profile(value, actual_kind)
            if enriched:
                entry.update(enriched)
                entry["profile_updated_at"] = datetime.now().isoformat(timespec="seconds")
                self.entries[value] = {key: item for key, item in entry.items() if key != "symbol"}
                self._save()
        return entry

    def _fetch_remote_profile(self, symbol: str, kind: str) -> dict[str, Any]:
        try:
            import akshare as ak
        except ImportError:
            return {}
        try:
            if kind == "stock":
                raw = ak.stock_individual_info_em(symbol=symbol)
                columns = {str(column).strip().lower(): column for column in raw.columns}
                item_column = columns.get("item") or columns.get("项目")
                value_column = columns.get("value") or columns.get("值")
                if item_column is None or value_column is None:
                    return {}
                values = {str(row[item_column]).strip(): row[value_column] for _, row in raw.iterrows()}
                profile: dict[str, Any] = {}
                mappings = {
                    "股票简称": "name",
                    "行业": "industry",
                    "上市时间": "listing_date",
                    "总市值": "market_cap",
                    "流通市值": "float_market_cap",
                    "总股本": "shares_outstanding",
                    "流通股": "float_shares",
                }
                for source_key, target_key in mappings.items():
                    if source_key in values and pd.notna(values[source_key]):
                        profile[target_key] = values[source_key].item() if hasattr(values[source_key], "item") else values[source_key]
                listing = str(profile.get("listing_date", "")).split(".")[0]
                if len(listing) == 8 and listing.isdigit():
                    profile["listing_date"] = f"{listing[:4]}-{listing[4:6]}-{listing[6:]}"
                return profile
            method = ak.fund_etf_spot_em if kind == "etf" else ak.stock_zh_index_spot_em
            raw = method()
            code_column = next((column for column in raw.columns if str(column) in {"代码", "基金代码", "指数代码", "code"}), None)
            name_column = next((column for column in raw.columns if str(column) in {"名称", "基金简称", "指数名称", "name"}), None)
            if code_column is None or name_column is None:
                return {}
            matches = raw[raw[code_column].astype(str).str.zfill(6) == symbol.zfill(6)]
            return {"name": str(matches.iloc[0][name_column])} if not matches.empty else {}
        except Exception:
            return {}

    def _save(self) -> None:
        try:
            self.path.write_text(json.dumps(self.entries, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        except OSError:
            pass

    def update_stock_basics(self, frame: pd.DataFrame) -> int:
        updated = 0
        for _, row in frame.iterrows():
            symbol = str(row.get("symbol") or str(row.get("ts_code", "")).split(".")[0]).zfill(6)
            if not symbol.isdigit():
                continue
            listing = str(row.get("list_date") or "")
            if len(listing) == 8 and listing.isdigit():
                listing = f"{listing[:4]}-{listing[4:6]}-{listing[6:]}"
            ts_code = str(row.get("ts_code") or "")
            current = self.entries.get(symbol, {})
            self.entries[symbol] = {
                **current,
                "name": str(row.get("name") or current.get("name") or f"待识别A 股股票"),
                "kind": "stock",
                "area": str(row.get("area") or ""),
                "industry": str(row.get("industry") or ""),
                "market": str(row.get("market") or ""),
                "listing_date": listing or current.get("listing_date"),
                "exchange": {"SH": "上海证券交易所", "SZ": "深圳证券交易所", "BJ": "北京证券交易所"}.get(ts_code.split(".")[-1], _exchange_name(symbol, "stock")),
                "profile_updated_at": datetime.now().isoformat(timespec="seconds"),
            }
            updated += 1
        if updated:
            self._save()
        return updated


def normalize_ohlcv(frame: pd.DataFrame, symbol: str) -> pd.DataFrame:
    if frame is None or frame.empty:
        raise ValueError(f"{symbol} 没有返回行情数据")
    data = frame.copy()
    lookup = {str(column).strip().lower(): column for column in data.columns}
    rename: dict[str, str] = {}
    for target, aliases in ALIASES.items():
        for alias in aliases:
            if alias.lower() in lookup:
                rename[lookup[alias.lower()]] = target
                break
    data = data.rename(columns=rename)
    missing = [column for column in ("date", "open", "high", "low", "close", "volume") if column not in data]
    if missing:
        raise ValueError(f"{symbol} 缺少字段: {', '.join(missing)}")
    data["date"] = pd.to_datetime(data["date"], errors="coerce")
    for column in ("open", "high", "low", "close", "volume"):
        data[column] = pd.to_numeric(data[column], errors="coerce")
    data = data.dropna(subset=["date", "open", "high", "low", "close"]).copy()
    data["symbol"] = str(symbol)
    return data[["date", "open", "high", "low", "close", "volume", "symbol"]].sort_values("date").drop_duplicates("date").reset_index(drop=True)


class DataStore:
    def __init__(self, root: str | Path = "data") -> None:
        self.root = Path(root)
        self.cache = self.root / "cache"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.catalog = InstrumentCatalog(self.root)

    def _path(self, symbol: str, interval: str) -> Path:
        symbol_value = str(symbol).strip()
        interval_value = str(interval).strip()
        safe_symbol = "".join(character for character in symbol_value if character.isalnum() or character in "-_")
        safe_interval = "".join(character for character in interval_value if character.isalnum() or character in "-_")
        if not safe_symbol or safe_symbol != symbol_value or not safe_interval or safe_interval != interval_value:
            raise ValueError("标的代码或数据频率无效")
        return self.cache / f"{safe_symbol}_{safe_interval}.csv"

    def save(
        self,
        frame: pd.DataFrame,
        symbol: str,
        interval: str,
        source: str,
        kind: str | None = None,
        instrument: dict[str, Any] | None = None,
    ) -> Path:
        data = normalize_ohlcv(frame, symbol)
        path = self._path(symbol, interval)
        data.to_csv(path, index=False)
        identity = instrument or self.catalog.resolve(symbol, kind)
        summary = self._summarize(data, interval)
        metadata = {
            "symbol": str(symbol),
            "name": identity["name"],
            "kind": identity["kind"],
            "interval": interval,
            "source": source,
            "rows": len(data),
            "start_date": summary["start_date"],
            "end_date": summary["end_date"],
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "instrument": identity,
            "summary_version": 1,
            **summary,
        }
        path.with_suffix(".json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def load(self, symbol: str, interval: str, start: str | None = None, end: str | None = None) -> pd.DataFrame:
        path = self._path(symbol, interval)
        if not path.exists():
            raise FileNotFoundError(f"未找到 {symbol} {interval} 缓存")
        data = pd.read_csv(path, parse_dates=["date"])
        if start:
            data = data[data["date"] >= pd.Timestamp(start)]
        if end:
            data = data[data["date"] <= pd.Timestamp(end)]
        return data.reset_index(drop=True)

    def inventory(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for metadata_path in sorted(self.cache.glob("*.json")):
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                symbol = str(metadata["symbol"])
                interval = str(metadata["interval"])
                kind = str(metadata.get("kind") or infer_instrument_kind(symbol))
                instrument = self.catalog.resolve(symbol, kind)
                instrument.update(metadata.get("instrument") or {})
                if metadata.get("summary_version") == 1:
                    summary = {key: metadata.get(key) for key in (
                        "rows", "start_date", "end_date", "trading_days", "latest_open", "latest_high", "latest_low", "latest_close", "latest_volume", "daily_change", "period_return", "annual_return", "annualized_volatility", "max_drawdown", "period_high", "period_low", "average_volume", "average_amplitude", "data_completeness"
                    )}
                else:
                    summary = self._summarize(self.load(symbol, interval), interval)
                rows.append(
                    {
                        **metadata,
                        **summary,
                        "name": instrument["name"],
                        "kind": instrument["kind"],
                        "kind_label": instrument["kind_label"],
                        "instrument": instrument,
                    }
                )
            except (json.JSONDecodeError, OSError, KeyError, ValueError):
                continue
        return sorted(rows, key=lambda item: str(item.get("updated_at", "")), reverse=True)

    def resolve_universe(
        self,
        mode: str,
        interval: str = "1d",
        selected_symbols: list[str] | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Resolve a stable stock universe from datasets already present in the data center."""
        if mode not in {"selected", "all", "fixed"}:
            raise ValueError("universe_mode 必须是 selected、all 或 fixed")
        rows: list[dict[str, Any]] = []
        for metadata_path in self.cache.glob("*.json"):
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                symbol = str(metadata["symbol"])
                row_interval = str(metadata["interval"])
                kind = str(metadata.get("kind") or infer_instrument_kind(symbol))
                if row_interval != interval or kind != "stock":
                    continue
                instrument = self.catalog.resolve(symbol, kind)
                instrument.update(metadata.get("instrument") or {})
                rows.append(
                    {
                        "symbol": symbol,
                        "name": instrument["name"],
                        "kind": "stock",
                        "interval": row_interval,
                        "source": metadata.get("source", "unknown"),
                        "rows": int(metadata.get("rows", 0)),
                        "start_date": metadata.get("start_date"),
                        "end_date": metadata.get("end_date"),
                    }
                )
            except (json.JSONDecodeError, OSError, KeyError, ValueError):
                continue
        by_symbol = {row["symbol"]: row for row in sorted(rows, key=lambda item: item["symbol"])}
        if mode == "selected":
            ordered = []
            for symbol in selected_symbols or []:
                value = str(symbol).strip()
                if value in by_symbol and value not in {item["symbol"] for item in ordered}:
                    ordered.append(by_symbol[value])
            return ordered
        ordered = list(by_symbol.values())
        if mode == "fixed":
            if limit is None or limit <= 0:
                raise ValueError("固定数量股票池需要正整数 sample_size")
            return ordered[:limit]
        return ordered

    def metadata(self, symbol: str, interval: str) -> dict[str, Any] | None:
        path = self._path(symbol, interval).with_suffix(".json")
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None

    def detail(self, symbol: str, interval: str, limit: int | None = 1200) -> dict[str, Any]:
        frame = self.load(symbol, interval)
        metadata = self.metadata(symbol, interval) or {
            "symbol": str(symbol),
            "interval": interval,
            "source": "unknown",
            "rows": len(frame),
        }
        kind = str(metadata.get("kind") or infer_instrument_kind(symbol))
        instrument = self.catalog.resolve(symbol, kind)
        instrument.update(metadata.get("instrument") or {})
        metadata["name"] = instrument["name"]
        metadata["kind"] = instrument["kind"]
        metadata["kind_label"] = instrument["kind_label"]
        return {
            "instrument": instrument,
            "dataset": metadata,
            "summary": self._summarize(frame, interval),
            "records": self._records(frame, limit),
            "fields": [
                {"key": "date", "label": "交易时间"},
                {"key": "open", "label": "开盘价"},
                {"key": "high", "label": "最高价"},
                {"key": "low", "label": "最低价"},
                {"key": "close", "label": "收盘价"},
                {"key": "change_pct", "label": "涨跌幅"},
                {"key": "amplitude_pct", "label": "振幅"},
                {"key": "volume", "label": "成交量"},
            ],
        }

    def export_path(self, symbol: str, interval: str) -> Path:
        path = self._path(symbol, interval)
        if not path.exists():
            raise FileNotFoundError(f"未找到 {symbol} {interval} 缓存")
        return path

    @staticmethod
    def _periods_per_year(interval: str) -> int:
        if interval == "1d":
            return 252
        if interval.endswith("m") and interval[:-1].isdigit():
            return max(1, int(252 * 240 / int(interval[:-1])))
        return 252

    @classmethod
    def _summarize(cls, frame: pd.DataFrame, interval: str) -> dict[str, Any]:
        if frame.empty:
            return {}
        data = frame.sort_values("date")
        close = pd.to_numeric(data["close"], errors="coerce")
        returns = close.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
        drawdown = close.div(close.cummax()).sub(1)
        previous_close = close.shift(1)
        amplitude = (pd.to_numeric(data["high"], errors="coerce") - pd.to_numeric(data["low"], errors="coerce")).div(previous_close)
        periods = cls._periods_per_year(interval)
        period_return = close.iloc[-1] / close.iloc[0] - 1 if len(close) > 1 and close.iloc[0] else 0.0
        annual_return = None
        if len(close) > 1 and close.iloc[0] > 0 and close.iloc[-1] > 0:
            annual_return = (close.iloc[-1] / close.iloc[0]) ** (periods / (len(close) - 1)) - 1
        required = ["open", "high", "low", "close", "volume"]
        completeness = 1 - data[required].isna().sum().sum() / max(1, len(data) * len(required))
        latest = data.iloc[-1]
        date_format = "%Y-%m-%d" if interval == "1d" else "%Y-%m-%d %H:%M"
        return {
            "rows": int(len(data)),
            "start_date": pd.Timestamp(data["date"].iloc[0]).strftime(date_format),
            "end_date": pd.Timestamp(data["date"].iloc[-1]).strftime(date_format),
            "trading_days": int(pd.to_datetime(data["date"]).dt.normalize().nunique()),
            "latest_open": _finite_number(latest["open"], 4),
            "latest_high": _finite_number(latest["high"], 4),
            "latest_low": _finite_number(latest["low"], 4),
            "latest_close": _finite_number(latest["close"], 4),
            "latest_volume": _finite_number(latest["volume"], 0),
            "daily_change": _finite_number(returns.iloc[-1], 8),
            "period_return": _finite_number(period_return, 8),
            "annual_return": _finite_number(annual_return, 8),
            "annualized_volatility": _finite_number(returns.std() * math.sqrt(periods), 8),
            "max_drawdown": _finite_number(drawdown.min(), 8),
            "period_high": _finite_number(data["high"].max(), 4),
            "period_low": _finite_number(data["low"].min(), 4),
            "average_volume": _finite_number(data["volume"].mean(), 0),
            "average_amplitude": _finite_number(amplitude.mean(), 8),
            "data_completeness": _finite_number(completeness, 6),
        }

    @staticmethod
    def _records(frame: pd.DataFrame, limit: int | None) -> list[dict[str, Any]]:
        data = frame.sort_values("date").copy()
        close = pd.to_numeric(data["close"], errors="coerce")
        data["change_pct"] = close.pct_change(fill_method=None)
        data["amplitude_pct"] = (data["high"] - data["low"]).div(close.shift(1))
        data["drawdown"] = close.div(close.cummax()).sub(1)
        for window in (5, 20, 60):
            data[f"ma{window}"] = close.rolling(window).mean()
        data["volume_ma5"] = pd.to_numeric(data["volume"], errors="coerce").rolling(5).mean()
        if limit is not None and limit > 0:
            data = data.tail(limit)
        records: list[dict[str, Any]] = []
        number_fields = ["open", "high", "low", "close", "volume", "change_pct", "amplitude_pct", "drawdown", "ma5", "ma20", "ma60", "volume_ma5"]
        for _, row in data.iterrows():
            timestamp = pd.Timestamp(row["date"])
            record: dict[str, Any] = {"date": timestamp.strftime("%Y-%m-%d") if timestamp.time() == pd.Timestamp(timestamp.date()).time() else timestamp.strftime("%Y-%m-%d %H:%M")}
            for field in number_fields:
                record[field] = _finite_number(row.get(field), 8)
            records.append(record)
        return records


class SyntheticDataProvider:
    name = "synthetic-demo"

    def fetch(self, symbol: str, start: str, end: str, interval: str = "1d", kind: str = "stock") -> pd.DataFrame:
        if interval.endswith("m"):
            days = pd.date_range(start, end, freq="B")
            stamps = []
            for day in days:
                morning = pd.date_range(day.strftime("%Y-%m-%d 09:30"), day.strftime("%Y-%m-%d 11:30"), freq=f"{int(interval[:-1])}min")
                afternoon = pd.date_range(day.strftime("%Y-%m-%d 13:00"), day.strftime("%Y-%m-%d 15:00"), freq=f"{int(interval[:-1])}min")
                stamps.extend(morning.tolist() + afternoon.tolist())
            index = pd.DatetimeIndex(stamps)
        else:
            index = pd.date_range(start, end, freq="B")
        seed = sum(ord(character) for character in str(symbol))
        rng = np.random.default_rng(seed)
        drift = rng.normal(0.0002, 0.001, len(index))
        close = 10 * np.exp(np.cumsum(drift))
        open_price = close * (1 + rng.normal(0, 0.002, len(index)))
        high = np.maximum(open_price, close) * (1 + rng.uniform(0, 0.01, len(index)))
        low = np.minimum(open_price, close) * (1 - rng.uniform(0, 0.01, len(index)))
        return pd.DataFrame({"date": index, "open": open_price, "high": high, "low": low, "close": close, "volume": rng.integers(100_000, 1_000_000, len(index)), "symbol": symbol})


class AKShareProvider:
    name = "akshare"

    def fetch(self, symbol: str, start: str, end: str, interval: str = "1d", kind: str = "stock") -> pd.DataFrame:
        try:
            import akshare as ak
        except ImportError as exc:
            raise RuntimeError("未安装 akshare，请运行 pip install akshare") from exc
        start_key, end_key = pd.Timestamp(start).strftime("%Y%m%d"), pd.Timestamp(end).strftime("%Y%m%d")
        if interval == "1d":
            if kind == "etf":
                raw = ak.fund_etf_hist_em(symbol=symbol, period="daily", start_date=start_key, end_date=end_key, adjust="qfq")
            elif kind == "index":
                raw = ak.index_zh_a_hist(symbol=symbol, period="daily", start_date=start_key, end_date=end_key)
            else:
                raw = ak.stock_zh_a_hist(symbol=symbol, period="daily", start_date=start_key, end_date=end_key, adjust="qfq")
        else:
            if kind != "stock":
                raise RuntimeError("AKShare 分钟接口当前只对股票启用")
            raw = ak.stock_zh_a_hist_min_em(symbol=symbol, start_date=f"{start} 09:30:00", end_date=f"{end} 15:00:00", period=interval.removesuffix("m"), adjust="qfq")
        return normalize_ohlcv(raw, symbol)


class BaostockProvider:
    name = "baostock"

    def fetch(self, symbol: str, start: str, end: str, interval: str = "1d", kind: str = "stock") -> pd.DataFrame:
        if kind == "etf":
            raise RuntimeError("Baostock 适配器首版不下载 ETF，请使用 AKShare")
        try:
            import baostock as bs
        except ImportError as exc:
            raise RuntimeError("未安装 baostock，请运行 pip install baostock") from exc
        exchange = "sh" if str(symbol).startswith(("5", "6", "9")) else "sz"
        code = f"{exchange}.{symbol}"
        frequency = "d" if interval == "1d" else interval.removesuffix("m")
        fields = "date,open,high,low,close,volume" if interval == "1d" else "time,open,high,low,close,volume"
        login = bs.login()
        if login.error_code != "0":
            raise RuntimeError(f"Baostock 登录失败: {login.error_msg}")
        try:
            result = bs.query_history_k_data_plus(code, fields, start_date=start, end_date=end, frequency=frequency, adjustflag="2")
            if result.error_code != "0":
                raise RuntimeError(f"Baostock 查询失败: {result.error_msg}")
            rows = []
            while result.next():
                rows.append(result.get_row_data())
            return normalize_ohlcv(pd.DataFrame(rows, columns=result.fields), symbol)
        finally:
            bs.logout()


def tushare_code(symbol: str, kind: str) -> str:
    """把本项目的六位代码转换成 TuShare 的交易所后缀格式。"""
    value = str(symbol).strip().upper()
    if "." in value:
        return value
    if kind == "index":
        known = {
            "000300": "000300.SH",
            "000905": "000905.SH",
            "000852": "000852.SH",
            "399001": "399001.SZ",
            "399006": "399006.SZ",
            "399905": "399905.SZ",
        }
        return known.get(value, f"{value}.{'SZ' if value.startswith('399') else 'SH'}")
    if kind == "etf":
        return f"{value}.{'SH' if value.startswith(('5', '6')) else 'SZ'}"
    if value.startswith(("4", "8", "92")):
        return f"{value}.BJ"
    return f"{value}.{'SH' if value.startswith(('6', '9')) else 'SZ'}"


class TushareProvider:
    name = "tushare"

    @staticmethod
    def configured() -> bool:
        return bool(os.environ.get("TUSHARE_TOKEN", "").strip())

    def fetch(self, symbol: str, start: str, end: str, interval: str = "1d", kind: str = "stock") -> pd.DataFrame:
        if interval != "1d":
            raise RuntimeError("TuShare 当前仅启用股票、ETF 和指数日线；分钟数据需要单独权限")
        token = os.environ.get("TUSHARE_TOKEN", "").strip()
        if not token:
            raise RuntimeError("TuShare Token 未配置，请设置 TUSHARE_TOKEN 环境变量")
        try:
            import tushare as ts
        except ImportError as exc:
            raise RuntimeError("未安装 tushare，请运行 pip install tushare") from exc
        pro = ts.pro_api(token)
        parameters = {
            "ts_code": tushare_code(symbol, kind),
            "start_date": pd.Timestamp(start).strftime("%Y%m%d"),
            "end_date": pd.Timestamp(end).strftime("%Y%m%d"),
            "fields": "trade_date,open,high,low,close,vol",
        }
        if kind == "etf":
            raw = pro.fund_daily(**parameters)
        elif kind == "index":
            raw = pro.index_daily(**parameters)
        else:
            raw = pro.daily(**parameters)
        if raw is None or raw.empty:
            raise RuntimeError(f"TuShare 未返回 {parameters['ts_code']} 的行情，可能是代码、日期或接口权限问题")
        data = raw.rename(columns={"trade_date": "date", "vol": "volume"}).copy()
        # TuShare 的日线成交量单位是“手”，项目内部统一为股/份。
        data["volume"] = pd.to_numeric(data["volume"], errors="coerce") * 100
        return normalize_ohlcv(data, symbol)


class TushareUniverseSync:
    """Resumable A-share daily snapshot sync using TuShare's recommended trade-date loop."""

    def __init__(self, store: DataStore | None = None, pro: Any | None = None) -> None:
        self.store = store or DataStore()
        self.pro = pro

    def _client(self):
        if self.pro is not None:
            return self.pro
        token = os.environ.get("TUSHARE_TOKEN", "").strip()
        if not token:
            raise RuntimeError("TuShare Token 未配置，请设置 TUSHARE_TOKEN 环境变量")
        try:
            import tushare as ts
        except ImportError as exc:
            raise RuntimeError("未安装 tushare，请运行 pip install tushare") from exc
        self.pro = ts.pro_api(token)
        return self.pro

    @staticmethod
    def _safe_error(exc: Exception) -> str:
        message = str(exc)
        token = os.environ.get("TUSHARE_TOKEN", "").strip()
        return message.replace(token, "[已隐藏]") if token else message

    def _request(self, label: str, call, attempts: int = 5):
        for attempt in range(attempts):
            try:
                return call()
            except Exception as exc:
                if attempt + 1 >= attempts:
                    raise RuntimeError(f"TuShare {label} 请求失败：{self._safe_error(exc)}") from exc
                wait_seconds = 61 if "频率超限" in str(exc) else min(2 ** attempt, 8)
                time.sleep(wait_seconds)

    def _stock_catalog(self, pro) -> tuple[pd.DataFrame, str, str | None]:
        """优先使用 TuShare 目录；小时级限流时用一次性代码名称表补齐可读性。"""
        try:
            frame = self._request(
                "stock_basic(L)",
                lambda: pro.stock_basic(
                    exchange="",
                    list_status="L",
                    fields="ts_code,symbol,name,area,industry,market,list_date",
                ),
                attempts=1,
            )
            return frame if frame is not None else pd.DataFrame(), "tushare-stock-basic", None
        except RuntimeError as tushare_error:
            try:
                import akshare as ak

                names = ak.stock_info_a_code_name()
                if names is None or names.empty or not {"code", "name"}.issubset(names.columns):
                    raise RuntimeError("代码名称表为空或缺少 code/name 字段")
                frame = names[["code", "name"]].rename(columns={"code": "symbol"}).copy()
                frame["symbol"] = frame["symbol"].astype(str).str.split(".").str[0].str.zfill(6)
                frame["ts_code"] = frame["symbol"].map(lambda value: tushare_code(value, "stock"))
                for column in ("area", "industry", "market", "list_date"):
                    frame[column] = ""
                warning = f"TuShare 股票目录暂受限，名称已由 AKShare 批量代码表补齐：{self._safe_error(tushare_error)}"
                return frame, "akshare-code-name", warning
            except Exception as fallback_error:
                raise RuntimeError(
                    "股票目录同步失败；TuShare 目录受限且备用名称表不可用："
                    f"{self._safe_error(fallback_error)}"
                ) from fallback_error

    def _trade_calendar(self, pro, start_key: str, end_key: str) -> tuple[pd.DataFrame, str, str | None]:
        """读取开放交易日；TuShare 小时级限流时使用公开交易日表。"""
        try:
            frame = self._request(
                "trade_cal",
                lambda: pro.trade_cal(exchange="SSE", start_date=start_key, end_date=end_key, is_open="1"),
                attempts=1,
            )
            return frame if frame is not None else pd.DataFrame(), "tushare-trade-calendar", None
        except RuntimeError as tushare_error:
            try:
                import akshare as ak

                raw = ak.tool_trade_date_hist_sina()
                if raw is None or raw.empty or "trade_date" not in raw.columns:
                    raise RuntimeError("备用交易日表为空或缺少 trade_date 字段")
                values = pd.to_datetime(raw["trade_date"], errors="coerce").dropna().dt.strftime("%Y%m%d")
                values = values[(values >= start_key) & (values <= end_key)]
                frame = pd.DataFrame({"cal_date": values.tolist(), "is_open": 1})
                warning = f"TuShare 交易日历暂受限，日期已由 AKShare 公开交易日表补齐：{self._safe_error(tushare_error)}"
                return frame, "akshare-trade-calendar", warning
            except Exception as fallback_error:
                raise RuntimeError(
                    "交易日历同步失败；TuShare 日历受限且备用交易日表不可用："
                    f"{self._safe_error(fallback_error)}"
                ) from fallback_error

    def sync(self, start: str, end: str, progress=None) -> dict[str, Any]:
        start_key = pd.Timestamp(start).strftime("%Y%m%d")
        end_key = pd.Timestamp(end).strftime("%Y%m%d")
        if start_key > end_key:
            raise ValueError("开始日期不能晚于结束日期")
        pro = self._client()
        basic_frame, catalog_source, catalog_warning = self._stock_catalog(pro)
        basic_frame = basic_frame.drop_duplicates("ts_code") if basic_frame is not None else pd.DataFrame()
        catalog_updated = self.store.catalog.update_stock_basics(basic_frame) if not basic_frame.empty else 0

        calendar, calendar_source, calendar_warning = self._trade_calendar(pro, start_key, end_key)
        if calendar is None or calendar.empty:
            raise RuntimeError("TuShare 交易日历未返回开放交易日")
        trade_dates = sorted(str(value) for value in calendar.loc[pd.to_numeric(calendar["is_open"], errors="coerce") == 1, "cal_date"].tolist())
        snapshot_root = self.store.root / "universe" / "tushare_daily"
        snapshot_root.mkdir(parents=True, exist_ok=True)
        downloaded = 0
        snapshot_rows = 0
        warnings: list[str] = [warning for warning in (catalog_warning, calendar_warning) if warning]
        snapshot_paths: list[Path] = []
        for index, trade_date in enumerate(trade_dates, start=1):
            snapshot_path = snapshot_root / f"{trade_date}.csv.gz"
            valid_cache = False
            if snapshot_path.exists():
                try:
                    cached = pd.read_csv(snapshot_path, nrows=2, dtype={"ts_code": str, "trade_date": str})
                    valid_cache = {"ts_code", "trade_date", "open", "high", "low", "close", "vol"}.issubset(cached.columns)
                except (OSError, ValueError):
                    valid_cache = False
            if not valid_cache:
                raw = self._request(
                    f"daily({trade_date})",
                    lambda trade_date=trade_date: pro.daily(
                        trade_date=trade_date,
                        fields="ts_code,trade_date,open,high,low,close,vol",
                    ),
                )
                if raw is None or raw.empty:
                    warnings.append(f"{trade_date} 未返回行情")
                    continue
                if len(raw) >= 6000:
                    raise RuntimeError(f"{trade_date} 返回 {len(raw)} 行，达到 TuShare 单次上限，无法确认全市场完整性")
                raw.to_csv(snapshot_path, index=False, compression="gzip")
                downloaded += 1
            snapshot_paths.append(snapshot_path)
            if progress and (index == 1 or index == len(trade_dates) or index % 10 == 0):
                progress(index, len(trade_dates), f"交易日快照 {trade_date}")

        daily_frames = []
        for snapshot_path in snapshot_paths:
            frame = pd.read_csv(snapshot_path, dtype={"ts_code": str, "trade_date": str})
            snapshot_rows += len(frame)
            daily_frames.append(frame)
        if not daily_frames:
            raise RuntimeError("没有可用于全市场同步的 TuShare 日线快照")
        daily = pd.concat(daily_frames, ignore_index=True).drop_duplicates(["ts_code", "trade_date"])
        symbols = daily["ts_code"].astype(str).str.split(".").str[0].str.zfill(6)
        active_symbols = set(basic_frame["symbol"].astype(str).str.zfill(6)) if not basic_frame.empty else set(symbols)
        excluded = symbols.str.startswith(("200", "900")) | ~symbols.isin(active_symbols)
        excluded_non_a_share_rows = int(excluded.sum())
        daily = daily.loc[~excluded].copy()
        failed_symbols: list[dict[str, str]] = []
        saved_symbols = 0
        grouped_count = int(daily["ts_code"].nunique())
        for index, (ts_code, frame) in enumerate(daily.groupby("ts_code", sort=True), start=1):
            symbol = str(ts_code).split(".")[0].zfill(6)
            try:
                normalized = frame.rename(columns={"trade_date": "date", "vol": "volume"}).copy()
                normalized["volume"] = pd.to_numeric(normalized["volume"], errors="coerce") * 100
                instrument = self.store.catalog.resolve(symbol, "stock")
                self.store.save(normalized, symbol, "1d", "tushare", kind="stock", instrument=instrument)
                saved_symbols += 1
            except Exception as exc:
                failed_symbols.append({"symbol": symbol, "error": self._safe_error(exc)})
            if progress and (index == grouped_count or index % 250 == 0):
                progress(index, grouped_count, f"写入个股数据 {symbol}")

        result = {
            "source": "tushare",
            "start": pd.Timestamp(start).strftime("%Y-%m-%d"),
            "end": pd.Timestamp(end).strftime("%Y-%m-%d"),
            "trade_date_count": len(trade_dates),
            "downloaded_trade_dates": downloaded,
            "snapshot_row_count": int(snapshot_rows),
            "unique_market_rows": int(len(daily)),
            "excluded_non_a_share_rows": excluded_non_a_share_rows,
            "catalog_updated": int(catalog_updated),
            "catalog_source": catalog_source,
            "calendar_source": calendar_source,
            "active_catalog_count": len(active_symbols),
            "market_symbol_count": grouped_count,
            "saved_symbol_count": saved_symbols,
            "failed_symbols": failed_symbols,
            "warnings": warnings,
            "completed_at": datetime.now().isoformat(timespec="seconds"),
        }
        manifest = snapshot_root / f"manifest_{start_key}_{end_key}.json"
        manifest.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        result["manifest"] = str(manifest)
        return result


@dataclass
class FetchResult:
    symbol: str
    name: str
    kind: str
    kind_label: str
    interval: str
    rows: int
    source: str
    warning: str | None = None


class MarketDataService:
    def __init__(self, store: DataStore | None = None) -> None:
        self.store = store or DataStore()
        self.providers = {"akshare": AKShareProvider(), "baostock": BaostockProvider(), "tushare": TushareProvider(), "synthetic": SyntheticDataProvider()}

    @staticmethod
    def infer_kind(symbol: str) -> str:
        return infer_instrument_kind(symbol)

    def fetch_many(self, symbols: list[str], start: str, end: str, interval: str, source: str = "akshare", allow_fallback: bool = True, kinds: dict[str, str] | None = None) -> list[FetchResult]:
        results: list[FetchResult] = []
        for symbol in symbols:
            kind = (kinds or {}).get(symbol, self.infer_kind(symbol))
            try:
                frame = self.providers[source].fetch(symbol, start, end, interval, kind)
                actual_source, warning = source, None
            except Exception as exc:
                if not allow_fallback:
                    raise
                frame = self.providers["synthetic"].fetch(symbol, start, end, interval, kind)
                safe_error = str(exc)
                secret = os.environ.get("TUSHARE_TOKEN", "").strip()
                if secret:
                    safe_error = safe_error.replace(secret, "[已隐藏]")
                actual_source, warning = "synthetic-demo", f"{source} 获取失败，已使用演示数据：{safe_error}"
            instrument = self.store.catalog.resolve(symbol, kind, refresh=actual_source in {"akshare", "tushare"})
            self.store.save(frame, symbol, interval, actual_source, kind=kind, instrument=instrument)
            results.append(FetchResult(symbol, instrument["name"], kind, instrument["kind_label"], interval, len(frame), actual_source, warning))
        return results
