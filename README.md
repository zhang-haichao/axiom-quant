# Axiom Quant

> 本地优先、面向中国 A 股的开源量化研究与批量回测平台。

[![CI](https://github.com/zhang-haichao/axiom-quant/actions/workflows/ci.yml/badge.svg)](https://github.com/zhang-haichao/axiom-quant/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-1f6feb.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688.svg)](https://fastapi.tiangolo.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-2ea44f.svg)](LICENSE)

Axiom Quant 把行情获取、数据质量检查、策略管理、跨股票池回测和可视化报告放进一个可在本机运行的研究工作台。它既能逐股执行择时策略，也能把整个股票池交给组合选股策略；所有真实数据、演示数据和报告都会保留来源边界。

![Axiom Quant 数据中心](docs/assets/axiom-quant-data-center.png)

> 截图来自真实本地运行实例。画面中的汇总包含 5,537 个 TuShare 数据集与 3 个明确标记的演示数据集；演示行情不会被描述为真实行情。

## 为什么选择 Axiom Quant

| 能力 | 你可以做什么 |
| --- | --- |
| 数据中心 | 按股票名称或代码检索，查看标的类型、来源、日期范围、OHLCV、收益、波动、回撤、成交量和完整度，并导出 CSV/JSON |
| 策略库 | 集中新增、编辑、导入和删除策略；工作台只负责选择策略，不把代码细节混进回测配置 |
| 股票池回测 | 对全部已下载股票、固定数量股票或自选数据集执行回测，不再依赖手输单一代码 |
| 组合与择时 | 同时支持逐股择时策略和跨股票池的组合选股策略 |
| 研究报告 | 汇总盈利股票占比、平均/中位收益、标准差、分位数、极值、回撤与交易次数，并保留逐股明细 |
| 可追踪任务 | 任务与报告展示策略名称、股票池、日期、成本与运行配置，而不是只显示任务 ID |
| 本地优先 | FastAPI 同时托管 API 与静态前端；行情、策略、数据库和报告默认留在本机 |

## 架构

```mermaid
flowchart LR
    S["TuShare Pro / AKShare / Baostock"] --> D["DataStore<br/>行情与元数据"]
    D --> A["FastAPI<br/>API + 静态前端"]
    A --> C["数据中心"]
    A --> L["策略库"]
    A --> W["Backtest Worker"]
    L --> W
    D --> W
    W --> R["JSON / HTML 报告"]
    R --> A
```

项目不需要单独启动前端开发服务器。运行 `app.main:app` 后即可访问工作台和 API 文档。

## 快速开始

### 环境要求

- Python 3.11 或更高版本
- Windows PowerShell、macOS 或 Linux 终端
- 可选：TuShare Pro Token，用于全市场真实日线数据

### 安装

PowerShell：

```powershell
git clone https://github.com/zhang-haichao/axiom-quant.git
cd axiom-quant
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

macOS / Linux：

```bash
git clone https://github.com/zhang-haichao/axiom-quant.git
cd axiom-quant
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### 配置

配置项参考 [.env.example](.env.example)。应用直接读取系统环境变量，不会自动把 `.env` 文件加载到进程中。

当前 PowerShell 会话：

```powershell
$env:TUSHARE_TOKEN = "你的 TuShare Token"
$env:QTRADE_DATA_DIR = "data"
```

macOS / Linux：

```bash
export TUSHARE_TOKEN="你的 TuShare Token"
export QTRADE_DATA_DIR="data"
```

真实 Token 不得写入源码、前端、测试、日志、截图或 Git 历史。若曾经泄露，请先在 TuShare 侧轮换。

### 启动

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

打开：

- 工作台：<http://127.0.0.1:8000>
- OpenAPI 文档：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/api/health>

开发时启用热重载：

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 停止

前台运行时，在启动服务的终端按 `Ctrl+C`。

从另一个 PowerShell 停止前，先确认 8000 端口确实属于本项目，再只终止对应 PID：

```powershell
$listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 8000 -State Listen
$process = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
$process | Select-Object ProcessId, Name, CommandLine

# 确认 CommandLine 包含 uvicorn app.main:app 后再执行
Stop-Process -Id $listener.OwningProcess
```

不要按进程名批量停止所有 Python 进程。

## 数据中心

单个或少量标的可以直接在界面中批量下载。全市场同步使用脚本：

```powershell
python scripts\sync_tushare_universe.py --start 2024-08-10 --end 2026-08-10 --data-root data
```

同步器按交易日保存快照并支持断点复用。行情来自 TuShare `daily`；股票目录或交易日历受独立频率限制时，系统可用公开代码名称表或交易日表补齐元数据，并在 manifest 中记录实际来源，但不会用演示行情替代真实行情。

每个数据集展示：

- 股票、ETF 或指数的可读名称与代码；
- 日期范围、记录数、数据完整度和实际来源；
- 最新 OHLC、成交量、日涨跌与区间收益；
- 年化收益、年化波动率、最大回撤、区间高低点；
- K 线、收益曲线、波动与成交量可视化；
- CSV 与 JSON 下载。

## 策略与回测

内置策略包括：

- **双均线择时**：逐股执行；
- **多标的动量轮动**：整个股票池进入同一组合策略；
- **MACD 零轴 6/13/5**：`DIF = EMA(6) - EMA(13)`，`DEA = EMA(DIF, 5)`，`MACD = 2 × (DIF - DEA)`；MACD 大于 0 且空仓时买入，小于 0 且持仓时卖出。

信号使用当日收盘数据计算，并在下一根 K 线开盘撮合，避免同一根 K 线的前视偏差。用户策略保存在 `strategies/user/`，默认不进入 Git。

股票池模式：

1. 全部已下载股票；
2. 固定数量股票，按稳定代码顺序截取，便于复现实验；
3. 从数据中心选择的自选数据集。

批量报告的“盈利股票占比”为收益大于 0 的股票数除以成功回测股票数；零收益和无交易股票仍计入总样本，并单独统计。逐股明细保留股票名称、代码、收益率、交易胜率、最大回撤、交易数和数据来源。

## 项目结构

```text
app/
  main.py          FastAPI 入口与 HTTP API
  data.py          数据源、缓存、元数据与全市场同步
  strategy.py      策略加载、内置策略与用户策略
  backtest.py      事件驱动回测与批量统计
  worker.py        独立回测任务执行
  reports.py       JSON / HTML 报告
static/            无构建步骤的 Web 前端
scripts/           数据同步命令
tests/             API、数据、回测与 Worker 测试
```

运行数据默认写入 `data/`，包括 SQLite 数据库、行情、日志和报告；这些内容不会进入 Git。

## 验证

```powershell
python -m pytest -q
python -m compileall -q app tests scripts
node --check static\app.js
```

如果本机 Windows 的默认 Pytest 临时目录没有访问权限，可指定项目内临时目录：

```powershell
python -m pytest -q --basetemp .pytest_runtime_local
```

GitHub Actions 会在 Python 3.11 与 3.12 上执行同等验证。

## 路线图

- [x] 多数据源行情与来源标记
- [x] 可读的数据目录与单标的可视化
- [x] 策略库 CRUD 与导入
- [x] 全部、固定数量和自选股票池回测
- [x] 逐股与组合策略
- [x] 批量统计、逐股排名和 HTML 报告
- [ ] 复权因子与公司行为处理
- [ ] 基准对齐、行业归因与组合约束
- [ ] 参数扫描与实验对比
- [ ] Docker 与可重复部署

欢迎通过 [Issue](https://github.com/zhang-haichao/axiom-quant/issues) 讨论优先级。

## 贡献与安全

- 贡献流程：[CONTRIBUTING.md](CONTRIBUTING.md)
- 社区行为：[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- 漏洞报告：[SECURITY.md](SECURITY.md)

## 研究边界

公开数据接口可能限流、缺少分钟数据或发生字段变化。严肃研究还需要评估复权、历史成分股、退市样本、停牌、涨跌停、交易容量和幸存者偏差。

本项目仅用于软件工程与量化研究，不构成投资建议，不承诺数据完整性、策略有效性或任何收益。历史回测不代表未来表现。

## License

[MIT](LICENSE) © 2026 [zhang-haichao](https://github.com/zhang-haichao)
