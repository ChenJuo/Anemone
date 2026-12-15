#!/usr/bin/env python3
"""风信子A股量化平台 (Anemone) — 龙头战法信号扫描: 涨停池/跌停池/炸板池 -> 龙头评分/梯队/情绪周期。
数据源: 东方财富公开涨停池接口。只监控观察, 不构成投资建议。
评分依据(龙头战法调研):
- 连板高度(龙头地位) / 封板时间(越早越强, 10:30前为佳) / 封单占流通市值比(>3%极强,0.5%弱)
- 炸板次数(越少越稳) / 换手率分层(首板5-15%健康, 2-3板10-20%, >25%筹码不稳, 量化二板常>40%)
- 板块梯队(同行业涨停>=3家形成梯队, 龙头空间大)
"""
import json, os, urllib.request
from collections import Counter
from datetime import datetime, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
UT = "7eea3edcaed734bea9cbfc24409ed989"
HDR = {"User-Agent": "Mozilla/5.0"}


def fetch(pool, date, sort="fbt:asc"):
    url = (f"https://push2ex.eastmoney.com/{pool}?ut={UT}&dpt=wz.ztzt"
           f"&Pageindex=0&pagesize=300&sort={sort}&date={date}")
    req = urllib.request.Request(url, headers=HDR)
    with urllib.request.urlopen(req, timeout=20) as r:
        d = json.loads(r.read())
    return (d.get("data") or {}).get("pool") or []


def hithink_enrich(stocks, emotion):
    """同花顺官方API增强层: 涨停原因/热榜/龙虎榜/晋级统计。
    Key 从环境变量 HITHINK_API_KEY 读取(可选); 未配置或失败静默跳过,
    自动降级为东财主源。Key 绝不写进代码/仓库。"""
    key = os.environ.get("HITHINK_API_KEY", "").strip()
    if not key:
        emotion["source"] = "东财涨停池(未配置同花顺Key,增强层跳过)"
        return
    def call(path):
        req = urllib.request.Request(
            "https://fuyao.aicubes.cn" + path,
            headers={"X-api-key": key, "User-Agent": "anemone/1.0"})
        with urllib.request.urlopen(req, timeout=40) as r:
            d = json.loads(r.read())
        assert d.get("code") == 0, d.get("message")
        return d["data"]
    by_code = {s["code"]: s for s in stocks}
    pool = call("/api/a-share/special-data/limit-up-pool")
    for it in pool.get("item", []):
        s = by_code.get(it.get("ticker"))
        if s:
            s["reason"] = it.get("limit_up_reason")
            s["max_seal_yi"] = round((it.get("max_seal_money") or 0) / 1e8, 2)
    hot = call("/api/a-share/special-data/hot-stock-list")
    for it in hot.get("item", []):
        s = by_code.get(it.get("ticker"))
        if s:
            s["hot_rank"] = it.get("rank")
    lhb = call("/api/a-share/special-data/dragon-tiger-list")
    emotion["lhb_date"] = lhb.get("trade_date")
    for it in lhb.get("stock_items", []):
        s = by_code.get(it.get("ticker"))
        if s:
            s["lhb_net_yi"] = round((it.get("net_value") or 0) / 1e8, 2)
            s["lhb_org_net_yi"] = round((it.get("org_net_value") or 0) / 1e8, 2)
    stats = call("/api/a-share/special-data/limit-up-statistics")
    emotion["seal_rate"] = round((stats.get("seal_rate") or 0) * 100, 1)
    emotion["promotion"] = {b["board_level"]: b.get("promotion_rate")
                            for b in stats.get("page_boards", [])}
    emotion["source"] = "东财涨停池+同花顺官方增强"


def fmt_time(t):
    s = str(t).zfill(6)
    return f"{s[:2]}:{s[2:4]}:{s[4:]}"


def score_stock(s, sector_count):
    """龙头评分 0-100"""
    lbc = s.get("lbc", 1)                      # 连板数
    fbt = s.get("fbt", 150000)                 # 首次封板时间 HHMMSS
    fund = s.get("fund", 0)                    # 封单金额
    ltsz = s.get("ltsz", 1) or 1               # 流通市值
    hs = s.get("hs", 0)                        # 换手率%
    zbc = s.get("zbc", 0)                      # 炸板次数
    seal_pct = fund / ltsz * 100
    parts = {}
    parts["连板高度"] = min(lbc, 7) / 7 * 25
    parts["封板时间"] = 20 if fbt <= 93000 else 17 if fbt <= 100000 else 13 if fbt <= 103000 \
        else 9 if fbt <= 113000 else 5 if fbt <= 140000 else 2
    parts["封单强度"] = 20 if seal_pct >= 3 else 16 if seal_pct >= 1.5 else 11 if seal_pct >= 0.5 else 5
    parts["封板稳定"] = max(0, 10 - zbc * 2)
    if lbc == 1:
        parts["换手健康"] = 10 if 5 <= hs <= 15 else 7 if 3 <= hs <= 20 else 4
    elif lbc <= 3:
        parts["换手健康"] = 10 if 8 <= hs <= 20 else 6 if 5 <= hs <= 25 else 3
    else:
        parts["换手健康"] = 10 if 5 <= hs <= 18 else 6 if hs <= 25 else 3
    parts["板块梯队"] = 15 if sector_count >= 5 else 12 if sector_count >= 3 else 8 if sector_count == 2 else 4
    total = round(sum(parts.values()), 1)
    tags = []
    if lbc >= 4: tags.append("高位龙头")
    if fbt <= 93000 and zbc == 0: tags.append("一字/秒板")
    if seal_pct >= 3: tags.append("封单极强")
    if zbc >= 3: tags.append("反复炸板")
    if hs > 25: tags.append("换手过热")
    if hs < 3 and lbc > 1: tags.append("缩量加速")
    return total, {k: round(v, 1) for k, v in parts.items()}, round(seal_pct, 2), tags


