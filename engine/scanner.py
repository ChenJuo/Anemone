#!/usr/bin/env python3
"""风信子A股量化平台 (Anemone) — 龙头战法信号扫描: 涨停池/跌停池/炸板池 -> 龙头评分/梯队/情绪周期。
数据源: 东方财富公开涨停池接口。只监控观察, 不构成投资建议。
评分依据(龙头战法调研):
- 连板高度(龙头地位) / 封板时间(越早越强, 10:30前为佳) / 封单占流通市值比(>3%极强,0.5%弱)
- 炸板次数(越少越稳) / 换手率分层(首板5-15%健康, 2-3板10-20%, >25%筹码不稳, 量化二板常>40%)
- 板块梯队(同行业涨停>=3家形成梯队, 龙头空间大)
"""
import json, os, re, time, urllib.request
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


def hithink_enrich(stocks, emotion, extra=None):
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
    if extra is not None:  # 保存同花顺热榜全量Top30(观察用)
        extra["hot_list"] = [
            {"rank": it.get("rank"), "code": it.get("ticker"),
             "name": it.get("name"),
             "heat": int(it["heat"]) if str(it.get("heat", "")).isdigit()
                     else it.get("heat")}
            for it in hot.get("item", [])[:30]]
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


INDEX_SECIDS = [("1.000001", "000001"), ("0.399001", "399001"),
                ("0.399006", "399006"), ("1.000688", "000688"),
                ("0.899050", "899050"), ("1.000300", "000300")]


def fetch_indices():
    """东财push2实时指数; 失败降级空列表+说明, 不编造。"""
    secids = ",".join(s for s, _ in INDEX_SECIDS)
    d, last_err = None, None
    for host in ("push2.eastmoney.com", "82.push2.eastmoney.com",
                 "push2.eastmoney.com"):
        url = (f"https://{host}/api/qt/ulist.np/get?ut={UT}&fltt=2"
               f"&secids={secids}&fields=f2,f3,f4,f12,f14")
        try:
            req = urllib.request.Request(
                url, headers={**HDR,
                              "Referer": "https://quote.eastmoney.com/"})
            with urllib.request.urlopen(req, timeout=15) as r:
                d = json.loads(r.read())
            break
        except Exception as e:  # 主站间歇断连, 换备用节点重试
            last_err = e
            time.sleep(2)
    try:
        if d is None:
            raise last_err
        diff = {x.get("f12"): x for x in (d.get("data") or {}).get("diff") or []}
        out = []
        for _, code in INDEX_SECIDS:
            x = diff.get(code)
            if x and isinstance(x.get("f2"), (int, float)):
                out.append({"name": x.get("f14"), "code": code,
                            "price": x["f2"], "pct": x.get("f3"),
                            "change": x.get("f4")})
        if not out:
            return [], "指数接口返回为空,本轮无指数数据"
        return out, None
    except Exception as e:
        return [], f"指数接口不可用({type(e).__name__}),本轮无指数数据"


def split_reason(reason):
    if not reason:
        return []
    return [t.strip() for t in re.split(r"[+＋、/，,;；|]", str(reason))
            if len(t.strip()) >= 2]


def hot_topics_of(stocks):
    """热点题材聚合: 涨停原因关键词拆分计数Top15。"""
    count, codes = Counter(), {}
    for s in stocks:
        for t in set(split_reason(s.get("reason"))):
            count[t] += 1
            codes.setdefault(t, [])
            if s["code"] not in codes[t] and len(codes[t]) < 5:
                codes[t].append(s["code"])
    return ([{"topic": t, "count": c, "codes": codes[t]}
             for t, c in count.most_common(15)], count)


# 信号评分指数权重(研究模型,未验证收益): 技术面60% + 消息面25% + 资金面15%
# 技术面=龙头评分score映射; 消息面=涨停原因/题材热度/热榜排名;
# 资金面=龙虎榜净买/封单强度。无增强数据时消息/资金面取中性分。
SIGNAL_WEIGHTS = {"技术": 0.60, "消息": 0.25, "资金": 0.15}


