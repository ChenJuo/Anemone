#!/bin/bash
# 同步运行中引擎代码到风信子A股量化平台(Anemone)项目并推送 GitHub (有变化才推)
# 只拷贝代码文件, 不拷贝 signals.json 等运行数据与任何密钥/配置。
set -e
SRC=~/workspace/ashare-desk
DST=~/workspace/anemone/engine
cp "$SRC/scanner.py" "$DST/scanner.py"
# 开源版转换: 本地版同花顺增强层经安全存储 helper 取数, 开源版改为环境变量
# HITHINK_API_KEY 直连; 转换锚点找不到立即中止, 绝不把本地版原样推送。
python3 - "$DST/scanner.py" <<'PYEOF'
import sys
p = sys.argv[1]
s = open(p, encoding="utf-8").read()
pairs = [
    ('"""A股龙头战法信号扫描:',
     '"""风信子A股量化平台 (Anemone) — 龙头战法信号扫描:'),
    ('''    """同花顺官方API增强层(2026-12-15接入): 涨停原因/热榜/龙虎榜/晋级统计。
    失败静默跳过, 东财主源不受影响。Key经安全存储代理, 不落文件。"""
    import subprocess
    helper = os.path.expanduser(
        "~/workspace/custom-connectors/custom.hithink-finance/bin/ht.py")''',
     '''    """同花顺官方API增强层: 涨停原因/热榜/龙虎榜/晋级统计。
    Key 从环境变量 HITHINK_API_KEY 读取(可选); 未配置或失败静默跳过,
    自动降级为东财主源。Key 绝不写进代码/仓库。"""
    key = os.environ.get("HITHINK_API_KEY", "").strip()
    if not key:
        emotion["source"] = "东财涨停池(未配置同花顺Key,增强层跳过)"
        return'''),
    ('''        r = subprocess.run(["python3", helper, "get", path],
                           capture_output=True, text=True, timeout=40)
        d = json.loads(r.stdout)''',
     '''        req = urllib.request.Request(
            "https://fuyao.aicubes.cn" + path,
            headers={"X-api-key": key, "User-Agent": "anemone/1.0"})
        with urllib.request.urlopen(req, timeout=40) as r:
            d = json.loads(r.read())'''),
]
for old, new in pairs:
    if old in s:
        s = s.replace(old, new, 1)
    elif new not in s:
        sys.exit("sync transform anchor missing, abort: " + old[:40])
open(p, "w", encoding="utf-8").write(s)
print("transform ok")
PYEOF
cd ~/workspace/anemone
if [ -z "$(git status --porcelain)" ]; then
  echo "NO_CHANGE"
  exit 0
fi
git add -A
git -c user.name='Anemone' -c user.email='anemone@local' commit -qm "sync: $(date '+%Y-%m-%d %H:%M') 引擎更新"
python3 ~/workspace/custom-connectors/custom.github/bin/push_repo.py ChenJuo/Anemone ~/workspace/anemone "sync $(date '+%Y-%m-%d')"
echo "PUSHED"