def main():
    now = datetime.now()
    date = now.strftime("%Y%m%d")
    zt = fetch("getTopicZTPool", date)
    if not zt:  # 非交易日回退最近交易日
        for i in range(1, 8):
            d = (now - timedelta(days=i)).strftime("%Y%m%d")
            zt = fetch("getTopicZTPool", d)
            if zt:
                date = d
                break
    dt = fetch("getTopicDTPool", date, "fund:asc")
    zb = fetch("getTopicZBPool", date)
    sectors = Counter(s.get("hybk", "未知") for s in zt)
    stocks = []
    for s in zt:
        sc, parts, seal_pct, tags = score_stock(s, sectors[s.get("hybk", "未知")])
        stocks.append({
            "code": s["c"], "name": s["n"], "price": s["p"] / 1000,
            "pct": round(s.get("zdp", 0), 2), "lbc": s.get("lbc", 1),
            "first_seal": fmt_time(s.get("fbt", 0)), "last_seal": fmt_time(s.get("lbt", 0)),
            "seal_fund_yi": round(s.get("fund", 0) / 1e8, 2), "seal_pct": seal_pct,
            "turnover": round(s.get("hs", 0), 2), "amount_yi": round(s.get("amount", 0) / 1e8, 2),
            "float_cap_yi": round(s.get("ltsz", 0) / 1e8, 1), "breaks": s.get("zbc", 0),
            "sector": s.get("hybk", "未知"), "sector_zt": sectors[s.get("hybk", "未知")],
            "score": sc, "parts": parts, "tags": tags,
            "zt_stat": s.get("zttj"),
        })
    stocks.sort(key=lambda x: -x["score"])
    ladder = {}
    for s in stocks:
        ladder.setdefault(s["lbc"], []).append(s["name"])
    max_lbc = max((s["lbc"] for s in stocks), default=0)
    break_rate = round(len(zb) / (len(zt) + len(zb)) * 100, 1) if zt or zb else 0
    # 情绪周期判定
    if len(zt) >= 80 and max_lbc >= 5 and break_rate < 25:
        cycle = "高潮期"
    elif len(zt) >= 50 and max_lbc >= 4:
        cycle = "发酵期"
    elif len(zt) >= 30:
        cycle = "启动期"
    elif len(dt) > len(zt):
        cycle = "冰点期"
    else:
        cycle = "退潮期"
    out = {
        "time": now.strftime("%Y-%m-%d %H:%M:%S"), "trade_date": date,
        "emotion": {"zt_count": len(zt), "dt_count": len(dt), "zb_count": len(zb),
                    "break_rate": break_rate, "max_lbc": max_lbc, "cycle": cycle,
                    "ladder": {str(k): v for k, v in sorted(ladder.items(), reverse=True)}},
        "sectors": [{"name": k, "zt": v} for k, v in sectors.most_common(15)],
        "leaders": stocks[:30], "all_zt": stocks,
        "dt_pool": [{"code": s["c"], "name": s["n"], "pct": round(s.get("zdp", 0), 2),
                     "turnover": round(s.get("hs", 0), 2), "sector": s.get("hybk", "")} for s in dt[:20]],
        "zb_pool": [{"code": s["c"], "name": s["n"], "pct": round(s.get("zdp", 0), 2),
                     "breaks": s.get("zbc", 0), "sector": s.get("hybk", "")} for s in zb[:20]],
    }
    try:
        hithink_enrich(stocks, out["emotion"])
    except Exception as e:
        out["emotion"]["source"] = f"东财涨停池(同花顺增强失败:{type(e).__name__})"
    # 事件: 与上次对比新晋高分/最高板变化
    prev_path = os.path.join(BASE, "signals.json")
    events = []
    if os.path.exists(prev_path):
        try:
            prev = json.load(open(prev_path))
            prev_codes = {s["code"] for s in prev.get("leaders", []) if s["score"] >= 70}
            for s in stocks:
                if s["score"] >= 70 and s["code"] not in prev_codes:
                    events.append(f"龙头信号 {s['name']}({s['code']}) {s['lbc']}连板 评分{s['score']} {s['sector']}")
        except Exception:
            pass
    out["events"] = events[:5]
    json.dump(out, open(prev_path, "w"), ensure_ascii=False, indent=1)
    print(json.dumps({"date": date, "zt": len(zt), "dt": len(dt), "zb": len(zb),
                      "cycle": cycle, "max_lbc": max_lbc, "events": events,
                      "top": [(s["name"], s["lbc"], s["score"]) for s in stocks[:5]]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
