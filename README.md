# Axiom Quant

本地单用户量化研究平台首版，面向中国 A 股的股票、ETF 和指数研究。

## 能力

- TuShare Pro、AKShare、Baostock 与演示数据适配器；行情缓存到 `data/cache`
- 可读数据目录：显示股票/ETF/指数名称、类型、时间范围、最新价、数据质量和真实/演示来源
- 单标的交互研究页：K 线与 MA5/20/60、成交量、收益与回撤、收益分布、振幅关系和原始 OHLCV 预览
- 每个数据集支持 CSV 原始行情和包含资料、统计、指标序列的 JSON 下载
- Python 策略文件保存、导入和浏览器内编辑
- 日线/分钟线事件驱动回测，下一根 K 线开盘成交
- 多标的组合、T+1、涨跌停前置数据扩展位、手续费、印花税和滑点配置
- 独立 Worker 进程执行回测，默认 300 秒/1GB 超时与内存监控，持久化任务、JSON 报告、HTML 报告和交易明细
- 定时回测任务；预留券商 Gateway 和 Notebook 扩展点

## 启动

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

TuShare 凭据只从服务端环境变量读取，不要写入前端或源码：

```powershell
[Environment]::SetEnvironmentVariable("TUSHARE_TOKEN", "你的 Token", "User")
```

重新打开终端或重启服务后生效。TuShare 已接入股票 `daily`、ETF `fund_daily` 和指数 `index_daily` 日线接口；ETF、指数及部分扩展接口是否可用取决于账户积分与权限。

打开 <http://127.0.0.1:8000>。第一次可以选择“演示数据”验证完整流程，再切换 AKShare/Baostock 获取公开行情。

策略契约是 `Strategy.on_day(context, timestamp, current_bars)`，返回 `Order` 列表。内置示例位于 `app/strategy.py`，用户策略保存于 `strategies/user/`。

## 数据边界

公开接口可能限流、缺少分钟数据或发生字段变化。平台会把回退到演示数据的任务标记为 `synthetic-demo`，不会把演示结果伪装成真实行情。严肃回测仍应接入经过授权的历史数据，并校验复权、停牌、退市、成分股历史和成交规则。

## 验证

```powershell
python -m pytest -q
```
