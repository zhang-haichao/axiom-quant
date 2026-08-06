# Axiom Quant

本地单用户量化研究平台，面向中国 A 股的行情管理、策略维护和批量回测。前端静态页面由 FastAPI 一并托管，不需要再启动单独的前端服务。

## 核心能力

- 数据中心显示股票名称与代码、来源、时间范围、数据量和质量摘要，并支持 CSV/JSON 下载。
- 策略库集中负责策略新增、编辑、导入和删除；工作台只选择策略，不展开策略代码。
- 回测股票池支持“全部已下载股票”“固定数量”和“自选股票”；选择项都来自数据中心，无需手输代码。
- 支持逐股择时策略和跨股票池的组合选股策略。
- 批量报告包含盈利股票占比、平均/中位收益、标准差、分位数、最大/最小收益、平均回撤、交易次数、收益分布和逐股排行榜。
- 独立 Worker 执行回测并持久化 JSON/HTML 报告；全市场任务默认允许 3600 秒和 4 GB 内存。

## 服务在哪里启动

服务入口是项目根目录下的 `app.main:app`，默认监听 `127.0.0.1:8000`。在项目根目录打开 PowerShell：

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

看到 `Uvicorn running on http://127.0.0.1:8000` 后，打开 <http://127.0.0.1:8000>。该命令以前台方式运行；关闭当前终端或按 `Ctrl+C` 即可停止。

开发时如需代码热重载，可使用：

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 从另一个 PowerShell 安全停止

先确认 8000 端口对应的确实是本项目，再只停止该 PID：

```powershell
$listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 8000 -State Listen
$process = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
$process | Select-Object ProcessId, Name, CommandLine

# 确认 CommandLine 是 uvicorn app.main:app 后再执行
Stop-Process -Id $listener.OwningProcess
```

不要按进程名批量停止所有 Python 进程，以免影响其他任务。

## TuShare 与全市场同步

TuShare 凭据只从服务端环境变量读取，不要写入前端、源码、命令参数或报告：

```powershell
[Environment]::SetEnvironmentVariable("TUSHARE_TOKEN", "你的 Token", "User")
```

重新打开终端或重启服务后生效。按交易日同步近两年全市场日线：

```powershell
python scripts\sync_tushare_universe.py --start 2024-08-06 --end 2026-08-06 --data-root data
```

同步器把每日快照保存在 `data/universe/tushare_daily`，再次运行会校验并复用已完成快照。行情数据来自 TuShare `daily`；目录或交易日历受独立频率限制时，会使用公开代码名称表/交易日表补齐元数据，并在 manifest 中明确记录，绝不会用演示行情替代真实行情。

## 策略和批量回测

内置策略包括：

- 双均线择时：逐股执行。
- 多标的动量轮动：把整个股票池交给同一个组合策略执行。
- MACD 零轴 6/13/5：`DIF = EMA(6) - EMA(13)`，`DEA = EMA(DIF, 5)`，柱值 `MACD = 2 × (DIF - DEA)`；MACD 大于 0 且空仓时买入，小于 0 且持仓时卖出。

策略信号在当日收盘数据上计算，并按事件引擎规则在下一根 K 线开盘成交。用户策略文件保存在 `strategies/user/`，只在策略库中维护。

批量报告中的“胜率”是盈利股票数除以全部成功测试股票数；收益恰好为 0 或无交易的股票保留在总样本中，并单独计数。逐股明细还保留每只股票自身的交易胜率、收益、回撤和交易次数。固定数量股票池按稳定的股票代码顺序取前 N 支，便于重复实验。

## 数据边界

公开接口可能限流、缺少分钟数据或发生字段变化。普通单标的下载若允许回退，会把演示数据明确标记为 `synthetic-demo`；全市场真实回测应使用数据源过滤器限定为 `tushare`，报告会逐股票保留来源。严肃研究还应评估前复权/后复权、历史成分股、退市样本、停牌、涨跌停和幸存者偏差。

## 验证

```powershell
python -m pytest -q
python -m compileall -q app tests scripts
node --check static\app.js
```
