# 量化回测系统 架构文档

> 系统定位：**行情拉取 → 策略选股 → 回测验证 → 模拟交易** 的完整量化研究平台。
> Django 单体架构 + Celery 异步任务 + Parquet 本地行情缓存，多数据源自动切换。

---

## 一、技术栈

| 层次 | 工具 | 作用 |
|---|---|---|
| 后端框架 | Django 5.x | MVC 主框架（模板 / ORM / Admin / 信号） |
| 异步任务 | Celery + Redis | Beat 定时调度 + Worker 执行后台任务（拉行情、选股、回测） |
| 数据库 | PostgreSQL 13 | 关系型主库（生产）；开发期可用 SQLite |
| 行情缓存 | Parquet 文件 | 列式存储，`media/kline/**/*.parquet`，读行情极快 |
| 行情源 | AKShare / BaoStock / Tushare / CCXT | 5 个适配器统一封装，A 股走新浪/东财，加密走 CCXT |
| 前端 | Bootstrap 5 + ECharts + 原生 JS | 无前端框架，服务端渲染 + AJAX 局部刷新 |
| 部署 | Docker Compose（6 容器） | db / redis / web(gunicorn) / celery(beat+worker) / market-monitor / nginx |
| Web 服务器 | Gunicorn + Nginx | Gunicorn 跑 Django，Nginx 反代 + 静态文件 |
| Python 生态 | pandas / numpy / 内置 indicators | MA / MACD / RSI 等指标计算（无 TA-Lib 也行） |

---

## 二、整体架构图

```
┌─────────────────────────────────────────────────────────────────┐
│                        Nginx (80)                                │
│   反代 /static → 静态文件  ;  / → gunicorn                      │
└─────────────────────────┬───────────────────────────────────────┘
                          │ HTTP
┌─────────────────────────▼───────────────────────────────────────┐
│                 Django (Gunicorn 4 workers)                      │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌────────────────┐  │
│  │ 模板渲染  │  │ AJAX API  │  │ 权限中间件│  │ 信号/审计      │  │
│  └──────────┘  └──────────┘  └──────────┘  └────────────────┘  │
└──────────┬──────────┬──────────────────┬────────────────────────┘
           │          │                  │
   DB ORM   │   Redis  │   Parquet Cache │
  (PG 13)   │  (队列)  │  (行情文件)     │
           │          │                  │
┌──────────▼──────────▼──────────────────▼────────────────────────┐
│              Celery Beat + Worker (单并发)                        │
│                                                                  │
│  定时触发（crontab 规则）：                                        │
│   • 每月1号 08:30  sync_stock_profiles    → 行业画像刷新          │
│   • 每日收盘 16:30  refresh_after_market  → 增量拉行情            │
│   • 每日 17:00      generate_daily_pool   → 选股池生成            │
│   • 每周六 09:00    long_term_screen      → 长周期池筛选          │
│   • 每日 09:30/15:00 bias_rebalance       → 偏度策略再平衡        │
│                                                                  │
│  Beat 用 MemoryScheduler（内存调度，不持久化），                    │
│  外层 while true 守护循环秒退自动重启                               │
└──────────┬──────────────────────────────────────────────────────┘
           │ 联网
    ┌──────┴──────┬───────────────┬──────────┐
    ▼             ▼               ▼          ▼
 新浪/东财     BaoStock        Tushare     CCXT
 (HTTP 443)   (TCP 10030)    (HTTP 443)  (加密)
```

---

## 三、核心数据流

### 3.1 K 线查看链路

```
用户打开 K线图查看
    ↓
前端请求 GET /api/data/kline/?symbol_id=X&adjust=qfq
    ↓
后端 cache.load_or_fetch()
    ↓
本地有 Parquet 缓存？ ──是──→ pipeline 清洗 → serializers 转 JSON → 返回
    │
    否
    ↓
按 source 调具体 Adapter（akshare/tushare/...）
    ↓
pipeline 校验 OHLC（high ≥ low、量额非负）+ 去停牌行
    ↓
写 Parquet（追加增量行）+ 更新 KlineCacheIndex.end_date
    ↓
返回 JSON → 前端 ECharts 渲染 candlestick
```

### 3.2 行情拉取容错设计

多适配器分层：**新浪（主力）→ 东财（兜底）→ BaoStock（指数）→ Tushare（指数回退）**

- **请求节流**：批量拉 800 只股票时 150ms 间隔 + 连续失败退避 500ms，防止被东财封 IP
- **浏览器 UA 补丁**：requests 默认 UA 被东财直接断连，全局替换成 Chrome UA
- **超时兜底**：所有 HTTP 请求强制 `(5, 12)` 超时，避免单只卡 30s 把 worker 占死

### 3.3 选股 → 回测 → 交易 全链路

```
行情拉取（data_source）→ 缓存（Parquet）
        ↓
选股扫描（stock_filter）→ 每日选股池（daily_pool）
        ↓
回测验证（backtest_engine）→ 策略迭代（strategy_manage）
        ↓
价值/偏度池（long_term_pool / bias_pool）→ 模拟交易（mock_trading）
        ↓
收益报告（report_visual）
```

---

## 四、功能模块（11 个 Django App）

