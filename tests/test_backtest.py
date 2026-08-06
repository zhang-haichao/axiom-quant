from datetime import date, timedelta

import pandas as pd

from app.backtest import BacktestConfig, run_backtest, run_batch_backtest
from app.strategy import MACD_ZERO_SOURCE, Order, Strategy, StrategyLoader


def bars(prices: list[float], symbol: str = "600000") -> pd.DataFrame:
    start = date(2024, 1, 2)
    rows = []
    for i, price in enumerate(prices):
        day = start + timedelta(days=i)
        rows.append(
            {
                "date": pd.Timestamp(day),
                "open": price,
                "high": price + 1,
                "low": price - 1,
                "close": price,
                "volume": 100000,
                "symbol": symbol,
            }
        )
    return pd.DataFrame(rows)


class BuyThenSell(Strategy):
    def on_day(self, context, timestamp, current_bars):
        if timestamp.day == 2 and not context.positions:
            return [Order("600000", "buy", 100, reason="entry")]
        if context.positions.get("600000", 0) >= 100 and timestamp.day >= 6:
            return [Order("600000", "sell", 100, reason="exit")]
        return []


class TwoAssetRotation(Strategy):
    def on_day(self, context, timestamp, current_bars):
        if timestamp.day == 2:
            return [
                Order("600000", "buy", 100, reason="basket"),
                Order("510300", "buy", 100, reason="basket"),
            ]
        return []


class GenericBuyAndHold(Strategy):
    def on_day(self, context, timestamp, current_bars):
        symbol = next(iter(current_bars))
        if context.position(symbol) == 0:
            return [Order(symbol, "buy", 100, reason="buy_and_hold")]
        return []


def test_orders_execute_on_next_bar_open_and_respect_t_plus_one():
    result = run_backtest(
        {"600000": bars([10, 11, 12, 13, 14, 15])},
        BuyThenSell(),
        BacktestConfig(initial_capital=100_000, commission_rate=0, min_commission=0, stamp_duty_rate=0, slippage_rate=0),
    )

    assert result.metrics["trade_count"] == 2
    assert result.trades[0]["timestamp"] == "2024-01-03"
    assert result.trades[0]["price"] == 11
    assert result.trades[1]["timestamp"] == "2024-01-07"
    assert result.trades[1]["price"] == 15
    assert result.metrics["final_equity"] == 100_400


def test_portfolio_handles_multiple_symbols_and_metrics():
    result = run_backtest(
        {"600000": bars([10, 10, 10]), "510300": bars([20, 21, 22], "510300")},
        TwoAssetRotation(),
        BacktestConfig(initial_capital=100_000, commission_rate=0, min_commission=0, stamp_duty_rate=0, slippage_rate=0),
    )

    assert result.metrics["trade_count"] == 2
    assert result.metrics["final_equity"] == 100_100
    assert len(result.equity_curve) == 3
    assert "max_drawdown" in result.metrics


def test_benchmark_return_is_reported_when_index_data_is_present():
    class NoOp(Strategy):
        def on_day(self, context, timestamp, current_bars):
            return []

    result = run_backtest(
        {"000300": bars([100, 105, 110], "000300")},
        NoOp(),
        BacktestConfig(initial_capital=100_000, benchmark_symbol="000300"),
    )
    assert round(result.metrics["benchmark_return"], 4) == 0.1


def test_strategy_loader_accepts_factory_source():
    source = """
class Demo(Strategy):
    def on_day(self, context, timestamp, current_bars):
        return []

def create_strategy():
    return Demo()
"""
    strategy = StrategyLoader.from_source(source)
    assert isinstance(strategy, Strategy)


def test_batch_backtest_reports_cross_stock_distribution_and_extremes():
    result = run_batch_backtest(
        {
            "600000": bars([10, 11, 12], "600000"),
            "000001": bars([10, 9, 8], "000001"),
            "300750": bars([10, 10, 10], "300750"),
        },
        GenericBuyAndHold,
        BacktestConfig(initial_capital=100_000, commission_rate=0, min_commission=0, stamp_duty_rate=0, slippage_rate=0),
        execution_mode="per_symbol",
    )

    assert result["execution_mode"] == "per_symbol"
    assert result["metrics"]["sample_count"] == 3
    assert result["metrics"]["profitable_count"] == 1
    assert result["metrics"]["losing_count"] == 1
    assert result["metrics"]["flat_count"] == 1
    assert result["metrics"]["win_rate"] == 1 / 3
    assert result["metrics"]["max_return_symbol"] == "600000"
    assert result["metrics"]["min_return_symbol"] == "000001"
    assert len(result["symbol_results"]) == 3
    assert result["equity_curve"][-1]["total"] == 100_000


def test_batch_backtest_portfolio_mode_runs_the_universe_once():
    result = run_batch_backtest(
        {"600000": bars([10, 10, 10]), "510300": bars([20, 21, 22], "510300")},
        TwoAssetRotation,
        BacktestConfig(initial_capital=100_000, commission_rate=0, min_commission=0, stamp_duty_rate=0, slippage_rate=0),
        execution_mode="portfolio",
    )

    assert result["execution_mode"] == "portfolio"
    assert result["universe"]["tested_count"] == 2
    assert result["metrics"]["final_equity"] == 100_100
    assert result["symbol_results"] == []


def test_macd_zero_strategy_uses_any_symbol_and_trades_both_sides():
    prices = [10.0] * 8 + [10.2, 10.5, 10.9, 11.4, 12.0, 12.6, 13.0] + [12.4, 11.8, 11.1, 10.4, 9.8, 9.3, 9.0]
    result = run_backtest(
        {"300750": bars(prices, "300750")},
        StrategyLoader.from_source(MACD_ZERO_SOURCE),
        BacktestConfig(initial_capital=100_000, commission_rate=0, min_commission=0, stamp_duty_rate=0, slippage_rate=0),
    )

    assert [trade["side"] for trade in result.trades] == ["buy", "sell"]
    assert {trade["symbol"] for trade in result.trades} == {"300750"}
    assert result.trades[0]["reason"] == "macd_above_zero"
    assert result.trades[1]["reason"] == "macd_below_zero"
