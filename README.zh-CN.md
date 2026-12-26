# Hyperliquid 量化启动框架（Quant Starter）

[English](./README.md) | **简体中文**

一个开源、跨平台、**可插拔策略**的量化交易启动框架，包含以下核心模块：

- **即插即用策略接口（`strategy_base.py`）**：只需实现一个 `BaseStrategy.on_bars(bars, ctx)` 方法，返回 `dict[str, TargetPosition]` 与通用 `StrategySignal` 指标字典即可通过 `--strategy` 或 `STRATEGY_SPEC` 动态加载运行。
- **严格因果数据清洗（`data_hygiene.py`）**：高周期 K 线仅向后对齐（`merge_asof` 基于 `close_ts`）、断线缺口检测、滚动 MAD 收益率异常值裁剪，零未来函数。
- **解耦执行引擎骨架（`execution.py`）**：清晰的 `TargetPosition` → `OrderIntent` 调仓差异计算、无交易死区（避免小额调仓磨损手续费）、价差感知 Maker/Taker 路由，以及平方根市场冲击摩擦模型。
- **可插拔交易所适配层（`exchange_adapter.py`）**：通过 `ExchangeAdapter` 抽象隔离策略/执行引擎与交易所 IO。内置 `MockExchangeAdapter`（生成完整 OHLCV K 线，零私钥离线运行）与 `HyperliquidAdapterSkeleton`（预留 `hyperliquid-python-sdk` 实盘接入骨架）。
- **多币种离线回测器（`backtest_demo.py`）**：支持加载单币/多币 `.csv` 或 `.parquet` 文件/目录；不传 `--data` 时默认使用自带异常尖峰与缺口的模拟多币种 K 线。
- **中英文热切换 Web 监控看板（`web_dashboard.py`、`web_ui/index.html`）**：FastAPI 监控面板，默认**英文**，内置**简体中文（`zh-CN`）**。动态渲染任意策略的 `metrics` 指标，点击顶部 **`EN | 中文`** 即可实时热切换界面文案与后台日志语言，**无需重启任务**。
- **全平台一键部署模板**：`Dockerfile`、`docker-compose.yml`、`start.sh`（Linux/macOS）与 `start.bat`（Windows）。

> **免责声明**：本仓库仅用于量化工程学习、研究与架构参考，默认运行在 **Mock 模拟演示模式**，无需任何交易所 API 私钥，不构成任何投资建议。

---

## 目录结构

```text
hyperliquid-quant-starter/
├── config.py             # 共享配置、STRATEGY_SPEC、SYMBOLS 与运行时状态
├── i18n.py               # 热插拔多语言词典（en / zh-CN）
├── strategy_base.py      # 极简 BaseStrategy 接口 + 动态策略加载器
├── data_hygiene.py       # 因果 OHLCV 清洗与跨周期对齐
├── execution.py          # 解耦调仓 Diff、死区与摩擦成本模型
├── exchange_adapter.py   # ExchangeAdapter 抽象层、Mock 适配器与 Hyperliquid 骨架
├── demo_strategy.py      # 参考 EMA 双均线策略（继承 BaseStrategy）
├── backtest_demo.py      # 多币种因果回测器（支持 CSV/Parquet 或合成数据）
├── web_dashboard.py      # FastAPI 看板后端（/api/state、/api/lang、控制接口）
├── web_ui/index.html     # 暗色风格监控看板（通用 metrics 渲染 + EN | 中文 热切换）
├── run_demo.py           # 模拟行情循环 + Web 看板入口（默认端口 :8090）
├── Dockerfile
├── docker-compose.yml
├── start.sh              # Linux / macOS 一键启动脚本
├── start.bat             # Windows 一键启动脚本（CRLF ASCII）
├── requirements.txt
└── .env.example
```

---

## 1 分钟接入你自己的策略

新建任意 `.py` 文件（例如 `my_strategy.py`），继承 `BaseStrategy`：

