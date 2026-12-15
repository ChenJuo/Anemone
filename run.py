#!/usr/bin/env python3
"""风信子A股量化平台 (Anemone) 本地调度器。
交易日 09:20-15:10 每 10 分钟运行引擎扫描, 并启动本地看板服务。
用法: python3 run.py [--no-web] [--once]
只监控观察, 不构成投资建议。
"""
import os, subprocess, sys, threading, time
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(BASE, "engine")
PORT = int(os.environ.get("ANEMONE_PORT", "8788"))
INTERVAL = int(os.environ.get("ANEMONE_INTERVAL_MIN", "10")) * 60


def in_trading_window(now=None):
    now = now or datetime.now()
    if now.weekday() >= 5:
        return False
    t = now.hour * 60 + now.minute
    return 9 * 60 + 20 <= t <= 15 * 60 + 10


def run_scan():
    try:
        out = subprocess.run([sys.executable, "scanner.py"], cwd=ENGINE,
                             capture_output=True, text=True, timeout=300)
        print(f"[{time.strftime('%H:%M:%S')}] scanner -> {out.stdout.strip()[:300]}")
        if out.returncode != 0:
            print(out.stderr[-500:])
    except Exception as e:
        print(f"scanner 失败: {e}")


def scheduler():
    last = 0
    while True:
        if in_trading_window() and time.time() - last >= INTERVAL:
            last = time.time()
            run_scan()
        time.sleep(20)


def web_server():
    os.chdir(BASE)
    print(f"风信子看板: http://localhost:{PORT}/web/")
    ThreadingHTTPServer(("0.0.0.0", PORT), SimpleHTTPRequestHandler).serve_forever()


if __name__ == "__main__":
    if "--once" in sys.argv:
        run_scan()
        sys.exit(0)
    if "--no-web" not in sys.argv:
        threading.Thread(target=web_server, daemon=True).start()
    print("风信子A股量化平台启动 (Ctrl+C 停止)。只监控观察, 不构成投资建议。")
    scheduler()
