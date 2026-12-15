# 风信子部署文档

## 环境要求

- Python 3.10 及以上，仅使用标准库，无需 pip 安装任何依赖
- 网络可访问东方财富公开接口（push2ex.eastmoney.com）；启用同花顺增强还需访问 fuyao.aicubes.cn

## 快速开始

```bash
git clone https://github.com/ChenJuo/Anemone.git
cd Anemone
python3 run.py --once     # 单次扫描，生成 engine/signals.json
python3 run.py            # 常驻调度 + 看板 http://localhost:8788/web/
```

## 运行模式

| 命令 | 说明 |
|---|---|
| `python3 run.py` | 交易日 09:20–15:10 每 10 分钟扫描，并启动本地看板 |
| `python3 run.py --once` | 只扫一轮后退出（适合 cron / 任务计划调用） |
| `python3 run.py --no-web` | 只调度扫描，不开看板 |
| `python3 engine/scanner.py` | 直接运行引擎，输出 JSON 摘要到 stdout |

非交易日或非交易时段调度器自动静默等待；引擎单次运行时非交易日回退最近交易日数据。

## 配置

全部通过环境变量，密钥不落文件：

| 变量 | 默认 | 说明 |
|---|---|---|
| `HITHINK_API_KEY` | 空 | 同花顺开放 API Key（可选）。在 fuyao.aicubes.cn/admin 领取；未配置自动降级东财主源 |
| `ANEMONE_PORT` | 8788 | 本地看板端口 |
| `ANEMONE_INTERVAL_MIN` | 10 | 扫描间隔（分钟） |

```bash
export HITHINK_API_KEY="你的Key"
python3 run.py
```

⚠️ 不要把 Key 写进代码、README 或提交到 Git 仓库。

## Docker 部署

```bash
docker build -t anemone .
docker run -d -p 8788:8788 -e HITHINK_API_KEY="你的Key" --name anemone anemone
```

容器内时区默认 UTC；如需按北京时间判定交易时段，加 `-e TZ=Asia/Shanghai`。

## 输出数据

`engine/signals.json` 结构：

- `time` / `trade_date`：扫描时间与交易日
- `emotion`：涨停/跌停/炸板家数、炸板率、最高连板、情绪周期、连板梯队，及同花顺增强的封板率/晋级率/龙虎榜日期
- `sectors`：板块梯队 Top 15
- `leaders`：龙头评分 Top 30（含分项得分、标签、增强字段）
- `all_zt`：全部涨停股
- `dt_pool` / `zb_pool`：跌停池 / 炸板池（各 Top 20）
- `events`：本轮新晋 ≥70 分龙头信号

## 常见问题

- **看板空白**：先跑 `python3 run.py --once` 生成 `engine/signals.json`，并通过 http 服务访问（不要用 file:// 打开，看板需 fetch 数据文件）。
- **增强字段缺失**：未配置 `HITHINK_API_KEY` 或接口失败时自动降级，`emotion.source` 会注明原因。
- **非交易时段无新数据**：调度器只在交易日 09:20–15:10 扫描，属预期行为。

只监控观察，不构成投资建议。