```python
import pandas as pd
from execution import TargetPosition
from strategy_base import BaseStrategy, StrategyContext, StrategySignal


class MyRsiStrategy(BaseStrategy):
    def on_bars(
        self,
        bars: dict[str, pd.DataFrame],
        ctx: StrategyContext,
    ) -> tuple[dict[str, TargetPosition], dict[str, StrategySignal]]:
        targets, signals = {}, {}
        for coin, df in bars.items():
            # 传入的 DataFrame 包含完整 OHLCV 列：open_ts, close_ts, o, h, l, c, v（以及清洗后的 c_clean）
            close = df["c_clean"] if "c_clean" in df.columns else df["c"]
            delta = close.diff()
            gain = delta.clip(lower=0).rolling(14).mean()
            loss = (-delta.clip(upper=0)).rolling(14).mean().replace(0, 1e-9)
            rsi = float((100 - 100 / (1 + gain / loss)).iloc[-1])

            direction = 1 if rsi < 30 else (-1 if rsi > 70 else 0)
            weight = direction * 0.20
            px = ctx.prices.get(coin, float(df["c"].iloc[-1]))

            signals[coin] = StrategySignal(
                coin=coin,
                direction=direction,
                target_weight=weight,
                price=px,
                metrics={"rsi14": round(rsi, 2)},
            )
            if direction != 0 and ctx.equity > 0 and px > 0:
                targets[coin] = TargetPosition(coin=coin, target_size=(ctx.equity * weight) / px)

        return targets, signals
```

直接挂载到**实时模拟看板**：

```bash
python run_demo.py --strategy my_strategy.py:MyRsiStrategy --symbols BTC,ETH,SOL

# 也可以在 .env 中设置 STRATEGY_SPEC=my_strategy.py:MyRsiStrategy
```

`load_strategy()` 支持以下写法：`module:Class`、`module`（模块内只有一个策略子类时自动识别）、`path/to/file.py:Class` 与 `path/to/file.py`。

---

## 多币种回测（支持 CSV / Parquet / 合成数据）

```bash
# 默认：离线多币种合成数据回测
python backtest_demo.py

# 单个 CSV / Parquet 文件（若含 symbol 或 coin 列会自动拆分多币种）
python backtest_demo.py --strategy my_strategy.py:MyRsiStrategy --data ./data/btc_1h.csv

# 目录模式：读取 <SYMBOL>.csv / <SYMBOL>.parquet
python backtest_demo.py --strategy my_strategy.py:MyRsiStrategy --data ./data/ohlcv_dir --symbols BTC,ETH,SOL
```

输入列要求：`open_ts`（可选）、`close_ts`（或 `date`）、`o`/`open`、`h`/`high`、`l`/`low`、`c`/`close`、`v`/`volume`。
回测严格在当前 K 线仅使用上一根已收盘 K 线调用 `strategy.on_bars(...)`（零未来函数），并滚动计算实际波动率用于冲击成本估算。

---

## 接入实盘交易所（`exchange_adapter.py`）

`ExecutionEngine` 只产出 `OrderIntent` 调仓意图，不直接发单。若要接入 Hyperliquid 实盘：

1. 安装可选依赖：
   ```bash
   pip install hyperliquid-python-sdk eth-account
   ```
2. 在 [exchange_adapter.py](exchange_adapter.py) 的 `HyperliquidAdapterSkeleton` 中补全以下方法：
   - 行情与账户：`fetch_ohlcv`、`fetch_bbo`、`fetch_account_state`
   - 执行与风控：`execute_intents`、`cancel_all`、`reconcile`
3. 在运行循环中将 `MockExchangeAdapter` 替换为你的实盘适配器实例即可。

---

## 快速开始（Mock 演示 + 看板）

### 方式一：Docker Compose（推荐）

```bash
cp .env.example .env
docker compose up -d --build
```

### 方式二：Linux / macOS

```bash
chmod +x start.sh
./start.sh
```

### 方式三：Windows

直接双击运行 `start.bat`（需预先安装 Python 3.10+ 并勾选 `Add Python to PATH`）。

启动后在浏览器访问：**http://127.0.0.1:8090**

- 随时点击顶部 **`EN` / `中文`**，即可在不重启进程的情况下热切换前端界面与后台状态/日志语言；
- 在密码框中输入 `.env` 里的 `WEB_DASHBOARD_TOKEN`（默认 `CHANGE_ME_DEMO_TOKEN`），可测试暂停/恢复与模拟平仓。

---

## 语言热插拔实现原理

后台线程通过 `push_log_event(...)` 向 `RUNTIME_STATE["logs"]` 写入**语言无关的事件键**（`title_key`、`detail_key`、`params`）。当 `POST /api/lang` 在 `en` 与 `zh-CN` 之间切换时，`GET /api/state` 会立即按新语言重新渲染当前状态与历史日志——**零重启、不丢状态**。

---

## 更多服务（Open Core）

本开源仓库提供可插拔策略接口、因果数据清洗、执行骨架、交易所适配层、部署模板与监控看板。

- **定制交易所接口适配**（Hyperliquid / Binance / OKX / Bybit）、自定义策略开发或生产级监控面板开发：欢迎联系沟通。
- **完整私有版 V8 多因子量化引擎**（GitHub 私有仓库只读访问）：有需要可咨询获取。

---

## 开源协议

MIT — 详见 [LICENSE](./LICENSE)。