def compute_signal(stocks, topic_count):
    for s in stocks:
        tech = s["score"]
        topics = split_reason(s.get("reason"))
        has_reason, hot_rank = bool(topics), s.get("hot_rank")
        if not has_reason and not hot_rank:
            msg = 50.0  # 无增强数据: 消息面中性分
        else:
            msg = 40.0
            if has_reason:
                msg += 20
                heat = max((topic_count.get(t, 0) for t in topics), default=0)
                msg += min(heat, 10) / 10 * 20
            if hot_rank:
                msg += 20 if hot_rank <= 10 else 15 if hot_rank <= 30 \
                    else 8 if hot_rank <= 100 else 3
            msg = min(msg, 100.0)
        seal = s.get("seal_pct", 0)
        fund = 60 if seal >= 3 else 50 if seal >= 1.5 else 38 if seal >= 0.5 else 25
        lhb = s.get("lhb_net_yi")
        if lhb is None:
            fund += 20  # 无龙虎榜数据: 该项中性分(满分40取半)
        elif lhb >= 0:
            fund += min(lhb, 2) / 2 * 40
        else:
            fund += max(lhb, -2) / 2 * 20
        fund = max(0.0, min(fund, 100.0))
        parts = {"技术": round(tech * SIGNAL_WEIGHTS["技术"], 1),
                 "消息": round(msg * SIGNAL_WEIGHTS["消息"], 1),
                 "资金": round(fund * SIGNAL_WEIGHTS["资金"], 1)}
        s["signal_parts"] = parts
        s["signal_score"] = round(sum(parts.values()), 1)
        covered = sum([has_reason, bool(hot_rank), lhb is not None])
        s["data_completeness"] = ("完整" if covered == 3 else
                                  "部分" if covered else "无增强(中性分)")