| App | 功能 | 关键服务 |
|---|---|---|
| **accounts** | 用户注册/登录/权限 + 登录审计 | `signals.py` 写 `UserAuthLog` |
| **data_source** | ⭐ 行情数据源：标的库管理、K 线拉取、Parquet 缓存 | `cache.py`（增量合并）、`adapters/`（5 个适配器）、`pipeline.py`（清洗）、`serializers.py`（JSON 化） |
| **strategy_manage** | 策略管理：自定义技术指标、策略模板、沙箱编辑 | `indicators.py`（MA/MACD/RSI 等）、`sandbox.py`（安全执行用户代码）、`templates_registry.py` |
| **stock_filter** | ⭐ 选股器：按技术形态（MA 金叉、箱体、趋势）扫描全市场 | `ma_cross_filter.py`、`box_detector.py`、`market_regime.py`（大盘环境判断）、`rule_registry.py`（规则插件化） |
| **daily_pool** | ⭐ 每日选股池：选股后生成候选清单、板块分类（4 池）、Top Pick | `generator.py`、`sectors.py`（行业 → 4 池映射）、`top_pick.py`、`automation.py` |
| **backtest_engine** | ⭐ 回测引擎：历史行情回放交易策略，输出收益率/Sharpe/最大回撤等指标 | `engine.py`、`broker.py`（撮合模拟）、`metrics.py`、`grid_search.py`（参数网格）、`signal_generator.py` |
| **long_term_pool** | 长周期价值投资池：基本面筛选（PE/PB/ROE）+ 定期再平衡 | `screener.py`、`fundamentals.py`、`rebalancer.py` |
| **bias_pool** | 偏度策略池：按统计偏度做因子选股 + 仓位再平衡 | `bias_engine.py`、`rebalancer.py` |
| **mock_trading** | ⭐ 模拟交易：虚拟账户 + 实时行情驱动 + 风控 + 收益回测 | `broker.py`、`market_monitor.py`（盘中实时撮合）、`risk.py`、`accounts.py` |
| **report_visual** | 报告导出：回测结果导出 HTML / PDF / CSV | `aggregator.py`、`exporters/`（3 种格式） |
| **system_setting** | 系统配置：日志查看、缓存管理、认证日志 | `log_reader.py`、`cache_service.py`、`config_service.py` |

### 页面清单（侧边栏导航）

| 页面 | 对应 App |
|---|---|
| 仪表盘首页（沪深 300 概览 + MA 指标） | `dashboard.html` |
| 标的库管理 | data_source |
| K 线图查看 | data_source |
| 数据拉取 / 缓存管理 | data_source |
| 策略管理 | strategy_manage |
| 选股策略详情 | stock_filter |
| 每日选股池（列表 + 入选清单） | daily_pool |
| 长周期价值池 | long_term_pool |
| 偏度策略池 | bias_pool |
| 回测任务列表 + 新建回测 + 回测报告 | backtest_engine |
| 模拟交易仪表盘 | mock_trading |
| 报告导出 | report_visual |
| 系统设置（配置 / 日志 / 认证日志） | system_setting |

---

## 五、部署结构

### 5.1 Docker Compose 6 容器

```
services:
  db:           PostgreSQL 13         端口 127.0.0.1:5432（生产）
  redis:        Redis 7-alpine        内部队列
  web:          Gunicorn + Django     4 workers，8000 端口
  celery:       Beat + Worker         Beat 调度 + 单并发 Worker 执行
  market-monitor: 独立进程             盘中实时行情监控（supervisor 守护）
  nginx:        反代 + 静态文件        对外 80 端口
```

### 5.2 关键定时任务（Celery Beat crontab）

| 任务 | 时间 | 说明 |
|---|---|---|
| `sync_stock_profiles` | 每月 1 号 08:30 | 刷新股票行业画像（申万一级 5223 条） |
| `refresh_after_market_close` | 每日 16:30 | 收盘后增量拉取当日行情（节流 150ms） |
| `generate_daily_pool` | 每日 17:00 | 基于最新行情跑选股策略，生成当日候选池 |
| `long_term_screen` | 每周六 09:00 | 长周期价值投资池基本面筛选 |
| `bias_rebalance` | 每日 09:30 / 15:00 | 偏度策略仓位再平衡 |

### 5.3 本地开发

```bash
# 数据库（生产 PG 13，开发可用 SQLite）
docker-compose up db redis

# Django
python manage.py migrate
python manage.py runserver 0.0.0.0:8000

# Celery Beat + Worker（两个终端）
python -m celery -A config beat -l info
python -m celery -A config worker -l info --concurrency=1
```

---

## 六、板块分类规则

按 `StockProfile.industry`（证监会行业名）关键字匹配，4 个板块：

| 板块 | 覆盖行业关键字 |
|---|---|
| 银行红利池 | 银行 / 保险 / 证券 / 多元金融 |
| 消费池 | 食品饮料 / 家电 / 汽车 / 医药生物 / 商贸 / 社会服务 / 农林牧渔 |
| 科技成长池 | 电子 / 计算机 / 通信 / 传媒 / 机械设备 / 汽车零部件 |
| 周期资源池 | 有色金属 / 煤炭 / 石油石化 / 钢铁 / 化工 / 建材 / 房地产 / 建筑装饰 |

手工覆盖入口：每日选股 → 入选清单 → 勾选股票 → 批量设置板块（存入 `StockSectorOverride`）。
