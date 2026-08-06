from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from .strategy import Order, Strategy, StrategyContext


@dataclass
class BacktestConfig:
    initial_capital: float = 100_000.0
    commission_rate: float = 0.0003
    min_commission: float = 5.0
    stamp_duty_rate: float = 0.001
    slippage_rate: float = 0.0005
    lot_size: int = 100
    t_plus_one: bool = True
    benchmark_symbol: str | None = None


@dataclass
class BacktestResult:
    metrics: dict[str, float]
    equity_curve: list[dict[str, Any]]
    trades: list[dict[str, Any]]
    config: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _clean_bars(bars: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    output: dict[str, pd.DataFrame] = {}
    for symbol, frame in bars.items():
        if frame is None or frame.empty:
            continue
        data = frame.copy()
        data["date"] = pd.to_datetime(data["date"])
        data = data.sort_values("date").drop_duplicates("date")
        output[str(symbol)] = data.set_index("date")
    if not output:
        raise ValueError("没有可回测的行情数据")
    return output


def _commission(value: float, config: BacktestConfig) -> float:
    return max(config.min_commission, value * config.commission_rate) if value else 0.0


def _metrics(equity_curve: list[dict[str, Any]], trades: list[dict[str, Any]], initial: float) -> dict[str, float]:
    values = pd.Series([float(row["total"]) for row in equity_curve], dtype=float)
    returns = values.pct_change().replace([np.inf, -np.inf], np.nan).dropna()
    total_return = float(values.iloc[-1] / initial - 1) if len(values) else 0.0
    periods = max(len(values) - 1, 1)
    annual_return = float((1 + total_return) ** (252 / periods) - 1) if total_return > -1 else -1.0
    drawdown = values / values.cummax() - 1 if len(values) else values
    sharpe = float(returns.mean() / returns.std() * math.sqrt(252)) if len(returns) > 1 and returns.std() else 0.0
    wins = [trade for trade in trades if trade.get("side") == "sell" and trade.get("realized_pnl", 0) > 0]
    sells = [trade for trade in trades if trade.get("side") == "sell"]
    return {
        "initial_capital": float(initial),
        "final_equity": float(values.iloc[-1]) if len(values) else float(initial),
        "total_return": total_return,
        "annual_return": annual_return,
        "max_drawdown": float(abs(drawdown.min())) if len(drawdown) else 0.0,
        "volatility": float(returns.std() * math.sqrt(252)) if len(returns) > 1 else 0.0,
        "sharpe": sharpe,
        "trade_count": float(len(trades)),
        "win_rate": float(len(wins) / len(sells)) if sells else 0.0,
    }


def run_backtest(bars: dict[str, pd.DataFrame], strategy: Strategy, config: BacktestConfig | None = None) -> BacktestResult:
    config = config or BacktestConfig()
    normalized = _clean_bars(bars)
    dates = sorted(set().union(*(set(frame.index) for frame in normalized.values())))
    next_date = {dates[index]: dates[index + 1] if index + 1 < len(dates) else None for index in range(len(dates))}
    context = StrategyContext(cash=float(config.initial_capital), equity=float(config.initial_capital))
    strategy.on_start(context)
    pending: list[Order] = []
    available_on: dict[str, pd.Timestamp] = {}
    avg_cost: dict[str, float] = {}
    equity_curve: list[dict[str, Any]] = []
    trades: list[dict[str, Any]] = []

    for timestamp in dates:
        current: dict[str, dict[str, Any]] = {}
        for symbol, frame in normalized.items():
            if timestamp in frame.index:
                row = frame.loc[timestamp]
                current[symbol] = {key: (value.item() if hasattr(value, "item") else value) for key, value in row.to_dict().items()}

        for order in pending:
            bar = current.get(order.symbol)
            if not bar or order.order_type != "market":
                continue
            raw_price = float(order.limit_price or bar["open"])
            if order.side == "buy":
                price = raw_price * (1 + config.slippage_rate)
            else:
                price = raw_price * (1 - config.slippage_rate)
            requested = (order.quantity // config.lot_size) * config.lot_size
            if requested <= 0:
                continue
            if order.side == "buy":
                value = price * requested
                fee = _commission(value, config)
                if value + fee > context.cash:
                    requested = int(context.cash / max(price, 1e-9) / config.lot_size) * config.lot_size
                    value = price * requested
                    fee = _commission(value, config)
                if requested <= 0 or value + fee > context.cash:
                    continue
                old_qty = context.positions.get(order.symbol, 0)
                old_cost = avg_cost.get(order.symbol, 0.0) * old_qty
                context.cash -= value + fee
                context.positions[order.symbol] = old_qty + requested
                avg_cost[order.symbol] = (old_cost + value + fee) / (old_qty + requested)
                available_on[order.symbol] = next_date[timestamp] or timestamp
                context.avg_prices[order.symbol] = avg_cost[order.symbol]
                trades.append({"timestamp": timestamp.strftime("%Y-%m-%d"), "symbol": order.symbol, "side": "buy", "quantity": requested, "price": round(price, 6), "value": round(value, 2), "fee": round(fee, 2), "reason": order.reason})
            else:
                held = context.positions.get(order.symbol, 0)
                if config.t_plus_one and timestamp < available_on.get(order.symbol, timestamp):
                    continue
                requested = min(requested, held)
                if requested <= 0:
                    continue
                value = price * requested
                fee = _commission(value, config)
                tax = value * config.stamp_duty_rate
                cost = avg_cost.get(order.symbol, price) * requested
                realized = value - fee - tax - cost
                context.cash += value - fee - tax
                remaining = held - requested
                context.positions[order.symbol] = remaining
                if remaining == 0:
                    avg_cost.pop(order.symbol, None)
                    context.avg_prices.pop(order.symbol, None)
                trades.append({"timestamp": timestamp.strftime("%Y-%m-%d"), "symbol": order.symbol, "side": "sell", "quantity": requested, "price": round(price, 6), "value": round(value, 2), "fee": round(fee, 2), "tax": round(tax, 2), "realized_pnl": round(realized, 2), "reason": order.reason})
        pending = []
        context.available_positions = {symbol: quantity for symbol, quantity in context.positions.items() if quantity and timestamp >= available_on.get(symbol, timestamp)}
        market_value = sum(quantity * float(current[symbol]["close"]) for symbol, quantity in context.positions.items() if symbol in current)
        context.equity = context.cash + market_value
        equity_curve.append({"timestamp": timestamp.strftime("%Y-%m-%d"), "cash": round(context.cash, 2), "market_value": round(market_value, 2), "total": round(context.equity, 2)})
        signals = strategy.on_day(context, timestamp, current)
        if signals:
            pending.extend(signals)

    strategy.on_finish(context)
    metrics = _metrics(equity_curve, trades, config.initial_capital)
    if config.benchmark_symbol and config.benchmark_symbol in normalized:
        benchmark = normalized[config.benchmark_symbol]["close"].dropna()
        if len(benchmark) > 1:
            metrics["benchmark_return"] = float(benchmark.iloc[-1] / benchmark.iloc[0] - 1)
    return BacktestResult(metrics, equity_curve, trades, asdict(config))