def build_pools(stocks, prev_pools, prev_signal, now_str):
    """观察池分层(研究模型,未验证收益,仅监控观察)。"""
    def item(s, risk):
        prev_same = (prev_pools.get(pool_name) or {}).get(s["code"]) or {}
        prev_sig = prev_signal.get(s["code"])
        return {"code": s["code"], "name": s["name"], "lbc": s["lbc"],
                "score": s["score"], "signal_score": s["signal_score"],
                "sector": s["sector"], "reason": s.get("reason"),
                "in_time": prev_same.get("in_time") or now_str,
                "score_delta": (round(s["signal_score"] - prev_sig, 1)
                                if prev_sig is not None else None),
                "risk_note": risk}
    pools = {}
    strong = [s for s in stocks
              if s["signal_score"] >= 75 or s["score"] >= 70]
    strong_codes = {s["code"] for s in strong}
    watch = [s for s in stocks if 60 <= s["signal_score"] < 75
             and s["code"] not in strong_codes]
    ambush = [s for s in stocks if s["code"] not in strong_codes
              and 1 <= s["lbc"] <= 2 and s["first_seal"] <= "10:00:00"
              and s["seal_pct"] >= 1.5 and s["sector_zt"] >= 3
              and 3 <= s["turnover"] <= 20 and s["breaks"] <= 1]
    for pool_name, members, risk in [
            ("strong", strong, "强势层观察:注意炸板与次日溢价衰减风险"),
            ("watch", watch, "观察层:信号评分指数中段,等待确认"),
            ("ambush", ambush,
             "龙头预埋伏候选:预埋伏失败率天然高,仅观察验证")]:
        members.sort(key=lambda x: -x["signal_score"])
        pools[pool_name] = [item(s, risk) for s in members]
    return pools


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
    extra = {}
    try:
        hithink_enrich(stocks, out["emotion"], extra)
    except Exception as e:
        out["emotion"]["source"] = f"东财涨停池(同花顺增强失败:{type(e).__name__})"
    # 指数/热点题材/热榜/资讯(资讯接口实测不可用,以涨停原因+热榜聚合替代,不编造)
    out["indices"], indices_note = fetch_indices()
    if indices_note:
        out["indices_note"] = indices_note
    out["hot_topics"], topic_count = hot_topics_of(stocks)
    out["hot_list"] = extra.get("hot_list", [])
    out["news"] = []
    out["news_note"] = "同花顺资讯接口不可用,以涨停原因+热榜聚合替代"
    # 信号评分指数(研究模型,未验证收益,仅监控观察,不构成投资建议)
    compute_signal(stocks, topic_count)
    out["signal_index"] = {"weights": SIGNAL_WEIGHTS,
                           "note": "研究模型未验证收益,仅监控观察"}
    # 上一轮对比: 观察池in_time/score_delta与事件
    prev_path = os.path.join(BASE, "signals.json")
    prev, prev_pools, prev_signal = {}, {}, {}
    if os.path.exists(prev_path):
        try:
            prev = json.load(open(prev_path))
            for pname, members in (prev.get("pools") or {}).items():
                prev_pools[pname] = {m["code"]: m for m in members}
            prev_signal = {s["code"]: s["signal_score"]
                           for s in prev.get("all_zt", [])
                           if s.get("signal_score") is not None}
        except Exception:
            prev = {}
    out["pools"] = build_pools(stocks, prev_pools, prev_signal,
                               out["time"])
    # 事件: 新晋strong/信号评分指数跳变/最高连板变化/预埋伏候选新晋
    events = []
    if prev:
        prev_max = (prev.get("emotion") or {}).get("max_lbc")
        if prev_max is not None and prev_max != max_lbc:
            events.append(f"最高连板变化 {prev_max}板->{max_lbc}板")
        if "strong" in prev_pools:
            prev_strong = set(prev_pools["strong"])
        else:  # 旧版无观察池: 以旧高分名单为代理,避免首轮误报
            prev_strong = {s["code"] for s in prev.get("leaders", [])
                           if s.get("score", 0) >= 70}
        for m in out["pools"]["strong"]:
            if m["code"] not in prev_strong:
                events.append(
                    f"观察池强势层新晋 {m['name']}({m['code']}) {m['lbc']}连板 "
                    f"信号评分指数{m['signal_score']} {m['sector']}")
        for s in stocks:
            old = prev_signal.get(s["code"])
            if old is not None and abs(s["signal_score"] - old) >= 10:
                events.append(
                    f"信号评分指数跳变 {s['name']}({s['code']}) "
                    f"{old}->{s['signal_score']}")
        if "ambush" in prev_pools:
            prev_ambush = set(prev_pools["ambush"])
            for m in out["pools"]["ambush"]:
                if m["code"] not in prev_ambush:
                    events.append(
                        f"龙头预埋伏候选新晋 {m['name']}({m['code']}) "
                        f"{m['lbc']}连板 {m['sector']}"
                        f"(预埋伏失败率天然高,仅观察)")
    out["events"] = events[:8]
    out["model_note"] = "研究模型未验证收益,仅监控观察,不构成投资建议"
    json.dump(out, open(prev_path, "w"), ensure_ascii=False, indent=1)
    print(json.dumps({"date": date, "zt": len(zt), "dt": len(dt), "zb": len(zb),
                      "cycle": cycle, "max_lbc": max_lbc, "events": out["events"],
                      "indices": [(i["name"], i["price"], i["pct"])
                                  for i in out["indices"]],
                      "hot_list": len(out["hot_list"]),
                      "hot_topics": [(t["topic"], t["count"])
                                     for t in out["hot_topics"][:5]],
                      "pools": {k: len(v) for k, v in out["pools"].items()},
                      "top": [(s["name"], s["lbc"], s["score"],
                               s["signal_score"]) for s in stocks[:5]]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
