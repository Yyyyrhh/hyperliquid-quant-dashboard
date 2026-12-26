# Hyperliquid 量化启动框架（Quant Starter）

[English](./README.md) | **简体中文**

一个开源、跨平台的量化交易工程脚手架，包含以下核心模块：

- **严格因果数据清洗（`data_hygiene.py`）**：高周期 K 线仅向后对齐（`merge_asof` 基于 `close_ts`）、断线缺口检测、滚动 MAD 收益率异常值裁剪，零未来函数。
- **解耦执行引擎骨架（`execution.py`）**：清晰的 `TargetPosition` → `OrderIntent` 调仓差异计算、无交易死区（避免小额调仓磨损手续费）、价差感知 Maker/Taker 路由，以及平方根市场冲击摩擦模型。
- **教学示例策略与离线回测（`demo_strategy.py`、`backtest_demo.py`）**：极简双均线 EMA 金叉/死叉示例，支持在自带异常尖峰与缺口的模拟 K 线上完全离线回测。
- **中英文热切换 Web 监控看板（`web_dashboard.py`、`web_ui/index.html`）**：FastAPI 监控面板，默认**英文**，内置**简体中文（`zh-CN`）**。点击顶部导航栏的 **`EN | 中文`** 按钮即可实时切换界面文案与后台日志语言，**无需重启任务**。
- **全平台一键部署模板**：`Dockerfile`、`docker-compose.yml`、`start.sh`（Linux/macOS）与 `start.bat`（Windows）。

> **免责声明**：本仓库仅用于量化工程学习、研究与架构参考，默认运行在 **Mock 模拟演示模式**，无需任何交易所 API 私钥，不构成任何投资建议。

---

## 目录结构

```text
hyperliquid-quant-starter/
├── config.py             # 共享配置、数据类与语言无关的运行时状态
├── i18n.py               # 热插拔多语言词典（en / zh-CN）
├── data_hygiene.py       # 因果 OHLCV 清洗与跨周期对齐
├── execution.py          # 解耦调仓 Diff、死区与摩擦成本模型
├── demo_strategy.py      # 极简 EMA 双均线教学示例
├── backtest_demo.py      # 离线演示回测脚本（含绩效指标）
├── web_dashboard.py      # FastAPI 看板后端（/api/state、/api/lang、控制接口）
├── web_ui/index.html     # 暗色风格监控看板（内置 EN | 中文 热切换）
├── run_demo.py           # 模拟行情循环 + Web 看板入口（默认端口 :8090）
├── Dockerfile
├── docker-compose.yml
├── start.sh              # Linux / macOS 一键启动脚本
├── start.bat             # Windows 一键启动脚本（CRLF ASCII）
├── requirements.txt
└── .env.example
```

---

## 快速开始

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

## 运行离线演示回测

```bash
source .venv/bin/activate   # Windows: .venv\Scripts\activate
python backtest_demo.py
```

---

## 语言热插拔实现原理

后台线程通过 `push_log_event(...)` 向 `RUNTIME_STATE["logs"]` 写入**语言无关的事件键**（`title_key`、`detail_key`、`params`）。当 `POST /api/lang` 在 `en` 与 `zh-CN` 之间切换时，`GET /api/state` 会立即按新语言重新渲染当前状态与历史日志——**零重启、不丢状态**。

---

## 更多服务（Open Core）

本开源仓库提供可复用的数据清洗、执行骨架、部署模板与监控看板，以及极简 EMA 示例策略。

- **定制交易所接口适配**（Hyperliquid / Binance / OKX / Bybit）、自定义策略开发或生产级监控面板开发：欢迎联系沟通。
- **完整私有版 V8 多因子量化引擎**（GitHub 私有仓库只读访问）：有需要可咨询获取。

---

## 开源协议

MIT — 详见 [LICENSE](./LICENSE)。
