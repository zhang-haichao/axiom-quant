from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any


def save_report(job_id: str, result: dict[str, Any], root: str | Path = "data/reports") -> dict[str, str]:
    directory = Path(root)
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / f"{job_id}.json"
    html_path = directory / f"{job_id}.html"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    metrics = result.get("metrics", {})
    metric_rows = "".join(f"<tr><td>{html.escape(str(key))}</td><td>{html.escape(str(value))}</td></tr>" for key, value in metrics.items())
    trade_rows = "".join(
        "<tr>" + "".join(f"<td>{html.escape(str(trade.get(key, '')))}</td>" for key in ("timestamp", "symbol", "side", "quantity", "price", "value", "realized_pnl")) + "</tr>"
        for trade in result.get("trades", [])
    )
    symbol_rows = "".join(
        "<tr>"
        + "".join(
            f"<td>{html.escape(str(value))}</td>"
            for value in (
                item.get("name", ""),
                item.get("symbol", ""),
                f"{float(item.get('total_return', 0)) * 100:.2f}%",
                f"{float(item.get('max_drawdown', 0)) * 100:.2f}%",
                int(float(item.get("trade_count", 0))),
                item.get("source", ""),
            )
        )
        + "</tr>"
        for item in result.get("symbol_results", [])
    )
    universe = result.get("universe", {})
    universe_note = f"范围：{html.escape(str(universe.get('mode', 'portfolio')))} · 成功 {int(universe.get('tested_count', 0))} / 请求 {int(universe.get('requested_count', 0))}"
    document = f"""<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>Axiom Quant 回测报告 {html.escape(job_id)}</title>
    <style>body{{font-family:Segoe UI,Arial,sans-serif;background:#10161c;color:#e9f0f4;padding:32px}}table{{border-collapse:collapse;background:#17212a}}td,th{{border:1px solid #33434f;padding:8px 12px;text-align:left}}h1{{color:#54d2bd}}</style>
    <h1>Axiom Quant 回测报告</h1><p>任务：{html.escape(job_id)} · {universe_note}</p><h2>指标</h2><table><tbody>{metric_rows}</tbody></table>
    <h2>逐股结果</h2><table><thead><tr><th>股票名称</th><th>代码</th><th>收益率</th><th>最大回撤</th><th>交易数</th><th>数据源</th></tr></thead><tbody>{symbol_rows}</tbody></table>
    <h2>交易明细</h2><table><thead><tr><th>时间</th><th>标的</th><th>方向</th><th>数量</th><th>价格</th><th>成交额</th><th>已实现盈亏</th></tr></thead><tbody>{trade_rows}</tbody></table></html>"""
    html_path.write_text(document, encoding="utf-8")
    return {"json": str(json_path), "html": str(html_path)}
